"""J2 ESEF (#50) : statut, lecture API/MCP, univers, purge du cache — hors réseau."""

from __future__ import annotations

import json
import logging

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from tests.test_esef import FakeClient, _api_record, _zip_bytes

from obole import __main__ as cli
from obole import config
from obole.api.app import app
from obole.data import cache, esef
from obole.data.ixbrl import Fact
from obole.mcp import server as mcp_server
from obole.mcp.tools import WRITE_TOOLS
from obole.mcp.tools import official_accounts as official_tools
from obole.models import CompanyKind, Identity
from obole.services import esef as esef_service
from obole.services import esef_sync


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")
    yield


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _filing(
    file_id: str,
    *,
    ticker: str = "RNO.PA",
    period_end: str | None = "2025-12-31",
    published_at: str = "2026-03-18T00:00:00+00:00",
    status: str = "ok",
    error: str | None = None,
    processed_at: str | None = None,
) -> dict:
    return {
        "file_id": file_id,
        "ticker": ticker,
        "isin": "FR0000131906",
        "lei": "969500F7JLTX36OUI695",
        "company": "RENAULT",
        "published_at": published_at,
        "title": f"Titre {file_id}",
        "url": f"https://example.test/{file_id}",
        "period_end": period_end,
        "status": status,
        "error": error,
        **({"processed_at": processed_at} if processed_at else {}),
    }


class TestStatus:
    def test_statut_couverture_statuts_derniere_execution_et_20_erreurs(self):
        esef.save_filing(_filing("A.zip", ticker="RNO.PA"), [])
        esef.save_filing(_filing("B.zip", ticker="ACA.PA"), [])
        esef.save_filing(_filing("C.zip", ticker="RNO.PA", status="not_annual"), [])
        for i in range(22):
            esef.save_filing(
                _filing(
                    f"ERR{i:02d}.zip",
                    ticker="RI.PA",
                    status="error",
                    error=f"boom {i}",
                    processed_at=f"2025-01-{i + 1:02d}T00:00:00+00:00",
                ),
                [],
            )
        esef.record_sync_run(
            {
                "found": 25,
                "processed": 3,
                "skipped": 0,
                "errors": 22,
                "facts_written": 0,
                "bytes_downloaded": 10,
            }
        )

        payload = esef_service.status()
        assert payload["covered_tickers"] == 2
        assert payload["filings_by_status"] == {
            "ok": 2,
            "not_esef": 0,
            "not_annual": 1,
            "error": 22,
        }
        assert payload["last_run"] is not None
        assert payload["last_summary"]["found"] == 25
        assert len(payload["recent_errors"]) == 20
        # Les plus récentes d'abord ; ticker + message présents.
        assert payload["recent_errors"][0]["message"] == "boom 21"
        assert payload["recent_errors"][0]["ticker"] == "RI.PA"

        client = TestClient(app)
        resp = client.get("/api/esef/status")
        assert resp.status_code == 200
        assert resp.json() == json.loads(json.dumps(payload))


