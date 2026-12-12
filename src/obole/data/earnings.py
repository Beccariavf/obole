"""Résultats d'entreprise (#46) : persistance SQLite + validation.

Deux objets persistés, une ligne par clé :

- **sources de la société** (`company_sources`, PK ticker) : site relations
  investisseurs, ISIN, LEI. Écrites par l'utilisateur dans la fiche (route REST),
  lues par l'IA (MCP) — aucun outil MCP ne les écrit ;
- **fiche de résultat** (`earnings_reports`, UNIQUE `(ticker, période)`) : la
  publication d'une période (FY/H1/H2/Q1..Q4 + année), sa date, son markdown et
  la liste non vide de ses sources. Réenregistrer une même période REMPLACE la
  fiche ; les autres périodes coexistent.

Cette couche ne fait que de l'I/O + validation : aucun calcul (engine), aucune
construction de prompt (services). Elle est la **source unique** des bornes et
des formats — une entrée hostile (ticker vide, période mal formée, URL non
http(s), source sans titre) est refusée ici, jamais dans `api/`.
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import urlsplit

from obole import config
from obole.data import cache

_PERIOD_RE = re.compile(config.EARNINGS_PERIOD_RE)
_ISIN_RE = re.compile(config.EARNINGS_ISIN_RE)
_LEI_RE = re.compile(config.EARNINGS_LEI_RE)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# --- Sources de la société ---------------------------------------------------


def get_company_sources(ticker: str) -> dict:
    """Sources d'un ticker ; champs à None quand la ligne n'existe pas encore."""
    key = _normalize_ticker(ticker)
    return cache.get_company_sources(key) or {
        "ticker": key,
        "ir_url": None,
        "isin": None,
        "lei": None,
        "updated_at": None,
    }


def save_company_sources(
    ticker: str,
    ir_url: object,
    isin: object,
    lei: object,
) -> dict:
    """Enregistre (remplace) les sources d'une société. Lève ValueError si invalide."""
    key = _normalize_ticker(ticker)
    cache.set_company_sources(
        key,
        _valid_ir_url(ir_url),
        _valid_isin(isin),
        _valid_lei(lei),
    )
    return get_company_sources(key)


# --- Fiches de résultats -----------------------------------------------------


def list_earnings_reports(ticker: str, include_content: bool = True) -> list[dict]:
    """Fiches d'un ticker, triées par date de publication décroissante."""
    return cache.list_earnings_reports(_normalize_ticker(ticker), include_content)


def get_earnings_report(ticker: str, period: object) -> dict | None:
    """Une fiche par période normalisée. None si absente."""
    return cache.get_earnings_report(_normalize_ticker(ticker), normalize_period(period))


def save_earnings_report(
    ticker: str,
    period: object,
    published_on: object,
    content: object,
    sources: object,
) -> int:
    """Crée ou remplace une fiche `(ticker, période)`. Lève ValueError si invalide.

    L'upsert préserve `created_at` : l'historique garde la date de première
    rédaction de la fiche, pas celle de sa dernière correction.
    """
    key = _normalize_ticker(ticker)
    return cache.upsert_earnings_report(
        key,
        normalize_period(period),
        _valid_published_on(published_on),
        _valid_content(content),
        _valid_sources(sources),
    )


def delete_earnings_report(ticker: str, period: object) -> bool:
    """Supprime une fiche. Renvoie True si une ligne existait."""
    return cache.delete_earnings_report(_normalize_ticker(ticker), normalize_period(period))


# --- Validation --------------------------------------------------------------


def _normalize_ticker(ticker: object) -> str:
    """Normalise (strip, upper) et valide un ticker. Lève ValueError si vide."""
    if not isinstance(ticker, str):
        raise ValueError("Ticker requis")
    key = ticker.strip().upper()
    if not key:
        raise ValueError("Le ticker ne peut pas être vide")
    return key


def normalize_period(period: object) -> str:
    """Normalise une période (`fy 2025` -> `FY 2025`) et la valide.

    La casse et les espaces multiples sont normalisés AVANT le contrôle : l'IA
    écrit rarement la forme canonique, et une période valide ne doit pas être
    refusée pour une majuscule.
    """
    if not isinstance(period, str):
        raise ValueError("Période de résultat requise")
    clean = re.sub(r"\s+", " ", period.strip()).upper()
    if not clean:
        raise ValueError("La période de résultat ne peut pas être vide")
    if not _PERIOD_RE.fullmatch(clean):
        raise ValueError(
            f"Période invalide : {period!r} — forme attendue « FY 2025 », « H1 2025 », "
            "« Q3 2025 » (FY, H1, H2, Q1 à Q4 + année)"
        )
    return clean


