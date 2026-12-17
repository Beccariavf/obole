"""Persistance, lectures, collecteur ESEF (#50) — tests hors réseau."""

from __future__ import annotations

import io
import sqlite3
import tempfile
import urllib.parse
import zipfile
from pathlib import Path

import pytest

from obole import __main__ as cli
from obole import config
from obole.data import backup, cache, esef
from obole.data.ixbrl import Fact
from obole.services import esef_sync


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")
    yield


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


class TestEsefMigration:
    def test_tables_created_at_current_version(self):
        conn = cache._conn()
        try:
            assert cache._read_user_version(conn) == config.SCHEMA_VERSION == 12
            assert {"esef_filings", "esef_facts"} <= _tables(conn)
            assert _columns(conn, "esef_filings") == {
                "file_id",
                "ticker",
                "isin",
                "lei",
                "company",
                "published_at",
                "title",
                "url",
                "period_end",
                "status",
                "error",
                "fact_count",
                "processed_at",
            }
            assert _columns(conn, "esef_facts") == {
                "file_id",
                "concept",
                "period_start",
                "period_end",
                "value",
                "unit",
                "decimals",
            }
            row = conn.execute(
                "SELECT tbl_name FROM sqlite_master "
                "WHERE type='index' AND name='idx_esef_filings_ticker'"
            ).fetchone()
            assert row == ("esef_filings",)
        finally:
            conn.close()

    def test_v10_db_gains_tables_without_data_loss(self):
        conn = sqlite3.connect(config.CACHE_DB)
        try:
            for version in range(0, 10):
                cache.MIGRATIONS[version](conn)
            conn.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES ('trend_ma_long','150',1.0)"
            )
            cache._write_user_version(conn, 10)
            conn.commit()
            assert "esef_filings" not in _tables(conn)
        finally:
            conn.close()

        conn = cache._conn()
        try:
            assert cache._read_user_version(conn) == config.SCHEMA_VERSION
            assert {"esef_filings", "esef_facts"} <= _tables(conn)
            assert (
                conn.execute("SELECT value FROM settings WHERE key='trend_ma_long'").fetchone()[0]
                == "150"
            )
        finally:
            conn.close()


def _filing(
    file_id: str,
    period_end: str | None = "2025-12-31",
    published_at: str = "2025-03-13T00:00:00+00:00",
    ticker: str = "RNO.PA",
    status: str = "ok",
    error: str | None = None,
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
    }


