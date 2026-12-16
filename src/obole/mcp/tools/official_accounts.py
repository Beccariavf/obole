"""Outil MCP des comptes officiels ESEF (#50) — lecture seule.

Délègue à `services/esef.py`, partagé avec les routes HTTP `/api/esef/...`.
Aucune correspondance ni agrégation ici : l'IA reçoit les métriques déjà
mappées par exercice et la liste des dépôts officiels.
"""

from __future__ import annotations

from mcp.server.mcpserver.exceptions import ToolError

from obole.services import esef as esef_service


def get_official_accounts(ticker: str, version: str = "latest") -> dict:
    """Comptes officiels ESEF d'une valeur : métriques par exercice et dépôts.

    Source : rapports financiers annuels XHTML/iXBRL déposés auprès de l'AMF et
    stockés par la DILA (API info-financière, jeu `flux-amf-new-prod`). Les
    dépôts sont retrouvés par mnémonique Euronext ; seuls les faits numériques
    non dimensionnels sont conservés, puis ramenés aux métriques canoniques de
    la fiche (le schéma industriel ou financier et le profil banque/assureur
    sont déduits de l'identité de la valeur).

    Deux versions sont disponibles :
    - `version="latest"` (défaut) : pour chaque exercice, la dernière valeur
      publiée (le dépôt `ok` le plus récent l'emporte, comparatifs compris) ;
    - `version="reported"` : la valeur telle que publiée dans le dépôt dont
      l'exercice est celui du fait (sans retraitement ultérieur).

    Ce que les comptes officiels ESEF **ne contiennent pas** : le ratio CET1, le
    ratio de Solvabilité II et l'EBITDA (indicateur alternatif, absent des états
    IFRS). Ces métriques restent saisies manuellement ou importées. De même, un
    exercice ou une métrique introuvable dans les faits est simplement absent.

    Args:
        ticker: ticker Yahoo (ex. `RNO.PA`).
        version: `"latest"` ou `"reported"`.

    Returns:
        `{ticker, version, kind, profile, currency, years,
        metrics_by_year: {année: {métrique: valeur}}, filings: [...]}` où
        `filings` liste les dépôts (date, titre, statut, URL, exercice…).

    Raises:
        ToolError: ticker vide/invalide ou version inconnue.
    """
    try:
        return esef_service.accounts(ticker, version)
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def register(server) -> None:
    """Enregistre l'outil de lecture des comptes officiels sur le serveur MCP."""
    server.tool()(get_official_accounts)
