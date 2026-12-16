"""Collecte ESEF (#50) : orchestration du lot de dépôts officiels.

Pour chaque ticker demandé : recherche des dépôts via `data/esef.py`, saute
ceux déjà enregistrés (sauf statut `error`, retenté), télécharge en flux vers
un fichier temporaire supprimé dans un `finally`, analyse (`data/ixbrl.py`),
puis écrit dépôt + faits atomiquement. Séquentiel avec une pause entre deux
téléchargements ; un dépôt en échec est isolé (statut `error` + message) sans
arrêter le lot.
"""

from __future__ import annotations

import os
import tempfile
import time
import urllib.parse
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from obole import config
from obole.data import cache, esef, ixbrl
from obole.data import screener as screener_data
from obole.observability import get_logger, safe_label

logger = get_logger(__name__)


@dataclass
class SyncSummary:
    """Résumé final d'une exécution de collecte."""

    found: int = 0
    processed: int = 0
    skipped: int = 0
    errors: int = 0
    facts_written: int = 0
    bytes_downloaded: int = 0


def _ordered_union(*groups: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for group in groups:
        for ticker in group:
            try:
                key = esef.normalize_ticker(ticker)
            except ValueError:
                continue
            if key not in seen:
                seen.add(key)
                result.append(key)
    return result


def universe_tickers() -> list[str]:
    """Univers `--universe` : screener FR ≥ `ESEF_UNIVERSE_MIN_CAP` ∪ watchlist ∪ portefeuille.

    Le screener est interrogé avec le seuil de capitalisation ; s'il retombe en
    `fallback` (Yahoo indisponible), on journalise l'avertissement et on repart
    de `config.UNIVERSE_FR` ∪ watchlist ∪ positions détenues. Ordre stable :
    base screener, puis watchlist triée, puis portefeuille trié, sans doublon.
    """
    try:
        universe = screener_data.fetch_universe(min_market_cap=config.ESEF_UNIVERSE_MIN_CAP)
    except Exception:  # noqa: BLE001 — dégradation : repli local journalisé
        logger.warning("ESEF univers : screener indisponible", exc_info=True)
        universe = {"tickers": [], "source": "fallback"}
    if universe.get("source") == "fallback":
        logger.warning(
            "ESEF univers : source Yahoo indisponible — repli sur watchlist ∪ "
            "portefeuille ∪ config.UNIVERSE_FR"
        )
        base = list(config.UNIVERSE_FR)
    else:
        base = [str(t) for t in universe.get("tickers", []) if isinstance(t, str)]
    watchlist = sorted(
        (str(item.get("ticker", "")) for item in cache.list_watch_items()),
        key=str.upper,
    )
    try:
        from obole.services import portfolio as portfolio_service

        positions = sorted(
            (str(row.get("ticker", "")) for row in portfolio_service.positions()),
            key=str.upper,
        )
    except Exception:  # noqa: BLE001 — portefeuille illisible : on continue sans
        logger.warning("ESEF univers : positions du portefeuille indisponibles", exc_info=True)
        positions = []
    return _ordered_union(base, watchlist, positions)


def resolve_tickers(
    tickers: list[str] | None, all_known: bool, universe: bool = False
) -> list[str]:
    """Tickers à traiter : explicites, univers (`--universe`), connus (`--all-known`)."""
    explicit = [esef.normalize_ticker(ticker) for ticker in (tickers or [])]
    if not explicit and not all_known and not universe:
        raise ValueError("Indiquez au moins un --ticker ou --all-known (ou --universe)")
    universe_list = universe_tickers() if universe else []
    known = esef.known_tickers() if all_known else []
    return _ordered_union(explicit, universe_list, known)


def _temp_suffix(url: str) -> str:
    suffix = Path(urllib.parse.urlsplit(url).path).suffix.lower()
    return suffix if suffix in config.ESEF_FILE_EXTENSIONS else ".pkg"


def _record_error(record: dict[str, Any], message: str, summary: SyncSummary) -> None:
    """Écrit (best-effort) la ligne `error` du dépôt ; le lot continue toujours."""
    summary.errors += 1
    logger.error(
        "ESEF %s : dépôt %s en erreur : %s",
        safe_label(record.get("ticker")),
        safe_label(record.get("file_id")),
        safe_label(message),
    )
    try:
        esef.save_filing(
            {
                **record,
                "period_end": None,
                "status": "error",
                "error": message,
            },
            [],
        )
    except Exception as exc:  # noqa: BLE001 — l'échec isolé ne doit pas arrêter le lot
        logger.error(
            "ESEF %s : impossible d'enregistrer l'erreur du dépôt %s (%s)",
            safe_label(record.get("ticker")),
            safe_label(record.get("file_id")),
            type(exc).__name__,
        )


def _process_record(
    record: dict[str, Any],
    client: esef.EsefHttpClient | None,
    summary: SyncSummary,
) -> None:
    tmp_path: str | None = None
    try:
        fd, tmp_path = tempfile.mkstemp(
            prefix="obole-esef-", suffix=_temp_suffix(str(record.get("url") or ""))
        )
        os.close(fd)
        downloaded = esef.download_filing(str(record["url"]), tmp_path, client=client)
        summary.bytes_downloaded += downloaded
        with open(tmp_path, "rb") as stream:
            parsed = ixbrl.parse_source(stream)
        facts = parsed.facts if parsed.status == "ok" else []
        written = esef.save_filing(
            {
                **record,
                "period_end": parsed.period_end,
                "status": parsed.status,
                "error": None,
            },
            facts,
        )
        summary.processed += 1
        summary.facts_written += written
        logger.info(
            "ESEF %s : dépôt %s traité (%s, exercice %s, %d faits, %d octets)",
            safe_label(record.get("ticker")),
            safe_label(record.get("file_id")),
            parsed.status,
            parsed.period_end or "-",
            written,
            downloaded,
        )
    except Exception as exc:  # noqa: BLE001 — isole un dépôt, le lot continue
        message = str(exc) or type(exc).__name__
        _record_error(record, message, summary)
    finally:
        if tmp_path is not None:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except OSError:
                logger.warning(
                    "ESEF : fichier temporaire non supprimé (%s)",
                    safe_label(tmp_path),
                )


def run_sync(
    tickers: list[str] | None = None,
    all_known: bool = False,
    client: esef.EsefHttpClient | None = None,
    universe: bool = False,
) -> SyncSummary:
    """Collecte les dépôts ESEF des tickers demandés et renvoie le résumé."""
    summary = SyncSummary()
    targets = resolve_tickers(tickers, all_known, universe=universe)
    downloaded_any = False
    for ticker in targets:
        facts_before = summary.facts_written
        existing = {row["file_id"]: row for row in esef.list_filings(ticker)}
        try:
            records = esef.search_filings(ticker, client=client, isin=esef.known_isin(ticker))
        except ValueError as exc:
            # Ticker sans mnémonique Euronext exploitable (indice, crypto, symbole
            # exotique de la watchlist/portefeuille) : simple « aucun dépôt »,
            # le lot continue et cette valeur n'est pas comptée en erreur.
            logger.warning(
                "ESEF %s : ticker ignoré (mnémonique Euronext inexploitable : %s)",
                safe_label(ticker),
                safe_label(str(exc)),
            )
            continue
        except esef.EsefHttpError as exc:
            summary.errors += 1
            logger.error(
                "ESEF %s : recherche impossible (%s)",
                safe_label(ticker),
                safe_label(str(exc)),
            )
            continue
        summary.found += len(records)
        logger.info(
            "ESEF %s : %d dépôt(s) trouvé(s) dans la source officielle",
            safe_label(ticker),
            len(records),
        )
        for record in records:
            file_id = str(record["file_id"])
            previous = existing.get(file_id)
            if previous is not None and previous["status"] != "error":
                summary.skipped += 1
                logger.info(
                    "ESEF %s : dépôt %s ignoré (déjà %s)",
                    safe_label(ticker),
                    safe_label(file_id),
                    safe_label(previous["status"]),
                )
                continue
            if downloaded_any:
                time.sleep(config.ESEF_REQUEST_PAUSE_S)
            downloaded_any = True
            _process_record(record, client, summary)
        if summary.facts_written > facts_before:
            # De nouveaux faits officiels modifient potentiellement la fiche :
            # on purge le cache fundamentals du ticker (la fiche relit).
            esef.purge_fundamentals_cache(ticker)
            logger.info(
                "ESEF %s : cache fundamentals purgé (%d nouveaux faits)",
                safe_label(ticker),
                summary.facts_written - facts_before,
            )
    logger.info(
        "ESEF terminé : %d trouvés, %d traités, %d ignorés, %d en erreur, "
        "%d faits écrits, %d octets téléchargés",
        summary.found,
        summary.processed,
        summary.skipped,
        summary.errors,
        summary.facts_written,
        summary.bytes_downloaded,
    )
    try:
        esef.record_sync_run(asdict(summary))
    except Exception:  # noqa: BLE001 — le résumé de statut ne casse pas le lot
        logger.warning("ESEF : résumé de dernière exécution non enregistré", exc_info=True)
    return summary