class TestReadsAndPersistence:
    def _seed_two_reports(self):
        assert (
            esef.save_filing(
                _filing("A_2025.zip", "2024-12-31", "2025-03-01T00:00:00+00:00"),
                [
                    Fact("ifrs-full:Revenue", "2024-01-01", "2024-12-31", "iso4217:EUR", 100.0, -3),
                    Fact("ifrs-full:Revenue", "2023-01-01", "2023-12-31", "iso4217:EUR", 90.0, -3),
                    Fact("ifrs-full:Assets", None, "2024-12-31", "iso4217:EUR", 500.0, -3),
                ],
            )
            == 3
        )
        esef.save_filing(
            _filing("B_2024.zip", "2023-12-31", "2024-03-01T00:00:00+00:00"),
            [
                Fact("ifrs-full:Revenue", "2023-01-01", "2023-12-31", "iso4217:EUR", 95.0, -3),
            ],
        )
        # Dépôt non `ok` publié plus tard : ignoré par les deux lectures.
        esef.save_filing(
            _filing("C_2026.zip", "2024-12-31", "2026-01-01T00:00:00+00:00", status="not_annual"),
            [
                Fact("ifrs-full:Revenue", "2023-01-01", "2023-12-31", "iso4217:EUR", 999.0, -3),
            ],
        )

    def test_latest_vs_as_reported(self):
        self._seed_two_reports()
        latest = esef.facts_latest("rno.pa")
        as_reported = esef.facts_as_reported("RNO.PA")
        key_2023 = ("ifrs-full:Revenue", "2023-01-01", "2023-12-31", "iso4217:EUR")
        key_2024 = ("ifrs-full:Revenue", "2024-01-01", "2024-12-31", "iso4217:EUR")
        instant = ("ifrs-full:Assets", None, "2024-12-31", "iso4217:EUR")
        # `latest` : 2023 vient du comparatif du dépôt A publié en 2025.
        assert latest[key_2023] == 90.0
        # `as_reported` : 2023 vient du dépôt B dont l'exercice est 2023.
        assert as_reported[key_2023] == 95.0
        assert latest[key_2024] == as_reported[key_2024] == 100.0
        assert latest[instant] == 500.0
        assert as_reported[instant] == 500.0

    def test_list_filings_known_tickers_and_replacement(self):
        self._seed_two_reports()
        assert len(esef.list_filings("RNO.PA")) == 3
        assert esef.list_filings("absent.pa") == []
        assert esef.known_tickers() == ["RNO.PA"]
        # Réécrire un dépôt remplace intégralement ses faits.
        esef.save_filing(
            _filing("B_2024.zip", "2023-12-31", "2024-03-01T00:00:00+00:00"),
            [
                Fact("ifrs-full:Revenue", "2023-01-01", "2023-12-31", "iso4217:EUR", 96.0, 0),
            ],
        )
        assert (
            esef.facts_as_reported("RNO.PA")[
                ("ifrs-full:Revenue", "2023-01-01", "2023-12-31", "iso4217:EUR")
            ]
            == 96.0
        )

    def test_save_is_atomic_on_fact_constraint_error(self):
        esef.save_filing(
            _filing("A.zip", "2024-12-31", "2025-03-01T00:00:00+00:00"),
            [Fact("ifrs-full:Revenue", "2024-01-01", "2024-12-31", "iso4217:EUR", 100.0, -3)],
        )
        duplicate = [
            Fact("ifrs-full:Revenue", "2024-01-01", "2024-12-31", "iso4217:EUR", 100.0, -3),
            Fact("ifrs-full:Revenue", "2024-01-01", "2024-12-31", "iso4217:EUR", 200.0, -3),
        ]
        with pytest.raises(sqlite3.IntegrityError):
            esef.save_filing(
                _filing("A.zip", "2024-12-31", "2026-01-01T00:00:00+00:00"),
                duplicate,
            )
        rows = esef.list_filings("RNO.PA")
        assert rows[0]["published_at"] == "2025-03-01T00:00:00+00:00"
        assert rows[0]["fact_count"] == 1
        assert (
            esef.facts_latest("RNO.PA")[
                ("ifrs-full:Revenue", "2024-01-01", "2024-12-31", "iso4217:EUR")
            ]
            == 100.0
        )

    def test_invalid_status_rejected(self):
        with pytest.raises(ValueError, match="Statut ESEF invalide"):
            esef.save_filing(_filing("X.zip", status="bizarre"), [])

    def test_duplicate_instant_facts_rejected_atomically(self):
        instant = Fact("ifrs-full:Assets", None, "2024-12-31", "iso4217:EUR", 500.0, -3)
        esef.save_filing(_filing("A.zip", published_at="2025-03-01T00:00:00+00:00"), [instant])
        duplicate = [
            instant,
            Fact("ifrs-full:Assets", None, "2024-12-31", "iso4217:EUR", 600.0, -3),
        ]
        with pytest.raises(sqlite3.IntegrityError):
            esef.save_filing(_filing("A.zip", published_at="2026-01-01T00:00:00+00:00"), duplicate)
        assert esef.list_filings("RNO.PA")[0]["published_at"] == "2025-03-01T00:00:00+00:00"
        assert (
            esef.facts_latest("RNO.PA")[("ifrs-full:Assets", None, "2024-12-31", "iso4217:EUR")]
            == 500.0
        )


# --- Client HTTP factice ------------------------------------------------------


