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

from obole.data import earnings as earnings_data
from obole.services import analysis as analysis_service
from obole.services import serialize


class EarningsNotFound(Exception):
    """Fiche de résultat absente pour le couple (ticker, période)."""


# Longueur de l'extrait de la dernière fiche cité dans la consigne : assez pour
# rappeler les chiffres clés et le verdict, pas assez pour noyer la consigne.
LAST_REPORT_EXCERPT = 900


PROMPT_TEMPLATE = """\
Tu es analyste actions long terme. Prépare une fiche d'analyse des résultats
publiés par {name} ({ticker}) pour la période la plus récente, à partir
EXCLUSIVEMENT de documents officiels et fiables.

# Société
- Ticker : {ticker}
- Nom : {name}
- Site relations investisseurs enregistré : {ir_url}
- ISIN : {isin}
- LEI : {lei}
- Dernière publication connue : {last_day}
- Prochaine échéance connue : {next_day}

# Dernière fiche enregistrée
{last_report}

# Ordre des sources imposé
1. **info-financiere.fr** — information réglementée déposée par la société ;
   cherche-la par **ISIN** ({isin}) et **LEI** ({lei}).
2. **Communiqué de presse et présentation** de la publication, sur le site
   relations investisseurs enregistré ({ir_url}).
3. **Communiqués Euronext** liés à la publication.
4. **En dernier seulement** : transcription de la conférence et consensus des
   analystes, s'ils existent.

# Ce que la fiche doit contenir
Un bandeau court, puis exactement quatre rubriques.

**Bandeau** — les chiffres clés (chiffre d'affaires, marge, résultat, dette nette,
guidance) confrontés à N-1, puis un verdict de surprise (au-dessus, en ligne,
en dessous) contre CHACUNE des trois références : la guidance de la direction,
le consensus des analystes s'il est disponible, et N-1. Si une référence
manque, écris « non mesurable » pour ce point : n'invente aucun chiffre.

## Ce qui a changé
Ce qui diffère de la publication précédente (moteurs, guidance, ton, priorités).

## Moteurs par segment
Les moteurs de la période, segment par segment, avec les chiffres cités.

## Q&A et non-dits
Ce que dit la conférence (si une transcription existe) : questions, réponses,
sujets évités et non-dits. Sans transcription, dis-le.

## Risques et signaux faibles
Les risques et signaux faibles que la publication révèle ou confirme.

# Règles
- Cite **chaque source** avec sa **date** et son **type** (communiqué,
  présentation, transcription, rapport, autre) ; une affirmation sans source ne
  figure pas dans la fiche.
- **Sans document fiable, n'appelle pas `save_earnings_report`** : dis ce qui
  manque et demande-le.
- Si aucun site relations investisseurs n'est enregistré, propose-le à
  l'utilisateur pour qu'il le saisisse dans la fiche (Résultats → Sources de la
  société) avant d'aller plus loin.
- Une fois la fiche rédigée, enregistre-la avec `save_earnings_report`
  (ticker, période normalisée FY, H1, H2 ou Q1 à Q4 suivie de l'année, date de
  publication, contenu markdown, liste de sources avec type, title, url et date).
- En **mode lecture seule**, `save_earnings_report` est absent de ta surface :
  ne l'invente pas et ne cherche pas de contournement ; présente seulement la
  fiche.
"""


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
    return PROMPT_TEMPLATE.format(
        name=_text(identity.get("name")) if identity.get("name") else key,
        ticker=key,
        ir_url=_text(sources.get("ir_url")) if sources.get("ir_url") else "non enregistré",
        isin=_text(sources.get("isin") or identity.get("isin")),
        lei=_text(sources.get("lei")),
        last_day=last["published_on"] if last else "aucune fiche enregistrée",
        next_day=_text(profile.get("next_earnings")),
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
