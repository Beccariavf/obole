"""Calendrier (#47) — service, route et lecture de `dividend_date`, sans réseau.

Le cache est isolé sur une base temporaire. Les identités sont fournies par une
fonction de remplacement : aucun test ne dépend de la date du jour ni de
yfinance (la preuve réseau vit hors suite, cf. fiche §Validation).
"""

from __future__ import annotations

import tempfile
from datetime import date, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from obole import config
from obole.data import cache, yahoo
from obole.models import CompanyKind, Fundamentals, Identity
from obole.services import calendar as calendar_service

TODAY = date(2026, 6, 15)


@pytest.fixture(autouse=True)
def _isolated_db():
    """Isole le cache sur une base temporaire (évite de toucher cache.sqlite)."""
    _orig = config.CACHE_DB
    config.CACHE_DB = tempfile.mktemp(suffix=".sqlite")
    yield
    config.CACHE_DB = _orig


def _identity(ticker: str, **overrides) -> Identity:
    values = {
        "ticker": ticker,
        "name": f"Société {ticker}",
        "currency": "EUR",
        "kind": CompanyKind.INDUSTRIAL,
        "model_version": yahoo.MODEL_VERSION,
    }
    values.update(overrides)
    return Identity(**values)


def _patch_identities(monkeypatch, identities: dict[str, Identity]):
    def fake(ticker: str, _last_price: float | None) -> Identity:
        found = identities.get(ticker)
        if found is None:
            raise yahoo.TickerNotFound(ticker)
        return found

    monkeypatch.setattr(calendar_service.yahoo, "fetch_identity", fake)


def _seed_dividend_history(ticker: str, events: dict[str, float]) -> None:
    cache.put(
        ticker,
        "fundamentals",
        Fundamentals(
            table=pd.DataFrame(),
            kind=CompanyKind.INDUSTRIAL,
            available_years=0,
            fetched_at=date(2026, 1, 1),
            dividend={"events": events},
            model_version=yahoo.MODEL_VERSION,
        ),
    )


def _seed_positions(monkeypatch, rows: list[dict]) -> None:
    monkeypatch.setattr(calendar_service.portfolio_service, "positions", lambda *a, **k: rows)


class TestScope:
    def test_portfolio_and_watchlist_are_unioned_and_labelled(self, monkeypatch):
        cache.upsert_watch_item("AI.PA", 1)
        _seed_positions(
            monkeypatch,
            [
                {"ticker": "RI.PA", "quantity": 12.0},
                {"ticker": "AI.PA", "quantity": 3.0},
                {"ticker": "ZERO.PA", "quantity": 0.0},  # soldée : hors périmètre
            ],
        )
        _patch_identities(
            monkeypatch,
            {
                "RI.PA": _identity("RI.PA", next_earnings="2026-07-01"),
                "AI.PA": _identity("AI.PA", next_earnings="2026-07-02"),
            },
        )

        data = calendar_service.build(today=TODAY)

        assert [e["ticker"] for e in data["events"]] == ["RI.PA", "AI.PA"]
        assert data["events"][0]["in_lists"] == ["portefeuille"]
        assert data["events"][1]["in_lists"] == ["portefeuille", "watchlist"]

    def test_indices_are_opt_in(self, monkeypatch):
        cache.upsert_watch_item("AI.PA", 1)
        _seed_positions(monkeypatch, [])
        _patch_identities(
            monkeypatch,
            {
                "AI.PA": _identity("AI.PA", next_earnings="2026-07-01"),
                "MC.PA": _identity("MC.PA", next_earnings="2026-07-01"),
            },
        )
        definitions = [{"name": "Luxe", "tickers": ["MC.PA", "AI.PA"]}]
        monkeypatch.setattr(
            calendar_service.indices_service, "flat_definitions", lambda: definitions
        )

        without = calendar_service.build(today=TODAY)
        assert [e["ticker"] for e in without["events"]] == ["AI.PA"]

        with_indices = calendar_service.build(include_indices=True, today=TODAY)
        assert [e["ticker"] for e in with_indices["events"]] == ["AI.PA", "MC.PA"]
        # AI.PA est dans l'indice ET la watchlist : les deux provenances sont dites.
        ai = next(e for e in with_indices["events"] if e["ticker"] == "AI.PA")
        assert ai["in_lists"] == ["watchlist", "indice"]


