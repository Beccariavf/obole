#!/usr/bin/env bash
# Agent launchd utilisateur pour la mise à jour hebdomadaire des comptes officiels
# ESEF (#50). Usage : scripts/esef-launchd.sh install|uninstall|status
#
# L'installation écrit (ou retire) fr.obole.esef-sync.plist dans
# ~/Library/LaunchAgents, avec une exécution chaque lundi à 07:30
# (RunAtLoad faux). La racine du dépôt et le dossier cible sont déduits :
#   ESEF_LAUNCHD_DIR  dossier cible du plist (défaut ~/Library/LaunchAgents ;
#                     surchargeable pour tester sans toucher au dossier réel).
set -euo pipefail

LABEL="fr.obole.esef-sync"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TARGET_DIR="${ESEF_LAUNCHD_DIR:-${HOME}/Library/LaunchAgents}"
PLIST="${TARGET_DIR}/${LABEL}.plist"
PYTHON="${ROOT}/.venv/bin/python"
LOG_FILE="${ROOT}/logs/esef-sync.log"

xml_escape() {
  printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'
}

usage() {
  echo "Usage : $0 install|uninstall|status" >&2
}

case "${1:-}" in
  install)
    mkdir -p "${TARGET_DIR}" "${ROOT}/logs"
    escaped_root="$(xml_escape "${ROOT}")"
    escaped_python="$(xml_escape "${PYTHON}")"
    escaped_log="$(xml_escape "${LOG_FILE}")"
    cat > "${PLIST}" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${escaped_python}</string>
    <string>-m</string>
    <string>obole</string>
    <string>esef-sync</string>
    <string>--universe</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${escaped_root}</string>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Weekday</key>
    <integer>1</integer>
    <key>Hour</key>
    <integer>7</integer>
    <key>Minute</key>
    <integer>30</integer>
  </dict>
  <key>RunAtLoad</key>
  <false/>
  <key>StandardOutPath</key>
  <string>${escaped_log}</string>
  <key>StandardErrorPath</key>
  <string>${escaped_log}</string>
</dict>
</plist>
EOF
    echo "Agent launchd installé : ${PLIST}"
    echo "Chargement (optionnel dès maintenant, aussi pris en compte à la connexion) :"
    echo "  launchctl bootstrap gui/$(id -u) \"${PLIST}\""
    ;;
  uninstall)
    if [ -f "${PLIST}" ]; then
      rm -f "${PLIST}"
      if [ "${TARGET_DIR}" = "${HOME}/Library/LaunchAgents" ] && command -v launchctl >/dev/null 2>&1; then
        # Best-effort : décharge l'agent s'il était chargé (sinon le job
        # resterait actif jusqu'à la déconnexion/au redémarrage).
        launchctl bootout "gui/$(id -u)/${LABEL}" >/dev/null 2>&1 || true
      fi
      echo "Agent launchd retiré : ${PLIST}"
    else
      echo "Aucun agent launchd à retirer : ${PLIST}"
    fi
    ;;
  status)
    if [ -f "${PLIST}" ]; then
      echo "Agent launchd installé : ${PLIST}"
    else
      echo "Agent launchd non installé : ${PLIST}"
    fi
    ;;
  *)
    usage
    exit 2
    ;;
esac
