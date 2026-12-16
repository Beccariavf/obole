"""Outils MCP « résultats d'entreprise » (#46).

Délègue à `services/earnings.py` — validation à source unique et erreurs typées
(`EarningsNotFound` -> ressource absente, `ValueError` -> entrée invalide).
Chaque fonction traduit ces erreurs en `ToolError` (vocabulaire du transport
MCP) : le message reste lisible pour l'IA cliente.

La consigne de rédaction n'est PAS un outil mais un prompt (`resume_resultats`,
cf. `mcp/prompts.py`) : il sert exactement le même texte que la route REST.
Aucun appel LLM côté serveur.
"""

from __future__ import annotations

from mcp.server.mcpserver.exceptions import ToolError

from obole.services import earnings as earnings_service
from obole.services.earnings import EarningsNotFound


def get_company_sources(ticker: str) -> dict:
    """Lit les sources officielles enregistrées d'une société.

    Renvoie le site relations investisseurs, l'ISIN et le LEI saisis dans la
    fiche. Champs à `null` tant qu'ils n'ont pas été renseignés — cet outil ne
    les écrit jamais : l'ISIN, le LEI et le site IR sont des jugements humains
    saisis dans le front.

    Args:
        ticker: symbole boursier Yahoo (ex. `"RI.PA"` pour Pernod Ricard).

    Returns:
        `{"ticker", "ir_url", "isin", "lei", "updated_at"}`.

    Raises:
        ToolError: ticker vide ou invalide.
    """
    try:
        return earnings_service.get_company_sources(ticker)
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def list_earnings_reports(ticker: str) -> list[dict]:
    """Liste les fiches de résultats d'un titre, de la plus récente à la plus ancienne.

    Métadonnées seules (pas le contenu) : période normalisée, date de publication
    et sources citées. Sert à savoir ce qui est déjà couvert avant d'en rédiger
    une nouvelle.

    Args:
        ticker: symbole boursier Yahoo.

    Returns:
        Liste de `{"id", "ticker", "period", "published_on", "sources",
        "created_at", "updated_at"}` (liste vide si aucune fiche).

    Raises:
        ToolError: ticker vide ou invalide.
    """
    try:
        return earnings_service.list_earnings_reports(ticker, include_content=False)
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def get_earnings_report(ticker: str, period: str) -> dict:
    """Relit une fiche de résultats complète (contenu markdown inclus).

    Args:
        ticker: symbole boursier Yahoo.
        period: période normalisée (`"FY 2025"`, `"H1 2026"`, `"Q3 2025"`).

    Returns:
        `{"id", "ticker", "period", "published_on", "content", "sources",
        "created_at", "updated_at"}`.

    Raises:
        ToolError: fiche absente, période ou ticker invalide.
    """
    try:
        return earnings_service.get_earnings_report(ticker, period)
    except EarningsNotFound as exc:
        raise ToolError(str(exc)) from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def save_earnings_report(
    ticker: str,
    period: str,
    published_on: str,
    content: str,
    sources: list[dict],
) -> dict:
    """Enregistre (crée ou remplace) la fiche d'une publication.

    À appeler **seulement après avoir lu les documents de la publication** : la
    consigne `resume_resultats` part de la transcription de la conférence (MCP
    Equibles côté agent, ou repli sur la transcription collée / la page
    equibles.com) et du communiqué et de la présentation (site IR), le dépôt
    réglementé servant à vérifier. Une transcription Equibles est enregistrée
    avec le type `transcription` et l'URL « Listen and read » renvoyée par
    GetEarningsCallEvent. Sans communiqué ni transcription, ne pas appeler cet
    outil.

    Réenregistrer la même période REMPLACE la fiche (upsert sur
    `(ticker, période)`) ; les autres périodes coexistent.

    Args:
        ticker: symbole boursier Yahoo (ex. `"RI.PA"`).
        period: période normalisée `FY|H1|H2|Q1..Q4` + année (`"FY 2025"`).
        published_on: date de publication ISO `AAAA-MM-JJ`.
        content: fiche en markdown (synthèse exécutive, chiffres clés, analyse
            par pôle, blocs du secteur, guidance et stratégie, Q&A, points de
            vigilance) — non vide, taille bornée.
        sources: liste NON VIDE de `{"type", "title", "url", "date"}` ;
            `type` ∈ communique, presentation, transcription, rapport, autre ;
            `url` http(s) ; `date` ISO. Les sources sont aussi listées en fin
            de fiche.

    Returns:
        `{"status": "ok", "ticker": str, "period": str, "id": int}`.

    Raises:
        ToolError: période invalide, date invalide, contenu vide, sources vides,
            URL non http(s) ou source incomplète.
    """
    try:
        return earnings_service.save_earnings_report(ticker, period, published_on, content, sources)
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def delete_earnings_report(ticker: str, period: str) -> dict:
    """Supprime la fiche d'une période.

    Args:
        ticker: symbole boursier Yahoo.
        period: période normalisée (`"FY 2025"`, `"H1 2026"`…).

    Returns:
        `{"status": "deleted", "ticker": str, "period": str}`.

    Raises:
        ToolError: fiche absente, période ou ticker invalide.
    """
    try:
        return earnings_service.delete_earnings_report(ticker, period)
    except EarningsNotFound as exc:
        raise ToolError(str(exc)) from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def register(server) -> None:
    """Enregistre les outils « résultats » sur le serveur MCP."""
    for fn in (
        get_company_sources,
        list_earnings_reports,
        get_earnings_report,
        save_earnings_report,
        delete_earnings_report,
    ):
        server.tool()(fn)
