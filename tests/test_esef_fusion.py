"""Fusion yfinance → ESEF → manuel dans les comptes (#50) — hors réseau."""

from __future__ import annotations

import logging

import pandas as pd
import pytest

from obole import config
from obole.data import esef, manual, yahoo
from obole.data import fundamentals as fundamentals_data
from obole.models import CompanyKind, Identity


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")
    yield


def _df(rows: dict, year: int = 2025) -> pd.DataFrame:
    col = pd.Timestamp(f"{year}-12-31")
    return pd.DataFrame({col: [rows[k] for k in rows]}, index=list(rows.keys()))


class _FakeTicker:
    """Ticker yfinance minimal (aucun réseau) pour `fetch_fundamentals`."""

    def __init__(self, fin, bs, cf):
        self.financials = fin
        self.balance_sheet = bs
        self.cashflow = cf
        self.dividends = pd.Series(dtype=float)
        self.revenue_estimate = None
        self.earnings_estimate = None


def _patch_sources(
    monkeypatch,
    *,
    currency: str = "EUR",
    financial_currency: str | None = None,
    facts_currency: str = "EUR",
):
    fin = _df(
        {
            "Total Revenue": 100.0,
            "Operating Income": 5.0,
            "Net Income": 10.0,
            "Diluted EPS": 1.0,
        }
    )
    bs = _df(
        {
            "Stockholders Equity": 50.0,
            "Total Assets": 200.0,
            "Ordinary Shares Number": 100.0,
            "Cash And Cash Equivalents": 20.0,
            "Total Debt": 30.0,
        }
    )
    cf = _df(
        {
            "Operating Cash Flow": 15.0,
            "Free Cash Flow": 5.0,
            "Capital Expenditure": -10.0,
        }
    )
    monkeypatch.setattr(yahoo.yf, "Ticker", lambda ticker: _FakeTicker(fin, bs, cf))
    monkeypatch.setattr(
        yahoo,
        "fetch_identity_cached",
        lambda ticker: Identity(
            ticker=ticker.upper(),
            name="Fake SA",
            currency=currency,
            kind=CompanyKind.INDUSTRIAL,
            model_version=yahoo.MODEL_VERSION,
        ),
    )
    esef_facts = {
        ("ifrs-full:Revenue", "2025-01-01", "2025-12-31", "iso4217:EUR"): 120.0,
        (
            "ifrs-full:ProfitLossAttributableToOwnersOfParent",
            "2025-01-01",
            "2025-12-31",
            "iso4217:EUR",
        ): 12.0,
        ("ifrs-full:Revenue", "2020-01-01", "2020-12-31", "iso4217:EUR"): 80.0,
        (
            "ifrs-full:ProfitLossAttributableToOwnersOfParent",
            "2020-01-01",
            "2020-12-31",
            "iso4217:EUR",
        ): 8.0,
        ("ifrs-full:EquityAttributableToOwnersOfParent", None, "2020-12-31", "iso4217:EUR"): 50.0,
    }
    monkeypatch.setattr(esef, "facts_latest", lambda ticker: esef_facts)