def _valid_published_on(published_on: object) -> str:
    """Date de publication ISO `AAAA-MM-JJ`, réelle (pas 2025-02-31)."""
    if not isinstance(published_on, str) or not _ISO_DATE_RE.fullmatch(published_on.strip()):
        raise ValueError("Date de publication requise au format AAAA-MM-JJ")
    value = published_on.strip()
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Date de publication invalide : {value!r}") from exc
    return value


def _valid_content(content: object) -> str:
    """Markdown non vide, borné à `EARNINGS_CONTENT_MAX` caractères."""
    if not isinstance(content, str):
        raise ValueError("Le contenu de la fiche doit être un texte markdown")
    if not content.strip():
        raise ValueError("Le contenu de la fiche ne peut pas être vide")
    if len(content) > config.EARNINGS_CONTENT_MAX:
        raise ValueError(
            f"Contenu de fiche trop volumineux "
            f"({len(content)} > {config.EARNINGS_CONTENT_MAX} caractères)"
        )
    return content


def _valid_sources(sources: object) -> list[dict]:
    """Liste NON VIDE de sources citables, chacune typée, titrée, datée et liée.

    Une fiche sans source n'est pas vérifiable : on la refuse plutôt que
    d'enregistrer une analyse qu'aucun document ne soutient.
    """
    if not isinstance(sources, list) or not sources:
        raise ValueError("La fiche doit citer au moins une source")
    if len(sources) > config.EARNINGS_MAX_SOURCES:
        raise ValueError(f"Trop de sources ({len(sources)} > {config.EARNINGS_MAX_SOURCES})")
    return [_valid_source(item, index) for index, item in enumerate(sources, 1)]


def _valid_source(item: object, index: int) -> dict:
    """Une source `{type, title, url, date}` — clés inconnues ignorées."""
    if not isinstance(item, dict):
        raise ValueError(f"Source {index} : objet attendu")
    kind = item.get("type")
    if kind not in config.EARNINGS_SOURCE_TYPES:
        raise ValueError(
            f"Source {index} : type invalide {kind!r} — attendu "
            f"{', '.join(config.EARNINGS_SOURCE_TYPES)}"
        )
    title = item.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"Source {index} : titre requis")
    title = title.strip()
    if len(title) > config.EARNINGS_SOURCE_TITLE_MAX:
        raise ValueError(
            f"Source {index} : titre trop long "
            f"({len(title)} > {config.EARNINGS_SOURCE_TITLE_MAX} caractères)"
        )
    url = _valid_http_url(item.get("url"), f"Source {index}")
    source_date = item.get("date")
    if not isinstance(source_date, str) or not _ISO_DATE_RE.fullmatch(source_date.strip()):
        raise ValueError(f"Source {index} : date requise au format AAAA-MM-JJ")
    try:
        date.fromisoformat(source_date.strip())
    except ValueError as exc:
        raise ValueError(f"Source {index} : date invalide {source_date!r}") from exc
    return {"type": kind, "title": title, "url": url, "date": source_date.strip()}


def _valid_http_url(url: object, label: str) -> str:
    """URL http(s) absolue, bornée. Refuse `file:`, `javascript:` et les relatifs."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError(f"{label} : URL requise")
    value = url.strip()
    if len(value) > config.EARNINGS_URL_MAX:
        raise ValueError(f"{label} : URL trop longue ({len(value)} caractères)")
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError(f"{label} : URL non http(s) refusée ({value!r})")
    return value


def _valid_ir_url(ir_url: object) -> str | None:
    """Site relations investisseurs : facultatif, http(s) quand renseigné."""
    if ir_url is None or (isinstance(ir_url, str) and not ir_url.strip()):
        return None
    return _valid_http_url(ir_url, "Site relations investisseurs")


def _valid_isin(isin: object) -> str | None:
    """ISIN facultatif : 12 caractères alphanumériques, normalisés en majuscules."""
    if isin is None or (isinstance(isin, str) and not isin.strip()):
        return None
    if not isinstance(isin, str):
        raise ValueError("ISIN invalide : texte attendu")
    value = isin.strip().upper()
    if not _ISIN_RE.fullmatch(value):
        raise ValueError(f"ISIN invalide : {isin!r} — 12 caractères alphanumériques attendus")
    return value


def _valid_lei(lei: object) -> str | None:
    """LEI facultatif : 20 caractères `[A-Z0-9]`, normalisés en majuscules."""
    if lei is None or (isinstance(lei, str) and not lei.strip()):
        return None
    if not isinstance(lei, str):
        raise ValueError("LEI invalide : texte attendu")
    value = lei.strip().upper()
    if not _LEI_RE.fullmatch(value):
        raise ValueError(f"LEI invalide : {lei!r} — 20 caractères A-Z/0-9 attendus")
    return value
