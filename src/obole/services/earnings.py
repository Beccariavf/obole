"""Cas d'usage « résultats d'entreprise » (#46) : consigne + CRUD.

Couche `services/` : elle assemble `data/earnings` (persistance + validation) et
l'analyse existante (identité, site, ISIN, prochaine échéance) sans dupliquer la
logique métier. C'est le point d'entrée **partagé API ↔ MCP** du domaine : la
route `GET /api/earnings/{ticker}/prompt` et le prompt MCP `resume_resultats`
servent **exactement le même texte**, produit par `build_prompt`.

Décision actée (`PRD.md` §12.4) : **aucun appel LLM côté serveur**. La consigne
demande à l'IA de l'utilisateur de lire les documents officiels et de persister la
fiche via `save_earnings_report` ; Obole fournit la consigne et l'affichage.

Les erreurs sont **typées** pour que chaque transport les traduise dans son
vocabulaire (`api/` : HTTP 404/422 ; `mcp/` : erreur d'outil) :

- `EarningsNotFound` -> fiche absente -> 404 ;
- `ValueError` -> entrée invalide -> 422.
"""

from __future__ import annotations

from obole import config
from obole.data import earnings as earnings_data
from obole.services import analysis as analysis_service
from obole.services import serialize


class EarningsNotFound(Exception):
    """Fiche de résultat absente pour le couple (ticker, période)."""


# Longueur de l'extrait de la dernière fiche cité dans la consigne : assez pour
# rappeler les chiffres clés, pas assez pour noyer la consigne.
LAST_REPORT_EXCERPT = 900


PROMPT_TEMPLATE = """\
Tu es analyste sell-side spécialiste du secteur {sector}, et tu suis {name}
({ticker}) depuis des années. Rédige en français l'analyse professionnelle et
détaillée de sa dernière publication de résultats, telle que tu l'enverrais à des
investisseurs institutionnels : dense, chiffrée, qui hiérarchise et interprète au
lieu de recopier.

# Société
- Ticker : {ticker} · Nom : {name}
- Secteur : {sector} ({industry})
- Site relations investisseurs : {ir_url}
- ISIN : {isin} · LEI : {lei}
- Dernière publication connue : {last_day} · Prochaine échéance : {next_day}

# Matériau, par ordre d'importance
1. **La transcription de la conférence**, cœur de l'analyse, via le MCP Equibles
   (symbole {equibles_symbol}) : **GetEarningsCallEvent** situe la conférence et
   donne l'URL « Listen and read » à citer (type transcription) ;
   **GetEarningsCallTranscript** se lit en entier, page par page (limit 200,
   puis offset) ; **GetEarningsCallQuestions** donne le Q&A, **GetGuidance**
   les objectifs. **GetEarningsBrief** sert à recouper, jamais de source de
   chiffre. Sans MCP ou sans conférence :
   la transcription collée par l'utilisateur, sinon {equibles_page}.
2. **Le communiqué et la présentation**, sur le site relations investisseurs
   ({ir_url}) : ils font foi pour les chiffres.
3. Le dépôt réglementé (info-financiere.fr, par ISIN) pour vérifier un chiffre,
   et le consensus des analystes s'il est publié.

Une transcription automatique de repli déforme noms propres et sigles :
corrige-les et signale-le dans une **note méthodologique** en tête de la fiche.

# Structure
Adapte-la au métier de la société, dans cet ordre :
1. **Synthèse exécutive** : 4 à 5 puces chiffrées, éléments exceptionnels isolés
   (publié contre sous-jacent).
2. **Chiffres clés** : un tableau (indicateur, période, variation, commentaire
   analytique), comparé à N-1 et, s'il est publié, au consensus. La surprise
   contre le consensus et contre la guidance tient en une phrase, seulement si
   la référence existe.
3. **Analyse par pôle**, dans le découpage de la société elle-même.
4. **{sector_blocks}
5. **Guidance et stratégie** : objectifs confirmés ou révisés, opérations,
   calendrier.
6. **Q&A** : ce que les analystes ont demandé, ce que la direction a répondu et
   ce qu'elle a éludé.
7. **Points de vigilance pour l'investisseur.**
{changes_block}
# Dernière fiche enregistrée
{last_report}

# Règles
- Chaque chiffre vient d'un document ; **n'invente aucun chiffre**. Une donnée
  introuvable est simplement absente, sans paragraphe sur tes limites.
- Liste les sources en fin de fiche (type, titre, date, lien). Pas de conseil
  d'achat ou de vente.
- **Sans communiqué ni transcription, n'appelle pas `save_earnings_report`** : dis
  ce qui manque.
- Si aucun site relations investisseurs n'est enregistré, propose-le à
  l'utilisateur pour qu'il le saisisse (onglet Résultats → Sources de la société).
- Enregistre ensuite la fiche avec `save_earnings_report` (ticker, période
  normalisée FY, H1, H2 ou Q1 à Q4 suivie de l'année, date de publication, contenu
  markdown, sources avec type, title, url et date).
- En **mode lecture seule**, `save_earnings_report` est absent : ne l'invente pas,
  présente seulement la fiche.
"""

