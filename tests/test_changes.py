"""Journal des changements (#36) — helpers de cache, service et enregistrement.

Le cache est isolé sur une base temporaire ; les photos sont synthétiques, donc
aucun appel réseau. Les deux derniers tests exercent le classement de watchlist
avec les analyses factices de `tests/test_watchlist.py`.
"""

from __future__ import annotations

import sqlite3
import tempfile
from datetime import date

import pytest

from obole import config
from obole.data import cache
from obole.engine import labels


@pytest.fixture(autouse=True)
def _isolated_db():
    """Isole le cache sur une base temporaire (évite de toucher cache.sqlite)."""
    _orig = config.CACHE_DB
    config.CACHE_DB = tempfile.mktemp(suffix=".sqlite")
    yield
    config.CACHE_DB = _orig


def _snap(ticker: str, day: str, **overrides) -> dict:
    """Photo synthétique complète, surchargeable champ par champ."""
    row = {
        "ticker": ticker,
        "day": day,
        "tier": 1,
        "price": 100.0,
        "z": 0.0,
        "safety_margin_pct": 0.0,
        "pot_5y_pct": 0.0,
        "trend_gap_pct": 0.0,
        "trend_bullish": True,
        "recorded_at": 1.0,
    }
    row.update(overrides)
    return row


# --- Helpers de cache --------------------------------------------------------


class TestSnapshotsCache:
    def test_upsert_replaces_the_same_day(self):
        cache.upsert_snapshots([_snap("ri.pa", "2026-01-05", z=-1.0), _snap("AI.PA", "2026-01-05")])
        cache.upsert_snapshots([_snap("RI.PA", "2026-01-05", z=-2.5)])
        rows = cache.list_snapshots()
        assert [r["ticker"] for r in rows] == ["AI.PA", "RI.PA"]
        assert rows[1]["z"] == -2.5  # la dernière exécution du jour gagne
        assert len(rows) == 2

    def test_list_orders_and_filters_by_day(self):
        cache.upsert_snapshots(
            [
                _snap("ZZ.PA", "2026-01-01"),
                _snap("ZZ.PA", "2026-01-10"),
                _snap("AA.PA", "2026-01-05"),
            ]
        )
        assert [(r["ticker"], r["day"]) for r in cache.list_snapshots()] == [
            ("AA.PA", "2026-01-05"),
            ("ZZ.PA", "2026-01-01"),
            ("ZZ.PA", "2026-01-10"),
        ]
        assert [r["day"] for r in cache.list_snapshots("2026-01-05")] == [
            "2026-01-05",
            "2026-01-10",
        ]

    def test_for_ticker_and_boolean_roundtrip(self):
        cache.upsert_snapshots(
            [
                _snap("RI.PA", "2026-01-01", trend_bullish=None),
                _snap("RI.PA", "2026-01-02", trend_bullish=False),
                _snap("AI.PA", "2026-01-02"),
            ]
        )
        rows = cache.list_snapshots_for_ticker("ri.pa")
        assert [r["trend_bullish"] for r in rows] == [None, False]
        assert cache.list_snapshots_for_ticker("RI.PA", "2026-01-02")[0]["day"] == "2026-01-02"

    def test_empty_batch_is_a_noop(self):
        assert cache.upsert_snapshots([]) == 0
        assert cache.list_snapshots() == []


# --- Service -----------------------------------------------------------------