class TestMergeSources:
    def test_priorite_esef_puis_manuel_et_recalcul_des_derives(self):
        fin = _df({"Total Revenue": 100.0, "Net Income": 10.0})
        bs = _df({"Stockholders Equity": 50.0})
        table = fundamentals_data.build_table(fin, bs, pd.DataFrame(), CompanyKind.INDUSTRIAL)
        assert table.at["Marge nette", 2025] == pytest.approx(10.0)

        merged, enriched = fundamentals_data.merge_sources(
            table,
            [
                ("manual", {2025: {"Chiffre d'affaires": 130.0, "Bénéfice net": 13.0}}),
                (
                    "esef",
                    {
                        2025: {"Chiffre d'affaires": 120.0},
                        2020: {"Chiffre d'affaires": 80.0, "Bénéfice net": 8.0},
                    },
                ),
            ],
            CompanyKind.INDUSTRIAL,
        )
        # ESEF > manuel > yfinance ; le manuel comble ce que l'ESEF ne porte pas.
        assert merged.at["Chiffre d'affaires", 2025] == 120.0
        assert merged.at["Bénéfice net", 2025] == 13.0
        assert merged.at["Chiffre d'affaires", 2020] == 80.0
        assert list(merged.columns) == [2025, 2020]
        # Dérivé recalculé une fois sur les valeurs finales (13 / 120).
        assert merged.at["Marge nette", 2025] == pytest.approx(13 / 120 * 100)
        assert merged.at["Marge nette", 2020] == pytest.approx(10.0)
        assert "Marge nette" in enriched

    def test_sans_couche_table_inchangee(self):
        fin = _df({"Total Revenue": 100.0})
        table = fundamentals_data.build_table(
            fin, pd.DataFrame(), pd.DataFrame(), CompanyKind.INDUSTRIAL
        )
        merged, enriched = fundamentals_data.merge_sources(
            table, [("esef", {}), ("manual", {})], CompanyKind.INDUSTRIAL
        )
        assert merged is table
        assert enriched == set()


class TestFetchFundamentalsFusion:
    def test_fetch_fundamentals_applique_esef_et_manuel(self, monkeypatch):
        _patch_sources(monkeypatch)
        manual.upsert_manual(
            "RNO.PA",
            [
                {"year": 2025, "metric": "Chiffre d'affaires", "value": 130.0},
                {"year": 2018, "metric": "Chiffre d'affaires", "value": 70.0},
            ],
        )

        fund = yahoo.fetch_fundamentals("RNO.PA", CompanyKind.INDUSTRIAL)

        assert fund is not None
        assert fund.esef_years == [2020, 2025]
        assert fund.manual_years == [2018, 2025]
        assert fund.available_years == 3
        # yfinance 2025 (100) < manuel (130) < ESEF (120) : l'officiel gagne.
        assert fund.table.at["Chiffre d'affaires", 2025] == 120.0
        assert fund.table.at["Bénéfice net", 2025] == 12.0
        assert fund.table.at["Chiffre d'affaires", 2020] == 80.0
        # Exercice absent de l'ESEF : la saisie manuelle le fournit.
        assert fund.table.at["Chiffre d'affaires", 2018] == 70.0
        assert fund.table.at["Marge nette", 2025] == pytest.approx(10.0)
        assert fund.table.at["Marge nette", 2020] == pytest.approx(10.0)
        assert fund.model_version == yahoo.MODEL_VERSION == 11

    def test_devise_differente_ignore_esef_et_avertit(self, monkeypatch, caplog):
        _patch_sources(monkeypatch, currency="USD")
        with caplog.at_level(logging.WARNING):
            fund = yahoo.fetch_fundamentals("RNO.PA", CompanyKind.INDUSTRIAL)
        assert fund is not None
        assert fund.esef_years is None
        assert fund.available_years == 1
        assert fund.table.at["Chiffre d'affaires", 2025] == 100.0
        assert any("devise" in record.message.lower() for record in caplog.records)

    def test_devise_des_comptes_financial_currency_prime_sur_la_cotation(self, monkeypatch):
        # TotalEnergies cote en EUR mais publie ses comptes (yfinance + ESEF) en USD.
        _patch_sources(
            monkeypatch,
            currency="EUR",
            financial_currency="USD",
            facts_currency="USD",
        )
        fund = yahoo.fetch_fundamentals("TTE.PA", CompanyKind.INDUSTRIAL)
        assert fund is not None
        assert fund.esef_years == [2020, 2025]
        assert fund.table.at["Chiffre d'affaires", 2025] == 120.0

    def test_sans_esef_ni_manuel_comportement_inchange(self, monkeypatch):
        _patch_sources(monkeypatch)
        monkeypatch.setattr(esef, "facts_latest", lambda ticker: {})
        fund = yahoo.fetch_fundamentals("RNO.PA", CompanyKind.INDUSTRIAL)
        assert fund is not None
        assert fund.esef_years is None
        assert fund.table.at["Chiffre d'affaires", 2025] == 100.0