class FakeClient:
    def __init__(self, records=None, downloads=None, json_errors=None):
        self.records = list(records or [])
        self.downloads = {
            url: list(seq) if isinstance(seq, list) else [seq]
            for url, seq in (downloads or {}).items()
        }
        self.json_errors = list(json_errors or [])
        self.json_calls: list[str] = []
        self.download_calls: list[str] = []

    def get_json(self, url, timeout):
        self.json_calls.append(url)
        if self.json_errors:
            item = self.json_errors.pop(0)
            if isinstance(item, BaseException):
                raise item
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        offset = int(query.get("offset", ["0"])[0])
        limit = int(query.get("limit", ["100"])[0])
        return {
            "total_count": len(self.records),
            "results": self.records[offset : offset + limit],
        }

    def download(self, url, dest, timeout):
        self.download_calls.append(url)
        sequence = self.downloads.get(url)
        if not sequence:
            raise AssertionError(f"téléchargement inattendu : {url}")
        item = sequence.pop(0) if len(sequence) > 1 else sequence[0]
        if isinstance(item, BaseException):
            raise item
        dest.write(item)
        return len(item)


class PerTickerClient(FakeClient):
    def __init__(self, by_mnemonic, downloads=None, json_errors=None):
        super().__init__(records=[], downloads=downloads)
        self.by_mnemonic = by_mnemonic
        self.json_errors_by_mnemonic = json_errors or {}

    def get_json(self, url, timeout):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        where = query.get("where", [""])[0]
        marker = 'tkr_iso_cd_tkr = "'
        mnemonic = where.split(marker, 1)[1].split('"', 1)[0]
        if mnemonic in self.json_errors_by_mnemonic:
            self.json_calls.append(url)
            raise self.json_errors_by_mnemonic[mnemonic]
        self.records = self.by_mnemonic.get(mnemonic, [])
        return super().get_json(url, timeout)


def _api_record(
    file_id: str,
    *,
    isin: str = "FR0000131906",
    url: str | None = None,
    date: str = "2025-03-13T15:49:20+00:00",
    title: str = "DOCUMENT D'ENREGISTREMENT UNIVERSEL",
) -> dict:
    url = url or f"https://example.test/dila/{file_id}"
    return {
        "fichierdecontenu_inf_fic_nom": f"281/8888/01/{file_id}",
        "identificationsociete_iso_cd_isi": isin,
        "identificationsociete_iso_cd_lei": "969500F7JLTX36OUI695",
        "identificationsociete_iso_nom_soc": "RENAULT",
        "informationdeposee_inf_dat_emt": date,
        "informationdeposee_inf_tit_inf": title,
        "url_de_recuperation": url,
        "uin_idt_uin": file_id.rsplit(".", 1)[0],
    }


def _doc_bytes(
    *,
    start: str | None = "2025-01-01",
    end: str = "2025-12-31",
    value: str = "57922",
    concept: str = "ifrs-full:Revenue",
) -> bytes:
    period = (
        f"<xbrli:instant>{end}</xbrli:instant>"
        if start is None
        else f"<xbrli:startDate>{start}</xbrli:startDate><xbrli:endDate>{end}</xbrli:endDate>"
    )
    return f"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"
      xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
      xmlns:xbrli="http://www.xbrl.org/2003/instance"
      xmlns:ixt="http://www.xbrl.org/inlineXBRL/transformation/2020-02-12"
      xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
      xmlns:ifrs-full="http://xbrl.ifrs.org/taxonomy/2023-03-23/ifrs-full">
<head><title>t</title></head><body>
<ix:header><ix:hidden>
<xbrli:context id="c"><xbrli:entity><xbrli:identifier scheme="http://lei">LEI</xbrli:identifier></xbrli:entity>
<xbrli:period>{period}</xbrli:period></xbrli:context>
<xbrli:unit id="u"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>
</ix:hidden></ix:header>
<ix:nonFraction name="{concept}" contextRef="c" unitRef="u" decimals="-3" scale="6"
                format="ixt:num-dot-decimal">{value}</ix:nonFraction>
