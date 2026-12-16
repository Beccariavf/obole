"""Comptes officiels ESEF (#50) : API info-financière, persistance, lectures.

- **Collecteur** : interroge l'API info-financière (DILA/AMF) par mnémonique
  Euronext (ticker Yahoo sans suffixe), ne garde que les paquets `.zip`/`.xbri`,
  pagine (`limit`/`offset`) et télécharge en flux. Le client HTTP est injectable
  (`EsefHttpClient`) pour des tests hors réseau.
- **Persistance** : valide le statut et délègue à `data/cache.py` l'écriture
  atomique dépôt + faits (tables dérivées) et les lectures.
- **Deux lectures des retraités** :
  - `facts_latest(ticker)` : pour chaque concept × période × unité, valeur du
    dépôt `ok` publié le plus récemment ;
  - `facts_as_reported(ticker)` : valeur du dépôt dont l'exercice (`period_end`
    du dépôt) est celui de la période du fait (pas un comparatif ultérieur).
  Format renvoyé : `{(concept, period_start, period_end, unit): value}` où
  `period_start` vaut `None` pour un fait instantané et `unit` est le(s) QName(s)
  XBRL brut(s) (`iso4217:EUR`, `xbrli:shares`, `iso4217:EUR/xbrli:shares`).
"""

from __future__ import annotations

import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO, Protocol, TypeVar

from obole import config
from obole.data import cache
from obole.data.ixbrl import Fact
from obole.observability import get_logger, safe_label

logger = get_logger(__name__)

T = TypeVar("T")
FactsDict = dict[tuple[str, str | None, str, str], float]
_MNEMONIC_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]*$")
_ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
_FIELD_MNEMONIC = "identificationsociete_iso_code_tkr_iso_cd_tkr"
_FIELD_ISIN = "identificationsociete_iso_cd_isi"


class EsefHttpError(Exception):
    """Échec HTTP/réseau du collecteur ; `retryable` cible 5xx et timeouts."""

    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


class EsefHttpClient(Protocol):
    """Client HTTP minimal injectable (implémentation par défaut : urllib)."""

    def get_json(self, url: str, timeout: float) -> dict[str, Any]: ...

    def download(self, url: str, dest: BinaryIO, timeout: float) -> int: ...


def _network_error(exc: BaseException) -> EsefHttpError:
    if isinstance(exc, urllib.error.HTTPError):
        status = int(exc.code)
        retryable = 500 <= status <= 599
        return EsefHttpError(f"HTTP {status} {exc.reason}", status=status, retryable=retryable)
    if isinstance(exc, TimeoutError | socket.timeout):
        return EsefHttpError("délai réseau dépassé", retryable=True)
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        retryable = isinstance(reason, TimeoutError | socket.timeout | ConnectionError | OSError)
        return EsefHttpError(f"erreur réseau : {reason}", retryable=retryable)
    if isinstance(exc, socket.gaierror | ConnectionError | OSError):
        return EsefHttpError(f"erreur réseau : {exc}", retryable=True)
    return EsefHttpError(f"erreur réseau : {exc}", retryable=False)