# Blocs propres au métier : un schéma de comptes bancaire n'a ni marge brute ni
# BFR, une industrielle n'a ni CET1 ni coût du risque.
SECTOR_BLOCKS = {
    "financial": (
        "Blocs propres au secteur financier** : qualité d'actifs et coût du risque "
        "(encours sains contre risque avéré, couverture), solvabilité (passage du "
        "CET1 d'un trimestre à l'autre, sensibilités), liquidité et participations."
    ),
    "industrial": (
        "Blocs propres au métier** : marges et leur pont (prix, volumes, mix, "
        "coûts), génération de trésorerie (free cash flow, BFR, investissements), "
        "dette nette et allocation du capital."
    ),
}

# Agrégateur de transcriptions (MCP Equibles côté agent) : le symbole
# `MIC:TICKER` et l'URL de repli se déduisent du ticker Yahoo.
TRANSCRIPT_SITE = "equibles.com"


def _equibles_symbol(ticker: str) -> str | None:
    """Symbole Equibles du ticker : `MIC:TICKER` hors US, ticker nu pour les US.

    Renvoie `None` pour un suffixe boursier inconnu (l'IA le retrouve alors avec
    **SearchListings**).
    """
    clean = ticker.strip().upper()
    if not clean:
        return None
    base, dot, suffix = clean.partition(".")
    if not dot:
        return clean
    mic = config.EQUIBLES_MIC_BY_SUFFIX.get(suffix)
    if not base or mic is None:
        return None
    return f"{mic}:{base}"


def _equibles_page(ticker: str) -> str:
    """URL de repli de la page earnings-calls Equibles, ou le site seul."""
    symbol = _equibles_symbol(ticker)
    if symbol is None or ":" not in symbol:
        return TRANSCRIPT_SITE
    mic, base = symbol.split(":", 1)
    return f"https://{TRANSCRIPT_SITE}/stocks/{mic.lower()}/{base.lower()}/earnings-calls"


def build_prompt(ticker: object) -> str:
    """Construit la consigne unique des résultats d'un titre.

    Lit l'identité de la société (`identity.isin`, site web), la prochaine
    échéance (`profile.next_earnings`), les sources enregistrées et la dernière
    fiche (période, extrait). Lève `yahoo.TickerNotFound` si le titre est inconnu
    et `ValueError` si l'entrée est invalide.

    Le texte est **le même** pour la route REST et pour le prompt MCP : une seule
    fonction, aucun doublon de gabarit.
    """
    key = _ticker(ticker)
    analysis, prices = analysis_service.analyze_ticker(key)
    payload = serialize.analysis_to_dict(analysis, prices, include_chart=False)
    identity = payload.get("identity") or {}
    profile = payload.get("profile") or {}
    sources = earnings_data.get_company_sources(key)

    last = _last_report(key)
    kind = "financial" if identity.get("kind") == "financial" else "industrial"
    changes_block = (
        f"8. **Ce qui a changé depuis {last['period']}** : moteurs, guidance, ton.\n"
        if last
        else ""
    )
    return PROMPT_TEMPLATE.format(
        name=_text(identity.get("name")) if identity.get("name") else key,
        ticker=key,
        sector=_text(identity.get("sector")),
        industry=_text(identity.get("industry")),
        ir_url=_text(sources.get("ir_url")) if sources.get("ir_url") else "non enregistré",
        isin=_text(sources.get("isin") or identity.get("isin")),
        lei=_text(sources.get("lei")),
        last_day=last["published_on"] if last else "aucune fiche enregistrée",
        next_day=_text(profile.get("next_earnings")),
        equibles_symbol=_equibles_symbol(key)
        or "symbole à retrouver dans Equibles (**SearchListings**)",
        equibles_page=_equibles_page(key),
        sector_blocks=SECTOR_BLOCKS[kind],
        changes_block=changes_block,
        last_report=_render_last_report(last),
    )


