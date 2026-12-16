"""Comptes officiels ESEF : statut de collecte et lecture mappée (#50).

Cas d'usage partagé par les routes REST et l'outil MCP `get_official_accounts`.
La logique de correspondance reste pure (`engine/esef_mapping.py`) ; ce module
ne fait qu'assembler les faits officiels (`data/esef.py`), le contexte de la
valeur (schéma/profil/devise via l'identité) et le statut de la collecte.
"""

from __future__ import annotations

import re
from typing import Any

from obole import config
from obole.data import esef as esef_data
from obole.data import yahoo
from obole.engine.esef_mapping import map_facts
from obole.engine.financial import financial_profile
from obole.models import CompanyKind

VERSIONS = ("latest", "reported")
_STATUS_ORDER = config.ESEF_STATUSES
_RECENT_ERRORS_LIMIT = 20
_TICKER_RE = re.compile(r"^[A-Z0-9.\-=^]{1,24}$")


def normalize_ticker(raw: object) -> str:
    """Ticker Yahoo nettoyé (majuscules) ou `ValueError` si vide/illisible."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Ticker requis")
    key = raw.strip().upper()
    if not _TICKER_RE.match(key):
        raise ValueError(f"Ticker invalide : {raw!r}")
    return key


def _identity_context(ticker: str, *, allow_network: bool) -> tuple[CompanyKind, str, str | None]:
    """Schéma, profil et devise yfinance d'une valeur (cache d'abord)."""
    ident = yahoo.fetch_identity_cached(ticker)
    if ident is None and allow_network:
        try:
            ident = yahoo.fetch_identity(ticker, None)
        except Exception:  # noqa: BLE001 — contexte optionnel : repli neutre
            ident = None
    if ident is None:
        return CompanyKind.INDUSTRIAL, config.FINANCIAL_PROFILE_DEFAULT, None
    kind = ident.kind
    if kind is CompanyKind.FINANCIAL:
        profile = financial_profile(ident.industry)
    else:
        profile = config.FINANCIAL_PROFILE_DEFAULT
    return kind, profile, ident.financial_currency or ident.currency


def status() -> dict[str, Any]:
    """Statut de la collecte ESEF : couverture, dépôts par statut, erreurs."""
    filings = esef_data.list_filings(None)
    counts = {name: 0 for name in _STATUS_ORDER}
    for filing in filings:
        key = str(filing.get("status"))
        if key in counts:
            counts[key] += 1
    covered = sorted({str(filing["ticker"]) for filing in filings if filing.get("status") == "ok"})
    errors = [filing for filing in filings if filing.get("status") == "error"]
    errors.sort(
        key=lambda row: (str(row.get("processed_at") or ""), str(row.get("file_id") or "")),
        reverse=True,
    )
    recent_errors = [
        {
            "ticker": row.get("ticker"),
            "file_id": row.get("file_id"),
            "message": row.get("error"),
            "processed_at": row.get("processed_at"),
        }
        for row in errors[:_RECENT_ERRORS_LIMIT]
    ]
    state = esef_data.last_sync_run()
    last_run = state.get("finished_at") if state else None
    if last_run is None:
        processed = [str(row.get("processed_at")) for row in filings if row.get("processed_at")]
        last_run = max(processed) if processed else None
    last_summary = None
    if state:
        last_summary = {
            key: state.get(key)
            for key in (
                "found",
                "processed",
                "skipped",
                "errors",
                "facts_written",
                "bytes_downloaded",
            )
        }
    return {
        "covered_tickers": len(covered),
        "filings_by_status": counts,
        "last_run": last_run,
        "last_summary": last_summary,
        "recent_errors": recent_errors,
    }


def accounts(ticker: object, version: str = "latest") -> dict[str, Any]:
    """Comptes officiels mappés d'une valeur + liste de ses dépôts ESEF."""
    key = normalize_ticker(ticker)
    if version not in VERSIONS:
        raise ValueError(f"Version ESEF invalide : {version!r} (attendu : {', '.join(VERSIONS)})")
    filings = esef_data.list_filings(key)
    if version == "latest":
        facts = esef_data.facts_latest(key)
    else:
        facts = esef_data.facts_as_reported(key)
    kind, profile, currency = _identity_context(key, allow_network=bool(facts))
    mapped = map_facts(facts, kind, profile, currency)
    years = sorted(mapped, reverse=True)
    return {
        "ticker": key,
        "version": version,
        "kind": kind.value,
        "profile": profile if kind is CompanyKind.FINANCIAL else None,
        "currency": currency,
        "years": years,
        "metrics_by_year": {
            str(year): {metric: mapped[year][metric] for metric in sorted(mapped[year])}
            for year in years
        },
        "filings": filings,
    }