class TestEvents:
    def test_estimated_earnings_are_filtered_out(self, monkeypatch):
        cache.upsert_watch_item("RI.PA", 1)
        _seed_positions(monkeypatch, [])
        _patch_identities(
            monkeypatch,
            {
                "RI.PA": _identity(
                    "RI.PA",
                    next_earnings="2026-07-01",
                    next_earnings_estimated=True,
                )
            },
        )
        assert calendar_service.build(today=TODAY)["events"] == []

    def test_unknown_estimate_flag_is_kept(self, monkeypatch):
        """Seul `True` écarte un résultat : une estimation inconnue reste listée."""
        cache.upsert_watch_item("RI.PA", 1)
        _seed_positions(monkeypatch, [])
        _patch_identities(
            monkeypatch,
            {"RI.PA": _identity("RI.PA", next_earnings="2026-07-01", next_earnings_estimated=None)},
        )
        events = calendar_service.build(today=TODAY)["events"]
        assert [(e["kind"], e["past"]) for e in events] == [("earnings", False)]

    def test_window_marks_the_past_and_drops_the_outside(self, monkeypatch):
        cache.upsert_watch_item("RI.PA", 1)
        _seed_positions(monkeypatch, [])
        # Résultat pile sur la borne passée (inclus), détachement un jour avant
        # (exclu), paiement un jour après la borne future (exclu).
        _patch_identities(
            monkeypatch,
            {
                "RI.PA": _identity(
                    "RI.PA",
                    next_earnings=(TODAY - timedelta(days=config.CALENDAR_PAST_DAYS)).isoformat(),
                    ex_dividend=(TODAY - timedelta(days=config.CALENDAR_PAST_DAYS + 1)).isoformat(),
                    dividend_date=(
                        TODAY + timedelta(days=config.CALENDAR_FUTURE_DAYS + 1)
                    ).isoformat(),
                )
            },
        )

        data = calendar_service.build(today=TODAY)

        assert [(e["kind"], e["past"]) for e in data["events"]] == [("earnings", True)]
        assert data["window"] == {
            "start": (TODAY - timedelta(days=config.CALENDAR_PAST_DAYS)).isoformat(),
            "end": (TODAY + timedelta(days=config.CALENDAR_FUTURE_DAYS)).isoformat(),
        }

    def test_dividend_amount_and_expected_total(self, monkeypatch):
        cache.upsert_watch_item("RI.PA", 1)
        _seed_positions(monkeypatch, [{"ticker": "RI.PA", "quantity": 10.0}])
        _seed_dividend_history("RI.PA", {"2025-11-20": 2.10, "2026-07-08": 2.35})
        _patch_identities(
            monkeypatch,
            {
                "RI.PA": _identity(
                    "RI.PA",
                    ex_dividend="2026-06-20",
                    dividend_date="2026-07-08",
                )
            },
        )

        events = calendar_service.build(today=TODAY)["events"]

        assert [e["kind"] for e in events] == ["ex_dividend", "dividend_payment"]
        for event in events:
            assert event["amount_per_share"] == 2.35  # le DERNIER versé
            assert event["amount_note"] == "dernier versé"
            assert event["expected_total"] == pytest.approx(23.5)
        assert events[1]["past"] is False

    def test_watchlist_row_has_zero_quantity_and_no_total(self, monkeypatch):
        cache.upsert_watch_item("AI.PA", 2)
        _seed_positions(monkeypatch, [])
        cache.put("AI.PA", "info", {"lastDividendValue": 1.5})
        _patch_identities(monkeypatch, {"AI.PA": _identity("AI.PA", dividend_date="2026-07-10")})

        (event,) = calendar_service.build(today=TODAY)["events"]

        assert event["amount_per_share"] == 1.5  # repli `info` (cache)
        assert event["held_qty"] == 0.0
        assert event["expected_total"] is None
        assert event["currency"] == "EUR"

    def test_events_are_sorted_by_date_then_ticker(self, monkeypatch):
        cache.upsert_watch_item("ZZ.PA", 1)
        cache.upsert_watch_item("AA.PA", 1)
        cache.upsert_watch_item("MM.PA", 1)
        _seed_positions(monkeypatch, [])
        _patch_identities(
            monkeypatch,
            {
                "ZZ.PA": _identity("ZZ.PA", next_earnings="2026-06-20"),
                "AA.PA": _identity("AA.PA", next_earnings="2026-07-01"),
                "MM.PA": _identity("MM.PA", next_earnings="2026-06-20"),
            },
        )

        events = calendar_service.build(today=TODAY)["events"]

        assert [e["ticker"] for e in events] == ["MM.PA", "ZZ.PA", "AA.PA"]