class UrllibHttpClient:
    """Client HTTP par défaut : stdlib `urllib.request`, User-Agent neutre."""

    def _request(self, url: str) -> urllib.request.Request:
        return urllib.request.Request(url, headers={"User-Agent": config.ESEF_USER_AGENT})

    def get_json(self, url: str, timeout: float) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(self._request(url), timeout=timeout) as response:
                raw = response.read()
        except Exception as exc:  # noqa: BLE001 — converti en EsefHttpError ciblée
            raise _network_error(exc) from exc
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise EsefHttpError(f"réponse JSON invalide : {exc}", retryable=False) from exc
        if not isinstance(data, dict):
            raise EsefHttpError("réponse JSON inattendue (objet attendu)", retryable=False)
        return data

    def download(self, url: str, dest: BinaryIO, timeout: float) -> int:
        total = 0
        try:
            with urllib.request.urlopen(self._request(url), timeout=timeout) as response:
                while True:
                    chunk = response.read(config.ESEF_DOWNLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    dest.write(chunk)
                    total += len(chunk)
        except Exception as exc:  # noqa: BLE001 — converti en EsefHttpError ciblée
            raise _network_error(exc) from exc
        return total


def _with_retry(operation: Callable[[], T], label: str) -> T:
    attempts = max(1, config.ESEF_HTTP_RETRIES)
    for attempt in range(1, attempts + 1):
        try:
            return operation()
        except EsefHttpError as exc:
            if not exc.retryable or attempt == attempts:
                raise
            logger.warning(
                "ESEF %s : échec transitoire (%s), tentative %d/%d",
                safe_label(label),
                safe_label(str(exc)),
                attempt,
                attempts,
            )
            time.sleep(config.ESEF_RETRY_BACKOFF_S * attempt)
    raise AssertionError("retry épuisé sans erreur")  # pragma: no cover - inatteignable


def normalize_ticker(ticker: object) -> str:
    """Ticker Yahoo normalisé (majuscules), refusé s'il est vide."""
    if not isinstance(ticker, str):
        raise ValueError("Ticker requis")
    key = ticker.strip().upper()
    if not key:
        raise ValueError("Le ticker ne peut pas être vide")
    return key


def mnemonic(ticker: object) -> str:
    """Mnémonique Euronext : ticker Yahoo sans suffixe (`RNO.PA` -> `RNO`)."""
    key = normalize_ticker(ticker)
    base = key.split(".", 1)[0]
    if not _MNEMONIC_RE.fullmatch(base):
        raise ValueError(f"Mnémonique invalide : {ticker!r}")
    return base


def _as_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _file_id(raw: dict[str, Any], url: str) -> str:
    path = _as_text(raw.get("fichierdecontenu_inf_fic_nom"))
    if path:
        name = PurePosixPath(path.replace("\\", "/")).name
        if name:
            return name
    url_name = PurePosixPath(urllib.parse.urlsplit(url).path).name
    if url_name:
        return url_name
    return _as_text(raw.get("uin_idt_uin")) or ""


def _api_url(field: str, value: str, limit: int, offset: int) -> str:
    exts = " OR ".join(f'url_de_recuperation LIKE "%{ext}"' for ext in config.ESEF_FILE_EXTENSIONS)
    where = f'{field} = "{value}" AND ({exts})'
    params = urllib.parse.urlencode({"where": where, "limit": str(limit), "offset": str(offset)})
    return f"{config.ESEF_API_URL}?{params}"


def normalize_isin(value: object) -> str | None:
    """ISIN en majuscules s'il a la forme ISO 6166 (2 lettres, 9 alphanum., 1 chiffre)."""
    text = _as_text(value)
    if text is None:
        return None
    code = text.upper()
    return code if _ISIN_RE.fullmatch(code) else None


def known_isin(ticker: object) -> str | None:
    """ISIN connu d'un ticker : saisi dans « Sources de la société », sinon la table
    `config.ESEF_ISIN_OVERRIDES` (mnémoniques DILA erronés). None si inconnu."""
    key = normalize_ticker(ticker)
    sources = cache.get_company_sources(key)
    if sources:
        isin = normalize_isin(sources.get("isin"))
        if isin:
            return isin
    return normalize_isin(config.ESEF_ISIN_OVERRIDES.get(key))


def _map_record(raw: dict[str, Any], ticker: str) -> dict[str, Any] | None:
    url = _as_text(raw.get("url_de_recuperation"))
    if not url or not url.lower().endswith(config.ESEF_FILE_EXTENSIONS):
        return None
    file_id = _file_id(raw, url)
    if not file_id:
        return None
    return {
        "file_id": file_id,
        "ticker": ticker,
        "isin": _as_text(raw.get("identificationsociete_iso_cd_isi")),
        "lei": _as_text(raw.get("identificationsociete_iso_cd_lei")),
        "company": _as_text(raw.get("identificationsociete_iso_nom_soc")),
        "published_at": _as_text(raw.get("informationdeposee_inf_dat_emt")),
        "title": _as_text(raw.get("informationdeposee_inf_tit_inf")),
        "url": url,
    }


def _fetch_rows(http: EsefHttpClient, field: str, value: str) -> list[dict[str, Any]]:
    """Tous les enregistrements bruts dont `field` vaut `value`, page par page."""
    limit = config.ESEF_PAGE_SIZE
    offset = 0
    pages = 0
    raw_rows: list[dict[str, Any]] = []
    while True:
        pages += 1
        url = _api_url(field, value, limit, offset)

        def fetch_page(target: str = url) -> dict[str, Any]:
            return http.get_json(target, config.ESEF_API_TIMEOUT_S)

        payload = _with_retry(fetch_page, f"recherche {value}")
        results = payload.get("results")
        page = (
            [row for row in results if isinstance(row, dict)] if isinstance(results, list) else []
        )
        raw_rows.extend(page)
        offset += len(page)
        total = payload.get("total_count")
        if len(page) < limit:
            break
        if isinstance(total, int) and offset >= total:
            break
        if not page:
            break
        if pages >= config.ESEF_MAX_PAGES:
            logger.warning(
                "ESEF recherche %s : plafond de %d pages atteint (%d enregistrements)",
                safe_label(value),
                pages,
                offset,
            )
            break
    return raw_rows


def search_filings(
    ticker: object, client: EsefHttpClient | None = None, isin: str | None = None
) -> list[dict[str, Any]]:
    """Recherche les dépôts ESEF `.zip`/`.xbri` d'un ticker, paquet par page.

    La recherche passe d'abord par le mnémonique Euronext ; si elle ne renvoie
    aucun enregistrement et qu'un `isin` valide est fourni, elle est rejouée sur
    l'ISIN (mnémoniques DILA erronés ou périmés). Un mnémonique inexploitable
    sans ISIN lève `ValueError`. Si plusieurs ISIN distincts reviennent, garde
    l'ISIN majoritaire et journalise un avertissement. Les doublons de
    `file_id` sont écartés.
    """
    key = normalize_ticker(ticker)
    fallback = normalize_isin(isin)
    http = client if client is not None else UrllibHttpClient()
    try:
        code: str | None = mnemonic(key)
    except ValueError:
        if fallback is None:
            raise
        code = None
    raw_rows = _fetch_rows(http, _FIELD_MNEMONIC, code) if code is not None else []
    if not raw_rows and fallback is not None:
        logger.info(
            "ESEF %s : aucun dépôt sous le mnémonique %s, repli sur l'ISIN %s",
            safe_label(key),
            safe_label(code or "-"),
            safe_label(fallback),
        )
        raw_rows = _fetch_rows(http, _FIELD_ISIN, fallback)
        code = fallback

    mapped = [record for row in raw_rows if (record := _map_record(row, key)) is not None]
    isins = Counter(record["isin"] for record in mapped if record["isin"])
    if len(isins) > 1:
        majority = sorted(isins.items(), key=lambda item: (-item[1], item[0]))[0][0]
        logger.warning(
            "ESEF mnémonique %s : plusieurs ISIN distincts (%s), garde l'ISIN majoritaire %s",
            safe_label(code or key),
            safe_label(", ".join(sorted(isins))),
            safe_label(majority),
        )
        mapped = [record for record in mapped if not record["isin"] or record["isin"] == majority]
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for record in mapped:
        if record["file_id"] in seen:
            continue
        seen.add(record["file_id"])
        unique.append(record)
    return unique


def download_filing(url: str, path: str | Path, client: EsefHttpClient | None = None) -> int:
    """Télécharge un dépôt en flux vers `path` (retry borné sur erreur transitoire).

    Renvoie le volume téléchargé en octets. Une 403/404 n'est jamais réessayée
    ni contournée : l'erreur remonte avec son message HTTP.
    """
    http = client if client is not None else UrllibHttpClient()
    target = Path(path)
    filename = PurePosixPath(urllib.parse.urlsplit(url).path).name or url

    def attempt() -> int:
        with target.open("wb") as dest:
            return http.download(url, dest, timeout=config.ESEF_DOWNLOAD_TIMEOUT_S)

    return _with_retry(attempt, f"téléchargement {filename}")


# --- Persistance et lectures --------------------------------------------------


def _fact_row(fact: Fact | dict[str, Any]) -> dict[str, Any]:
    if isinstance(fact, Fact):
        return {
            "concept": fact.concept,
            "period_start": fact.period_start,
            "period_end": fact.period_end,
            "value": fact.value,
            "unit": fact.unit,
            "decimals": fact.decimals,
        }
    return {
        "concept": str(fact["concept"]),
        "period_start": fact.get("period_start"),
        "period_end": str(fact["period_end"]),
        "value": float(fact["value"]),
        "unit": str(fact.get("unit", "")),
        "decimals": fact.get("decimals"),
    }


def save_filing(
    filing: dict[str, Any], facts: Sequence[Fact | dict[str, Any]] | None = None
) -> int:
    """Enregistre un dépôt et ses faits en une transaction ; renvoie le nb de faits."""
    file_id = _as_text(filing.get("file_id"))
    if not file_id:
        raise ValueError("Identifiant de dépôt (file_id) requis")
    status = filing.get("status")
    if status not in config.ESEF_STATUSES:
        raise ValueError(
            f"Statut ESEF invalide : {status!r} — attendu {', '.join(config.ESEF_STATUSES)}"
        )
    rows = [_fact_row(fact) for fact in (facts or [])]
    normalized = {
        "file_id": file_id,
        "ticker": normalize_ticker(filing.get("ticker")),
        "isin": filing.get("isin"),
        "lei": filing.get("lei"),
        "company": filing.get("company"),
        "published_at": filing.get("published_at"),
        "title": filing.get("title"),
        "url": filing.get("url"),
        "period_end": filing.get("period_end"),
        "status": status,
        "error": filing.get("error"),
        "fact_count": len(rows),
        "processed_at": filing.get("processed_at") or datetime.now(UTC).isoformat(),
    }
    return cache.save_esef_filing(normalized, rows)


def list_filings(ticker: object | None = None) -> list[dict[str, Any]]:
    """Dépôts enregistrés (filtrés par ticker si fourni)."""
    key = normalize_ticker(ticker) if ticker is not None else None
    return cache.list_esef_filings(key)


def known_tickers() -> list[str]:
    """Tickers déjà présents dans `esef_filings` (option `--all-known`)."""
    return cache.list_esef_known_tickers()


def facts_latest(ticker: object) -> FactsDict:
    """Lecture « dernière version » : dépôt `ok` publié le plus récemment."""
    return cache.esef_facts_latest(normalize_ticker(ticker))


def facts_as_reported(ticker: object) -> FactsDict:
    """Lecture « telle que publiée » : dépôt dont l'exercice est celui du fait."""
    return cache.esef_facts_as_reported(normalize_ticker(ticker))


def purge_fundamentals_cache(ticker: object) -> None:
    """Purge le cache des comptes du ticker après de nouveaux faits ESEF.

    Supprime aussi le marqueur négatif `fundamentals_missing` : un titre mis en
    cache « sans comptes » avant la collecte doit relire les faits officiels,
    pas rester à None pendant le TTL négatif.
    """
    key = normalize_ticker(ticker)
    cache.purge_kind(key, "fundamentals")
    cache.purge_kind(key, "fundamentals_missing")


def record_sync_run(summary: dict[str, Any]) -> None:
    """Enregistre l'instant et le résumé de la dernière exécution du collecteur."""
    cache.save_esef_sync_state({"finished_at": datetime.now(UTC).isoformat(), **dict(summary)})


def last_sync_run() -> dict[str, Any] | None:
    """Dernière exécution enregistrée du collecteur (None si jamais lancée)."""
    return cache.get_esef_sync_state()