class TestChangesSince:
    def _seed_all_events(self):
        cache.upsert_snapshots(
            [
                _snap(
                    "AAA.PA",
                    "2026-01-01",
                    tier=3,
                    price=100.0,
                    z=-2.5,
                    safety_margin_pct=-5.0,
                    pot_5y_pct=3.0,
                    trend_gap_pct=-4.0,
                    trend_bullish=False,
                ),
                _snap(
                    "AAA.PA",
                    "2026-01-10",
                    tier=2,
                    price=110.0,
                    z=-0.5,
                    safety_margin_pct=3.0,
                    pot_5y_pct=7.0,
                    trend_gap_pct=2.0,
                    trend_bullish=True,
                ),
                _snap("ZZZ.PA", "2026-01-01", tier=1, z=0.1),
                _snap("ZZZ.PA", "2026-01-10", tier=1, z=0.1),
            ]
        )

    def test_detects_the_four_events_and_sorts_changed_first(self):
        from obole.services import changes

        self._seed_all_events()
        out = changes.changes_since("2026-01-05")

        assert out["since"] == "2026-01-05"
        assert out["count"] == 2
        assert out["changed_count"] == 1
        # Le titre qui a bougé passe avant l'ordre alphabétique.
        assert [entry["ticker"] for entry in out["tickers"]] == ["AAA.PA", "ZZZ.PA"]

        aaa = out["tickers"][0]
        assert aaa["baseline"] == "snapshot"
        assert (aaa["baseline_day"], aaa["latest_day"]) == ("2026-01-01", "2026-01-10")
        events = {event["type"]: event for event in aaa["events"]}
        assert set(events) == {"z_label", "margin_sign", "trend_flip", "tier_change"}
        assert events["z_label"] == {
            "type": "z_label",
            "from": labels.label_distance_sigma(-2.5).label,
            "to": labels.label_distance_sigma(-0.5).label,
        }
        assert events["margin_sign"] == {"type": "margin_sign", "from": -1, "to": 1}
        assert events["trend_flip"] == {"type": "trend_flip", "from": False, "to": True}
        assert events["tier_change"] == {"type": "tier_change", "from": 3, "to": 2}

        assert aaa["baseline_values"]["price"] == 100.0
        assert aaa["current_values"]["price"] == 110.0
        assert aaa["deltas"] == {
            "price": 10.0,
            "z": 2.0,
            "safety_margin_pct": 8.0,
            "pot_5y_pct": 4.0,
            "trend_gap_pct": 6.0,
        }
        assert out["tickers"][1]["events"] == []

    def test_first_seen_baseline_without_history_before_since(self):
        from obole.services import changes

        cache.upsert_snapshots(
            [
                _snap("AAA.PA", "2026-01-10", z=-2.5),
                _snap("AAA.PA", "2026-01-12", z=-0.5),
            ]
        )
        entry = changes.changes_since("2026-01-05")["tickers"][0]
        assert entry["baseline"] == "first_seen"
        assert entry["baseline_day"] == "2026-01-10"
        assert entry["latest_day"] == "2026-01-12"
        assert any(event["type"] == "z_label" for event in entry["events"])

    def test_latest_before_since_is_compared_to_itself(self):
        from obole.services import changes

        cache.upsert_snapshots([_snap("AAA.PA", "2026-01-01", z=-2.5)])
        entry = changes.changes_since("2026-01-05")["tickers"][0]
        assert entry["baseline"] == "snapshot"
        assert entry["baseline_day"] == entry["latest_day"]
        assert entry["events"] == []
        assert entry["deltas"]["z"] == 0.0

    def test_no_snapshot_is_an_empty_journal(self):
        from obole.services import changes

        assert changes.changes_since("2026-01-05") == {
            "since": "2026-01-05",
            "count": 0,
            "changed_count": 0,
            "tickers": [],
        }

    def test_missing_values_are_ignored(self):
        from obole.services import changes

        cache.upsert_snapshots(
            [
                _snap(
                    "AAA.PA",
                    "2026-01-01",
                    z=None,
                    safety_margin_pct=None,
                    trend_bullish=None,
                    tier=None,
                ),
                _snap("AAA.PA", "2026-01-10", z=0.2, safety_margin_pct=1.0, tier=2),
            ]
        )
        entry = changes.changes_since("2026-01-05")["tickers"][0]
        assert entry["events"] == []
        assert entry["deltas"]["z"] is None
        assert entry["deltas"]["price"] == 0.0

    @pytest.mark.parametrize(
        "since", ["", None, 42, "2026-1-1", "20260101", "pas-une-date", "2999-01-01"]
    )
    def test_invalid_or_future_date_raises(self, since):
        from obole.services import changes

        with pytest.raises(ValueError, match="début"):
            changes.changes_since(since)


class TestChangesForTicker:
    def test_returns_one_ticker_or_none(self):
        from obole.services import changes

        cache.upsert_snapshots(
            [
                _snap("AAA.PA", "2026-01-01", z=-2.5),
                _snap("AAA.PA", "2026-01-10", z=-0.5),
                _snap("ZZZ.PA", "2026-01-10"),
            ]
        )
        entry = changes.changes_for_ticker("aaa.pa", "2026-01-05")
        assert entry is not None
        assert entry["ticker"] == "AAA.PA"
        assert any(event["type"] == "z_label" for event in entry["events"])
        assert changes.changes_for_ticker("BBB.PA", "2026-01-05") is None

    def test_invalid_ticker_raises(self):
        from obole.services import changes

        with pytest.raises(ValueError, match="Ticker"):
            changes.changes_for_ticker("bad ticker", "2026-01-05")


# --- Enregistrement dans watchlist.run ---------------------------------------


class TestWatchlistRecording:
    def _setup(self, monkeypatch, analyses):
        from tests.test_watchlist import TestRun

        TestRun()._setup(monkeypatch, analyses=analyses)

    def test_two_runs_the_same_day_keep_one_line_per_ticker(self, monkeypatch):
        from obole.services import watchlist as wl

        cache.upsert_watch_item("AAA.PA", 1)
        self._setup(monkeypatch, {"AAA.PA": (100.0, 90.0)})
        wl.run()
        wl.run()
        rows = cache.list_snapshots()
        assert len(rows) == 1
        assert rows[0]["ticker"] == "AAA.PA"
        assert rows[0]["day"] == date.today().isoformat()
        assert rows[0]["z"] is not None
        assert rows[0]["tier"] == 1

    def test_error_rows_are_not_recorded(self, monkeypatch):
        from obole.services import watchlist as wl

        cache.upsert_watch_item("OK.PA", 1)
        cache.upsert_watch_item("BAD.PA", 3)
        self._setup(monkeypatch, {"OK.PA": (100.0, 90.0)})
        run = wl.run()
        assert [r.ticker for r in run.rows] == ["OK.PA", "BAD.PA"]
        assert [row["ticker"] for row in cache.list_snapshots()] == ["OK.PA"]

    def test_write_failure_keeps_the_ranking(self, monkeypatch, caplog):
        from obole.services import watchlist as wl

        def _boom(rows):
            raise sqlite3.OperationalError("database is locked")

        cache.upsert_watch_item("AAA.PA", 1)
        self._setup(monkeypatch, {"AAA.PA": (100.0, 90.0)})
        monkeypatch.setattr(wl.cache, "upsert_snapshots", _boom)
        run = wl.run()
        assert [r.ticker for r in run.rows] == ["AAA.PA"]
        assert any("Photos de watchlist" in record.message for record in caplog.records)