class TestAccountsApiEtMcp:
    def _seed(self):
        # Dépôt 2024 (exercice 2024) et dépôt 2025 avec comparatif 2024 retraité
        # : `latest` lit le comparatif, `reported` lit la valeur publiée en 2024.
        esef.save_filing(
            _filing(
                "RNO_2024.zip",
                period_end="2024-12-31",
                published_at="2025-03-13T00:00:00+00:00",
            ),
            [
                Fact("ifrs-full:Revenue", "2024-01-01", "2024-12-31", "iso4217:EUR", 90.0, -3),
            ],
        )
        esef.save_filing(
            _filing(
                "RNO_2025.zip",
                period_end="2025-12-31",
                published_at="2026-03-18T00:00:00+00:00",
            ),
            [
                Fact("ifrs-full:Revenue", "2025-01-01", "2025-12-31", "iso4217:EUR", 100.0, -3),
                Fact("ifrs-full:Revenue", "2024-01-01", "2024-12-31", "iso4217:EUR", 95.0, -3),
            ],
        )

    def test_route_latest_reported_et_erreur_version(self, monkeypatch):
        self._seed()
        monkeypatch.setattr(
            "obole.services.esef.yahoo.fetch_identity_cached",
            lambda ticker: Identity(
                ticker=ticker.upper(),
                currency="EUR",
                kind=CompanyKind.INDUSTRIAL,
                model_version=1,
            ),
        )
        client = TestClient(app)
        latest = client.get("/api/esef/RNO.PA").json()
        assert latest["version"] == "latest"
        assert latest["years"] == [2025, 2024]
        assert latest["metrics_by_year"]["2025"]["Chiffre d'affaires"] == 100.0
        assert latest["metrics_by_year"]["2024"]["Chiffre d'affaires"] == 95.0
        assert len(latest["filings"]) == 2

        reported = client.get("/api/esef/RNO.PA?version=reported").json()
        assert reported["version"] == "reported"
        assert reported["metrics_by_year"]["2024"]["Chiffre d'affaires"] == 90.0

        bad = client.get("/api/esef/RNO.PA?version=bogus")
        assert bad.status_code == 422
        invalid_ticker = client.get("/api/esef/%20?version=latest")
        assert invalid_ticker.status_code == 422
        weird_ticker = client.get("/api/esef/!!!?version=latest")
        assert weird_ticker.status_code == 422

    def test_ticker_sans_depot_renvoie_vide_sans_erreur(self, monkeypatch):
        monkeypatch.setattr(
            "obole.services.esef.yahoo.fetch_identity_cached",
            lambda ticker: Identity(ticker=ticker.upper(), kind=CompanyKind.INDUSTRIAL),
        )
        resp = TestClient(app).get("/api/esef/ALNTG.PA")
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["years"] == []
        assert payload["metrics_by_year"] == {}
        assert payload["filings"] == []

    @pytest.mark.anyio
    async def test_outil_mcp_parite_et_lecture_seule(self, monkeypatch):
        self._seed()
        monkeypatch.setattr(
            "obole.services.esef.yahoo.fetch_identity_cached",
            lambda ticker: Identity(
                ticker=ticker.upper(),
                currency="EUR",
                kind=CompanyKind.INDUSTRIAL,
                model_version=1,
            ),
        )
        api_payload = TestClient(app).get("/api/esef/RNO.PA").json()
        async with Client(mcp_server.mcp) as client:
            result = await client.call_tool("get_official_accounts", {"ticker": "RNO.PA"})
        assert result.is_error is False
        payload = (
            result.structured_content
            if result.structured_content is not None
            else json.loads(result.content[0].text)
        )
        assert payload == api_payload
        assert "get_official_accounts" not in WRITE_TOOLS
        doc = official_tools.get_official_accounts.__doc__ or ""
        for term in ("latest", "reported", "DILA", "AMF", "CET1", "Solvabilité II", "EBITDA"):
            assert term in doc

    @pytest.mark.anyio
    async def test_outil_mcp_version_invalide(self):
        async with Client(mcp_server.mcp) as client:
            result = await client.call_tool(
                "get_official_accounts", {"ticker": "RNO.PA", "version": "bogus"}
            )
        assert result.is_error is True
        assert "Version ESEF invalide" in result.content[0].text

    @pytest.mark.anyio
    async def test_outil_mcp_ticker_invalide(self):
        async with Client(mcp_server.mcp) as client:
            result = await client.call_tool("get_official_accounts", {"ticker": "pas un ticker"})
        assert result.is_error is True
        assert "Ticker invalide" in result.content[0].text