def get_company_sources(ticker: object) -> dict:
    """Sources de la société (champs None tant qu'aucune ligne n'existe)."""
    return earnings_data.get_company_sources(_ticker(ticker))


def save_company_sources(ticker: object, ir_url: object, isin: object, lei: object) -> dict:
    """Enregistre les sources de la société. Lève ValueError si invalide."""
    return earnings_data.save_company_sources(_ticker(ticker), ir_url, isin, lei)


def list_earnings_reports(ticker: object, include_content: bool = True) -> list[dict]:
    """Fiches d'un titre, de la publication la plus récente à la plus ancienne."""
    return earnings_data.list_earnings_reports(_ticker(ticker), include_content)


def get_earnings_report(ticker: object, period: object) -> dict:
    """Une fiche. Lève `EarningsNotFound` si absente."""
    key = _ticker(ticker)
    report = earnings_data.get_earnings_report(key, period)
    if report is None:
        raise EarningsNotFound(
            f"Aucune fiche de résultats pour {key} ({earnings_data.normalize_period(period)})"
        )
    return report


def save_earnings_report(
    ticker: object,
    period: object,
    published_on: object,
    content: object,
    sources: object,
) -> dict:
    """Crée ou remplace une fiche. Lève ValueError si invalide.

    Renvoie `{"status", "ticker", "period", "id"}` — la période est **normalisée**
    (celle que le client retrouvera dans la liste).
    """
    key = _ticker(ticker)
    report_id = earnings_data.save_earnings_report(key, period, published_on, content, sources)
    return {
        "status": "ok",
        "ticker": key,
        "period": earnings_data.normalize_period(period),
        "id": report_id,
    }


def delete_earnings_report(ticker: object, period: object) -> dict:
    """Supprime une fiche. Lève `EarningsNotFound` si absente."""
    key = _ticker(ticker)
    clean_period = earnings_data.normalize_period(period)
    if not earnings_data.delete_earnings_report(key, clean_period):
        raise EarningsNotFound(f"Aucune fiche de résultats pour {key} ({clean_period})")
    return {"status": "deleted", "ticker": key, "period": clean_period}


def _last_report(ticker: str) -> dict | None:
    """Dernière fiche publiée (contenu inclus), ou None."""
    rows = earnings_data.list_earnings_reports(ticker, include_content=False)
    if not rows:
        return None
    return earnings_data.get_earnings_report(ticker, rows[0]["period"])


def _render_last_report(report: dict | None) -> str:
    """Période + extrait de la dernière fiche, ou l'aveu explicite d'une absence.

    La note finale évite l'auto-comparaison quand la période analysée est celle
    qui est déjà enregistrée (réenregistrement explicitement prévu).
    """
    if report is None:
        return (
            "Aucune fiche enregistrée pour ce titre : il n'y a pas de publication "
            "précédente à laquelle comparer celle-ci."
        )
    excerpt = str(report.get("content") or "").strip()
    if len(excerpt) > LAST_REPORT_EXCERPT:
        excerpt = excerpt[:LAST_REPORT_EXCERPT].rstrip() + " […]"
    return (
        f"Période : {report.get('period')} (publiée le {report.get('published_on')})\n"
        f"Extrait :\n{excerpt}\n"
        "Si cette fiche concerne déjà la période que tu analyses (réenregistrement), "
        "ne te compare pas à elle-même : prends la période enregistrée précédente."
    )


def _ticker(ticker: object) -> str:
    """Normalise (strip, upper) et valide un ticker. Lève ValueError si vide."""
    if not isinstance(ticker, str) or not ticker.strip():
        raise ValueError("Ticker requis")
    return ticker.strip().upper()


def _text(value: object) -> str:
    """Valeur affichable dans la consigne ; « non renseigné » si absente."""
    if value is None:
        return "non renseigné"
    text = str(value).strip()
    return text or "non renseigné"