class TestErrors:
    def test_a_real_network_failure_is_reported(self, monkeypatch):
        """Le VRAI chemin d'échec : `info` muet, pas un `fetch_identity` qui lève.

        `fetch_identity` ne lève pas sur une panne : il rend une identité vide
        sans la cacher. Le service doit la traduire en warning explicite.
        """

        class _Muette:
            info = None  # `_with_retry` rend None sans lever

        cache.upsert_watch_item("RI.PA", 1)
        _seed_positions(monkeypatch, [])
        monkeypatch.setattr(yahoo.yf, "Ticker", lambda *_a, **_k: _Muette())

        data = calendar_service.build(today=TODAY)

        assert data["events"] == []
        assert data["warnings"] == ["RI.PA : identité indisponible (réseau ou source muette)"]

    def test_a_broken_ticker_is_skipped_and_reported(self, monkeypatch):
        cache.upsert_watch_item("BAD.PA", 1)
        cache.upsert_watch_item("RI.PA", 1)
        _seed_positions(monkeypatch, [])
        _patch_identities(monkeypatch, {"RI.PA": _identity("RI.PA", next_earnings="2026-07-01")})

        data = calendar_service.build(today=TODAY)

        assert [e["ticker"] for e in data["events"]] == ["RI.PA"]
        assert len(data["warnings"]) == 1
        assert data["warnings"][0].startswith("BAD.PA : ")


class TestIdentityCache:
    def test_cached_identity_without_the_new_field_stays_valid(self, monkeypatch):
        """Une identité cachée AVANT #47 vaut toujours : `dividend_date` -> None."""
        cache.put(
            "RI.PA",
            "identity",
            Identity(
                ticker="RI.PA",
                name="Pernod Ricard",
                industry="Beverages",
                model_version=yahoo.MODEL_VERSION,
            ),
        )

        class _Boom:
            def __getattr__(self, name):
                raise AssertionError(f"appel réseau inattendu ({name})")

        monkeypatch.setattr(yahoo.yf, "Ticker", lambda *_a, **_k: _Boom())

        identity = yahoo.fetch_identity("RI.PA", None)
        assert identity.name == "Pernod Ricard"
        assert identity.dividend_date is None

    def test_calendar_is_read_once_and_feeds_both_dates(self, monkeypatch):
        calls = {"calendar": 0}

        class _FakeTicker:
            @property
            def info(self):
                return {
                    "longName": "Pernod Ricard",
                    "sector": "Consumer Defensive",
                    "currency": "EUR",
                    "earningsTimestamp": 1790000000,
                    "isEarningsDateEstimate": False,
                }

            @property
            def calendar(self):
                calls["calendar"] += 1
                return {
                    "Earnings Date": [date(2026, 8, 27)],
                    "Dividend Date": date(2026, 7, 8),
                }

        monkeypatch.setattr(yahoo.yf, "Ticker", lambda *_a, **_k: _FakeTicker())

        identity = yahoo.fetch_identity("RI.PA", 100.0)

        assert identity.dividend_date == "2026-07-08"
        assert calls["calendar"] == 1

    def test_calendar_failure_is_not_fatal(self, monkeypatch):
        class _FakeTicker:
            info = {"longName": "Société X", "sector": "Industrials"}

            @property
            def calendar(self):
                raise RuntimeError("calendar indisponible")

        monkeypatch.setattr(yahoo.yf, "Ticker", lambda *_a, **_k: _FakeTicker())

        identity = yahoo.fetch_identity("XX.PA", None)

        assert identity.name == "Société X"
        assert identity.dividend_date is None


class TestApi:
    @pytest.fixture
    def client(self):
        from obole.api.app import app

        return TestClient(app)

    def test_route_returns_events_and_meta_exposes_the_window(self, client, monkeypatch):
        cache.upsert_watch_item("RI.PA", 1)
        _seed_positions(monkeypatch, [{"ticker": "RI.PA", "quantity": 2.0}])
        cache.put("RI.PA", "info", {"lastDividendValue": 2.0})
        soon = (date.today() + timedelta(days=5)).isoformat()
        _patch_identities(monkeypatch, {"RI.PA": _identity("RI.PA", dividend_date=soon)})

        payload = client.get("/api/calendar").json()

        assert [e["kind"] for e in payload["events"]] == ["dividend_payment"]
        assert payload["events"][0]["expected_total"] == pytest.approx(4.0)
        assert payload["warnings"] == []
        assert payload["window"]["start"] < payload["window"]["end"]

        meta = client.get("/api/meta").json()
        assert meta["calendar"] == {
            "past_days": config.CALENDAR_PAST_DAYS,
            "future_days": config.CALENDAR_FUTURE_DAYS,
        }

    def test_route_forwards_the_indices_flag(self, client, monkeypatch):
        seen: list[bool] = []

        def fake_build(include_indices: bool = False, today: date | None = None) -> dict:
            seen.append(include_indices)
            return {"events": [], "warnings": [], "window": {"start": "", "end": ""}}

        monkeypatch.setattr(calendar_service, "build", fake_build)

        assert client.get("/api/calendar?indices=1").status_code == 200
        assert client.get("/api/calendar").status_code == 200
        assert seen == [True, False]