</body></html>""".encode()


def _zip_bytes(member: str = "pkg/reports/report.xhtml", content: bytes | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, _doc_bytes() if content is None else content)
    return buffer.getvalue()


class TestCollectorSearch:
    def test_pagination_mapping_and_extension_filter(self, monkeypatch):
        monkeypatch.setattr(config, "ESEF_PAGE_SIZE", 2)
        pdf = _api_record("ignore.pdf", url="https://example.test/ignore.pdf")
        records = [
            _api_record("FC1_20250313.zip"),
            _api_record("FC2_20250314.xbri"),
            pdf,
        ]
        client = FakeClient(records=records)
        found = esef.search_filings("RNO.PA", client)
        assert [row["file_id"] for row in found] == ["FC1_20250313.zip", "FC2_20250314.xbri"]
        assert found[0]["ticker"] == "RNO.PA"
        assert found[0]["isin"] == "FR0000131906"
        assert found[0]["lei"] == "969500F7JLTX36OUI695"
        assert found[0]["company"] == "RENAULT"
        assert found[0]["title"].startswith("DOCUMENT")
        assert found[0]["published_at"] == "2025-03-13T15:49:20+00:00"
        assert len(client.json_calls) == 2
        q1 = urllib.parse.parse_qs(urllib.parse.urlsplit(client.json_calls[0]).query)
        q2 = urllib.parse.parse_qs(urllib.parse.urlsplit(client.json_calls[1]).query)
        assert q1["offset"] == ["0"] and q1["limit"] == ["2"]
        assert q2["offset"] == ["2"]
        assert 'identificationsociete_iso_code_tkr_iso_cd_tkr = "RNO"' in q1["where"][0]
        assert ".zip" in q1["where"][0] and ".xbri" in q1["where"][0]

    def test_majority_isin_kept_with_warning(self, monkeypatch):
        warnings: list[tuple] = []
        monkeypatch.setattr(esef.logger, "warning", lambda *a, **k: warnings.append(a))
        records = [
            _api_record("FC1_20250313.zip", isin="FR0000131906"),
            _api_record("FC2_20250314.zip", isin="FR0000131906"),
            _api_record("FC3_20250315.zip", isin="FR9999999999"),
        ]
        found = esef.search_filings("RNO.PA", FakeClient(records=records))
        assert {row["file_id"] for row in found} == {"FC1_20250313.zip", "FC2_20250314.zip"}
        assert all(row["isin"] == "FR0000131906" for row in found)
        assert len(warnings) == 1
        assert "plusieurs ISIN" in warnings[0][0]

    def test_isin_fallback_when_mnemonic_returns_nothing(self):
        class ByField(FakeClient):
            def get_json(self, url, timeout):
                self.json_calls.append(url)
                where = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["where"][0]
                rows = self.records if "iso_cd_isi" in where else []
                return {"total_count": len(rows), "results": rows}

        client = ByField(records=[_api_record("FC9_20250410.zip", isin="FR0004125920")])
        found = esef.search_filings("AMUN.PA", client, isin="fr0004125920")
        assert [row["file_id"] for row in found] == ["FC9_20250410.zip"]
        assert found[0]["ticker"] == "AMUN.PA"
        assert len(client.json_calls) == 2
        q2 = urllib.parse.parse_qs(urllib.parse.urlsplit(client.json_calls[1]).query)
        assert 'identificationsociete_iso_cd_isi = "FR0004125920"' in q2["where"][0]

    def test_isin_not_queried_when_mnemonic_finds_filings(self):
        client = FakeClient(records=[_api_record("FC1_20250313.zip")])
        found = esef.search_filings("RNO.PA", client, isin="FR0000131906")
        assert len(found) == 1
        assert len(client.json_calls) == 1

    def test_invalid_isin_is_ignored_and_bad_mnemonic_still_raises(self):
        client = FakeClient(records=[])
        assert esef.search_filings("RNO.PA", client, isin="pas-un-isin") == []
        assert len(client.json_calls) == 1
        with pytest.raises(ValueError):
            esef.search_filings("BTC EUR", FakeClient(), isin=None)

    def test_known_isin_prefers_company_sources_then_overrides(self, monkeypatch):
        monkeypatch.setattr(config, "ESEF_ISIN_OVERRIDES", {"AMUN.PA": "FR0004125920"})
        monkeypatch.setattr(esef.cache, "get_company_sources", lambda t: None)
        assert esef.known_isin("amun.pa") == "FR0004125920"
        assert esef.known_isin("RNO.PA") is None
        monkeypatch.setattr(esef.cache, "get_company_sources", lambda t: {"isin": " fr0000131906 "})
        assert esef.known_isin("AMUN.PA") == "FR0000131906"
        monkeypatch.setattr(esef.cache, "get_company_sources", lambda t: {"isin": "faux"})
        assert esef.known_isin("AMUN.PA") == "FR0004125920"

    def test_search_retries_5xx_but_not_404(self, monkeypatch):
        sleeps: list[float] = []
        monkeypatch.setattr(esef.time, "sleep", sleeps.append)
        monkeypatch.setattr(config, "ESEF_HTTP_RETRIES", 3)
        monkeypatch.setattr(config, "ESEF_RETRY_BACKOFF_S", 0.5)
        transient = esef.EsefHttpError("HTTP 503 Service Unavailable", status=503, retryable=True)
        client = FakeClient(records=[], json_errors=[transient, transient])
        assert esef.search_filings("RNO.PA", client) == []
        assert len(client.json_calls) == 3
        assert sleeps == [0.5, 1.0]

        permanent = esef.EsefHttpError("HTTP 404 Not Found", status=404, retryable=False)
        client404 = FakeClient(records=[], json_errors=[permanent])
        with pytest.raises(esef.EsefHttpError, match="404"):
            esef.search_filings("RNO.PA", client404)
        assert len(client404.json_calls) == 1

    def test_download_retries_transient_and_never_403(self, monkeypatch, tmp_path):
        sleeps: list[float] = []
        monkeypatch.setattr(esef.time, "sleep", sleeps.append)
        monkeypatch.setattr(config, "ESEF_HTTP_RETRIES", 3)
        monkeypatch.setattr(config, "ESEF_RETRY_BACKOFF_S", 0.5)
        data = b"contenu"
        error = esef.EsefHttpError("HTTP 502 Bad Gateway", status=502, retryable=True)
        client = FakeClient(downloads={"https://x/a.zip": [error, error, data]})
        dest = tmp_path / "a.zip"
        assert esef.download_filing("https://x/a.zip", dest, client) == len(data)
        assert dest.read_bytes() == data
        assert len(client.download_calls) == 3
        assert sleeps == [0.5, 1.0]

        refused = esef.EsefHttpError("HTTP 403 Forbidden", status=403, retryable=False)
        client403 = FakeClient(downloads={"https://x/b.zip": [refused]})
        with pytest.raises(esef.EsefHttpError, match="403"):
            esef.download_filing("https://x/b.zip", tmp_path / "b.zip", client403)
        assert len(client403.download_calls) == 1


class TestSyncOrchestration:
    def test_sync_collects_writes_and_is_idempotent(self, monkeypatch):
        monkeypatch.setattr(config, "ESEF_REQUEST_PAUSE_S", 0.25)
        sleeps: list[float] = []
        monkeypatch.setattr(esef_sync.time, "sleep", sleeps.append)
        created: list[str] = []
        real_mkstemp = tempfile.mkstemp

        def recording_mkstemp(*args, **kwargs):
            fd, path = real_mkstemp(*args, **kwargs)
            created.append(path)
            return fd, path

        monkeypatch.setattr(esef_sync.tempfile, "mkstemp", recording_mkstemp)

        ok_url = "https://example.test/FC1_20250313.zip"
        sem_url = "https://example.test/FC2_20250901.zip"
        empty_url = "https://example.test/FC3_20251001.zip"
        records = [
            _api_record("FC1_20250313.zip", url=ok_url, date="2025-03-13T00:00:00+00:00"),
            _api_record("FC2_20250901.zip", url=sem_url, date="2025-09-01T00:00:00+00:00"),
            _api_record("FC3_20251001.zip", url=empty_url, date="2025-10-01T00:00:00+00:00"),
        ]
        half_doc = _doc_bytes(start="2025-01-01", end="2025-06-30")
        empty_zip = io.BytesIO()
        with zipfile.ZipFile(empty_zip, "w") as archive:
            archive.writestr("pkg/reports/readme.txt", "aucun rapport")
        downloads = {
            ok_url: _zip_bytes(),
            sem_url: _zip_bytes(content=half_doc),
            empty_url: empty_zip.getvalue(),
        }
        client = FakeClient(records=records, downloads=downloads)
        summary = esef_sync.run_sync(["RNO.PA"], client=client)
        assert (summary.found, summary.processed, summary.skipped, summary.errors) == (3, 3, 0, 0)
        assert summary.facts_written == 1
        assert summary.bytes_downloaded == sum(len(v) for v in downloads.values())
        assert sleeps == [0.25, 0.25]
        assert created and all(not Path(path).exists() for path in created)

        rows = {row["file_id"]: row for row in esef.list_filings("RNO.PA")}
        assert rows["FC1_20250313.zip"]["status"] == "ok"
        assert rows["FC1_20250313.zip"]["period_end"] == "2025-12-31"
        assert rows["FC1_20250313.zip"]["fact_count"] == 1
        assert rows["FC2_20250901.zip"]["status"] == "not_annual"
        assert rows["FC2_20250901.zip"]["fact_count"] == 0
        assert rows["FC3_20251001.zip"]["status"] == "not_esef"
        assert (
            esef.facts_latest("RNO.PA")[
                ("ifrs-full:Revenue", "2025-01-01", "2025-12-31", "iso4217:EUR")
            ]
            == 57_922_000_000.0
        )

        second = FakeClient(records=records, downloads={})
        summary2 = esef_sync.run_sync(["RNO.PA"], client=second)
        assert (summary2.found, summary2.processed, summary2.skipped, summary2.errors) == (
            3,
            0,
            3,
            0,
        )
        assert summary2.facts_written == 0 and summary2.bytes_downloaded == 0
        assert second.download_calls == []
        assert sleeps == [0.25, 0.25]

    def test_isolated_errors_and_temp_cleanup(self, monkeypatch):
        sleeps: list[float] = []
        monkeypatch.setattr(esef_sync.time, "sleep", sleeps.append)
        created: list[str] = []
        real_mkstemp = tempfile.mkstemp

        def recording_mkstemp(*args, **kwargs):
            fd, path = real_mkstemp(*args, **kwargs)
            created.append(path)
            return fd, path

        monkeypatch.setattr(esef_sync.tempfile, "mkstemp", recording_mkstemp)
        ok_url = "https://example.test/ok.zip"
        not_found_url = "https://example.test/missing.zip"
        bad_url = "https://example.test/bad.zip"
        records = [
            _api_record("ok.zip", url=ok_url),
            _api_record("missing.zip", url=not_found_url),
            _api_record("bad.zip", url=bad_url),
        ]
        downloads = {
            ok_url: _zip_bytes(),
            not_found_url: esef.EsefHttpError("HTTP 404 Not Found", status=404, retryable=False),
            bad_url: b"<html><body><p>pas ferm\xc3\xa9</body></html>",
        }
        summary = esef_sync.run_sync(["RNO.PA"], client=FakeClient(records, downloads))
        assert (summary.found, summary.processed, summary.errors) == (3, 1, 2)
        assert summary.facts_written == 1
        assert created and all(not Path(path).exists() for path in created)
        rows = {row["file_id"]: row for row in esef.list_filings("RNO.PA")}
        assert rows["ok.zip"]["status"] == "ok"
        assert rows["missing.zip"]["status"] == "error"
        assert "404" in rows["missing.zip"]["error"]
        assert rows["bad.zip"]["status"] == "error"
        assert "mal formé" in rows["bad.zip"]["error"]
        assert rows["missing.zip"]["fact_count"] == 0

    def test_error_is_retried_while_other_statuses_skipped(self, monkeypatch):
        monkeypatch.setattr(config, "ESEF_REQUEST_PAUSE_S", 0.0)
        monkeypatch.setattr(esef_sync.time, "sleep", lambda _: None)
        ok_url = "https://example.test/ok.zip"
        flaky_url = "https://example.test/flaky.zip"
        records = [_api_record("ok.zip", url=ok_url), _api_record("flaky.zip", url=flaky_url)]
        refus = esef.EsefHttpError("HTTP 403 Forbidden", status=403, retryable=False)
        first = esef_sync.run_sync(
            ["RNO.PA"],
            client=FakeClient(records, {ok_url: _zip_bytes(), flaky_url: refus}),
        )
        assert (first.processed, first.errors) == (1, 1)
        assert esef.list_filings("RNO.PA")[0]["status"] == "error" or any(
            row["status"] == "error" for row in esef.list_filings("RNO.PA")
        )

        second_client = FakeClient(records, {flaky_url: _zip_bytes()})
        second = esef_sync.run_sync(["RNO.PA"], client=second_client)
        assert (second.found, second.processed, second.skipped, second.errors) == (2, 1, 1, 0)
        assert second_client.download_calls == [flaky_url]
        rows = {row["file_id"]: row for row in esef.list_filings("RNO.PA")}
        assert rows["flaky.zip"]["status"] == "ok"
        assert rows["flaky.zip"]["error"] is None

    def test_transient_download_error_retried_then_success(self, monkeypatch):
        sleeps: list[float] = []
        monkeypatch.setattr(esef.time, "sleep", sleeps.append)
        monkeypatch.setattr(config, "ESEF_HTTP_RETRIES", 3)
        monkeypatch.setattr(config, "ESEF_RETRY_BACKOFF_S", 0.5)
        url = "https://example.test/retry.zip"
        error = esef.EsefHttpError("HTTP 503 Service Unavailable", status=503, retryable=True)
        client = FakeClient(
            [_api_record("retry.zip", url=url)],
            {url: [error, error, _zip_bytes()]},
        )
        summary = esef_sync.run_sync(["RNO.PA"], client=client)
        assert (summary.processed, summary.errors) == (1, 0)
        assert len(client.download_calls) == 3
        assert sleeps == [0.5, 1.0]

    def test_pause_between_downloads_across_tickers(self, monkeypatch):
        monkeypatch.setattr(config, "ESEF_REQUEST_PAUSE_S", 0.25)
        sleeps: list[float] = []
        monkeypatch.setattr(esef_sync.time, "sleep", sleeps.append)
        rno_url = "https://example.test/rno.zip"
        aca_url = "https://example.test/aca.zip"
        by_ticker = {
            "RNO": [_api_record("rno.zip", url=rno_url, isin="FR0000131906")],
            "ACA": [_api_record("aca.zip", url=aca_url, isin="FR0000045072")],
        }
        client = PerTickerClient(by_ticker, {rno_url: _zip_bytes(), aca_url: _zip_bytes()})
        summary = esef_sync.run_sync(["RNO.PA", "ACA.PA"], client=client)
        assert summary.processed == 2
        assert sleeps == [0.25]

    def test_search_error_isolated_per_ticker(self, monkeypatch):
        monkeypatch.setattr(esef_sync.time, "sleep", lambda _: None)
        aca_url = "https://example.test/aca.zip"
        by_ticker = {
            "RNO": [],
            "ACA": [_api_record("aca.zip", url=aca_url, isin="FR0000045072")],
        }
        client = PerTickerClient(
            by_ticker,
            {aca_url: _zip_bytes()},
            {"RNO": esef.EsefHttpError("HTTP 404 Not Found", status=404, retryable=False)},
        )
        summary = esef_sync.run_sync(["RNO.PA", "ACA.PA"], client=client)
        assert (summary.found, summary.processed, summary.skipped, summary.errors) == (
            1,
            1,
            0,
            1,
        )

    def test_resolve_tickers_and_all_known(self):
        esef.save_filing(_filing("A.zip"), [])
        esef.save_filing(_filing("B.zip", ticker="ACA.PA"), [])
        assert esef_sync.resolve_tickers(["RNO.PA", "rno.pa"], all_known=True) == [
            "RNO.PA",
            "ACA.PA",
        ]
        with pytest.raises(ValueError, match="au moins"):
            esef_sync.resolve_tickers([], all_known=False)


class TestDerivedExclusions:
    def test_backup_excludes_esef_and_restore_preserves_them(self):
        esef.save_filing(
            _filing("A.zip"),
            [Fact("ifrs-full:Revenue", "2025-01-01", "2025-12-31", "iso4217:EUR", 1.0, -3)],
        )
        archive = backup.build_archive()
        assert "esef_filings" not in archive["tables"]
        assert "esef_facts" not in archive["tables"]
        backup.restore_archive(archive["tables"])
        assert len(esef.list_filings("RNO.PA")) == 1
        assert esef.facts_latest("RNO.PA")

    def test_snapshot_before_write_excludes_derived_tables(self):
        cache.set_settings({"trend_ma_short": 20})
        cache.put("RNO.PA", "prices", {"x": 1})
        esef.save_filing(
            _filing("A.zip"),
            [Fact("ifrs-full:Revenue", "2025-01-01", "2025-12-31", "iso4217:EUR", 1.0, -3)],
        )
        assert backup.snapshot_before_write() is True
        with sqlite3.connect(backup.snapshot_path()) as conn:
            assert conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] > 0
            assert conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM esef_filings").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM esef_facts").fetchone()[0] == 0


class TestCli:
    def test_parser_accepts_esef_sync_options(self):
        args = cli._parser().parse_args(
            ["esef-sync", "--ticker", "RNO.PA", "--ticker", "ACA.PA", "--all-known"]
        )
        assert args.command == "esef-sync"
        assert args.ticker == ["RNO.PA", "ACA.PA"]
        assert args.all_known is True

    def test_main_prints_summary(self, monkeypatch, capsys):
        captured = {}

        def fake_run_sync(tickers=None, all_known=False, client=None):
            captured["tickers"] = tickers
            captured["all_known"] = all_known
            return esef_sync.SyncSummary(
                found=3,
                processed=2,
                skipped=1,
                errors=0,
                facts_written=5,
                bytes_downloaded=42,
            )

        monkeypatch.setattr("obole.observability.configure_logging", lambda: None)
        monkeypatch.setattr("obole.services.esef_sync.run_sync", fake_run_sync)
        cli.main(["esef-sync", "--ticker", "RNO.PA"])
        out = capsys.readouterr().out
        assert captured == {"tickers": ["RNO.PA"], "all_known": False}
        assert "3 dépôt(s) trouvé(s)" in out
        assert "2 traité(s)" in out
        assert "1 ignoré(s)" in out
        assert "0 en erreur" in out
        assert "5 fait(s) écrit(s)" in out

    def test_main_requires_ticker_or_all_known(self, monkeypatch, capsys):
        monkeypatch.setattr("obole.observability.configure_logging", lambda: None)
        with pytest.raises(SystemExit) as excinfo:
            cli.main(["esef-sync"])
        assert excinfo.value.code == 2
        assert "au moins un --ticker ou --all-known" in capsys.readouterr().err