class TestUnivers:
    def test_univers_union_dedoublonnee_et_seuil(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(
            esef_sync.screener_data,
            "fetch_universe",
            lambda **kwargs: seen.update(kwargs)
            or {"tickers": ["RNO.PA", "ACA.PA"], "source": "yahoo"},
        )
        cache.upsert_watch_item("ACA.PA", 1)
        monkeypatch.setattr(
            "obole.services.portfolio.positions",
            lambda: [{"ticker": "TTE.PA"}, {"ticker": "RI.PA"}],
        )
        assert esef_sync.universe_tickers() == ["RNO.PA", "ACA.PA", "RI.PA", "TTE.PA"]
        assert seen["min_market_cap"] == config.ESEF_UNIVERSE_MIN_CAP == 500_000_000

    def test_univers_fallback_yahoo_journalise(self, monkeypatch, caplog):
        monkeypatch.setattr(
            esef_sync.screener_data,
            "fetch_universe",
            lambda **kwargs: {"tickers": list(config.UNIVERSE_FR), "source": "fallback"},
        )
        cache.upsert_watch_item("ZZZ.PA", 1)
        monkeypatch.setattr(
            "obole.services.portfolio.positions",
            lambda: [{"ticker": "YYY.PA"}],
        )
        with caplog.at_level(logging.WARNING):
            tickers = esef_sync.universe_tickers()
        assert tickers[: len(config.UNIVERSE_FR)] == list(config.UNIVERSE_FR)
        assert set(tickers[-2:]) == {"YYY.PA", "ZZZ.PA"}
        assert len(tickers) == len(set(tickers))
        assert any("repli" in record.message.lower() for record in caplog.records)

    def test_resolve_et_cli_universe(self, monkeypatch, capsys):
        monkeypatch.setattr(esef_sync, "universe_tickers", lambda: ["RNO.PA", "ACA.PA"])
        assert esef_sync.resolve_tickers([], all_known=False, universe=True) == [
            "RNO.PA",
            "ACA.PA",
        ]
        args = cli._parser().parse_args(["esef-sync", "--universe"])
        assert args.universe is True
        captured = {}

        def fake_run_sync(tickers=None, all_known=False, client=None, universe=False):
            captured.update(tickers=tickers, all_known=all_known, universe=universe)
            return esef_sync.SyncSummary(found=1, processed=0, skipped=0, errors=0)

        monkeypatch.setattr("obole.observability.configure_logging", lambda: None)
        monkeypatch.setattr("obole.services.esef_sync.run_sync", fake_run_sync)
        cli.main(["esef-sync", "--universe"])
        assert captured["universe"] is True
        assert "1 dépôt(s) trouvé(s)" in capsys.readouterr().out


class TestSyncPurgeEtSansDepot:
    def test_sync_purge_cache_fundamentals_et_enregistre_derniere_execution(self, monkeypatch):
        monkeypatch.setattr(config, "ESEF_REQUEST_PAUSE_S", 0.0)
        cache.put("RNO.PA", "fundamentals", {"stale": True})
        cache.put("RNO.PA", "fundamentals_missing", True)
        url = "https://example.test/rno.zip"
        records = [_api_record("rno.zip", url=url)]
        summary = esef_sync.run_sync(["RNO.PA"], client=FakeClient(records, {url: _zip_bytes()}))
        assert summary.facts_written == 1
        assert cache.get("RNO.PA", "fundamentals", config.TTL_FUNDAMENTALS) is None
        assert cache.get("RNO.PA", "fundamentals_missing", config.TTL_MISSING_FUNDAMENTALS) is None
        state = esef.last_sync_run()
        assert state is not None
        assert state["facts_written"] == 1
        assert state["finished_at"]

    def test_sync_sans_depot_nest_pas_une_erreur(self, monkeypatch):
        monkeypatch.setattr(config, "ESEF_REQUEST_PAUSE_S", 0.0)
        summary = esef_sync.run_sync(["ALNTG.PA"], client=FakeClient(records=[]))
        assert (summary.found, summary.processed, summary.errors) == (0, 0, 0)
        assert summary.facts_written == 0

    def test_sync_ignore_un_ticker_sans_mnemonique_et_continue(self, monkeypatch):
        # La watchlist accepte ^FCHI ; il n'a pas de mnémonique Euronext et ne
        # doit pas interrompre le lot ni empêcher l'enregistrement final.
        monkeypatch.setattr(config, "ESEF_REQUEST_PAUSE_S", 0.0)
        summary = esef_sync.run_sync(["^FCHI", "RNO.PA"], client=FakeClient(records=[]))
        assert (summary.found, summary.processed, summary.errors) == (0, 0, 0)
        assert summary.facts_written == 0
        assert esef.last_sync_run() is not None
