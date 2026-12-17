"""Métriques financières (#49 4.4/4.5) — formules, profil et recalcul manuel.

Tests purs, sans réseau : construction du tableau financier depuis yfinance,
partage exact des formules avec le recalcul après saisie manuelle, profil
banque/assureur et lignes brutes de valorisation (P/TBV).
"""

from __future__ import annotations

import pandas as pd
import pytest

from obole import config
from obole import models as fin
from obole.data import fundamentals as f
from obole.engine import valuation as v
from obole.models import CompanyKind


def _df(rows: dict, years=(2025, 2024)) -> pd.DataFrame:
    cols = [pd.Timestamp(f"{y}-12-31") for y in years]
    return pd.DataFrame(
        {c: [rows[k][i] for k in rows] for i, c in enumerate(cols)}, index=list(rows.keys())
    )


def _financial_frames():
    fin_df = _df(
        {
            "Operating Revenue": [1000.0, 900.0],
            "Operating Expense": [600.0, 560.0],
            "Net Income Common Stockholders": [120.0, 100.0],
            "Net Income": [130.0, 105.0],
            "Diluted EPS": [1.2, 1.0],
        }
    )
    bs = _df(
        {
            "Total Assets": [20000.0, 19000.0],
            "Stockholders Equity": [1000.0, 900.0],
            "Goodwill And Other Intangible Assets": [200.0, 200.0],
            "Ordinary Shares Number": [100.0, 100.0],
        }
    )
    return fin_df, bs, pd.DataFrame()


class TestFinancialTaxonomy:
    def test_noms_canoniques_et_roles(self):
        metrics = dict(config.FINANCIAL_METRICS)
        sources = [n for n, r in config.FINANCIAL_METRICS if r == "source"]
        derived = [n for n, r in config.FINANCIAL_METRICS if r == "derived"]
        assert sources == [
            "Revenus",
            "Charges d'exploitation",
            "Bénéfice net",
            "BNPA dilué",
            "Total de l'actif",
            "Actif net",
            "Écarts d'acquisition et incorporels",
            "Actions en circulation",
            "Coût du risque",
            "Encours de crédits clients",
            "CSM",
            "Ratio combiné",
            "Ratio CET1",
            "Ratio Solvabilité II",
        ]
        assert derived == [
            "Actif net tangible",
            "Actif net tangible par action",
            "ROA",
            "ROE",
            "ROTE",
            "Coefficient d'exploitation",
            "Coût du risque (pb)",
            "Capitaux propres + CSM nette",
            "Capitaux propres + CSM nette par action",
        ]
        assert metrics["Ratio CET1"] == "source"
        assert metrics["Ratio combiné"] == "source"
        assert "Ratio CET1" in {n for n, _ in config.FUNDAMENTAL_METRICS_ALL}
        assert "Ratio combiné" in {n for n, _ in config.FUNDAMENTAL_METRICS_ALL}
        assert "Ratio combiné" not in config.ESEF_METRIC_MAP
        assert config.METRIC_UNITS["Ratio combiné"] == "pct"
        assert config.RATIO_THRESHOLDS["Ratio combiné"] == (100.0, "le")
        assert config.INSURER_CSM_TAX_RATE == 25.0

    def test_taxonomie_quantitatif_financier_coherente(self):
        """#51 : chaque métrique des cartes existe dans FINANCIAL_METRICS."""
        names = {n for n, _ in config.FINANCIAL_METRICS}
        assert set(config.FINANCIAL_QUANT_GROUPS) == {"bank", "insurer", "other"}
        for profile, groups in config.FINANCIAL_QUANT_GROUPS.items():
            for group in groups:
                for card in group["cards"]:
                    for metric in card.get("metrics", []):
                        assert metric in names, f"{profile}/{card['title']} : {metric} inconnue"
        # Les unités et seuils des ratios financiers sont présents dans la source unique.
        assert config.METRIC_UNITS["Ratio combiné"] == "pct"
        assert config.RATIO_THRESHOLDS["Ratio combiné"][0] == 100.0
        for metric in ("ROTE", "Coefficient d'exploitation", "Ratio CET1", "Ratio Solvabilité II"):
            assert config.METRIC_UNITS[metric] == "pct"

    def test_yfinance_ne_fournit_jamais_les_postes_metier(self):
        fin_df, bs, cf = _financial_frames()
        table = f.build_table(fin_df, bs, cf, CompanyKind.FINANCIAL)
        for name in (
            "Coût du risque",
            "Encours de crédits clients",
            "CSM",
            "Ratio combiné",
            "Ratio CET1",
            "Ratio Solvabilité II",
        ):
            assert name in table.index
            assert table.loc[name].isna().all()


class TestFinancialFormulas:
    def test_metriques_derivees_depuis_yfinance(self):
        fin_df, bs, cf = _financial_frames()
        table = f.build_table(fin_df, bs, cf, CompanyKind.FINANCIAL)
        # Revenus <- Operating Revenue ; Charges <- Operating Expense
        assert table.at["Revenus", 2025] == 1000.0
        assert table.at["Charges d'exploitation", 2025] == 600.0
        # Bénéfice net <- Net Income Common Stockholders (repli Net Income)
        assert table.at["Bénéfice net", 2025] == 120.0
        assert table.at["BNPA dilué", 2025] == 1.2
        # Actif net tangible = 1000 - 200 = 800 ; par action = 8
        assert table.at["Actif net tangible", 2025] == pytest.approx(800.0)
        assert table.at["Actif net tangible par action", 2025] == pytest.approx(8.0)
        # ROTE moyen : bénéfice 120 / moyenne (800, 700) = 16 %
        assert table.at["ROTE", 2025] == pytest.approx(16.0)
        # ROE sur clôture : 120 / 1000 = 12 % ; ROA : 120 / 20000 = 0,6 %
        assert table.at["ROE", 2025] == pytest.approx(12.0)
        assert table.at["ROA", 2025] == pytest.approx(0.6)
        # Coefficient d'exploitation : 600 / 1000 = 60 %
        assert table.at["Coefficient d'exploitation", 2025] == pytest.approx(60.0)

    def test_rote_cloture_seule_si_pas_d_exercice_precedent(self):
        fin_df, bs, cf = _financial_frames()
        fin_df = fin_df[[pd.Timestamp("2025-12-31")]]
        bs = bs[[pd.Timestamp("2025-12-31")]]
        table = f.build_table(fin_df, bs, cf, CompanyKind.FINANCIAL)
        assert table.at["ROTE", 2025] == pytest.approx(120.0 / 800.0 * 100)

    def test_bnpa_dilue_repli_benefice_net_sur_actions(self):
        fin_df, bs, cf = _financial_frames()
        fin_df = fin_df.drop(index="Diluted EPS")
        table = f.build_table(fin_df, bs, cf, CompanyKind.FINANCIAL)
        assert table.at["BNPA dilué", 2025] == pytest.approx(1.2)  # 120 / 100

    def test_revenus_repli_total_revenue_et_benefice_repli_net_income(self):
        fin_df = _df(
            {"Total Revenue": [500.0, 450.0], "Net Income": [50.0, 40.0]},
        )
        bs = _df(
            {
                "Total Assets": [1000.0, 950.0],
                "Stockholders Equity": [100.0, 90.0],
                "Goodwill And Other Intangible Assets": [10.0, 10.0],
                "Ordinary Shares Number": [10.0, 10.0],
            }
        )
        table = f.build_table(fin_df, bs, pd.DataFrame(), CompanyKind.FINANCIAL)
        assert table.at["Revenus", 2025] == 500.0
        assert table.at["Bénéfice net", 2025] == 50.0

    def test_capitaux_propres_plus_csm_nette_et_par_action(self):
        """#51 : dérivé assureur avec CSM, et absence sans CSM (jamais inventé)."""
        fin_df, bs, cf = _financial_frames()
        table = f.build_table(fin_df, bs, cf, CompanyKind.FINANCIAL)
        # Sans CSM : dérivé vide (NaN), pas de calcul inventé.
        assert table.loc["Capitaux propres + CSM nette"].isna().all()
        assert table.loc["Capitaux propres + CSM nette par action"].isna().all()

        merged, enriched = f.merge_manual(
            table,
            {
                2025: {
                    "CSM": 200.0,
                    "Actions en circulation": 100.0,
                }
            },
            CompanyKind.FINANCIAL,
        )
        # Actif net 1000 + CSM 200 × (1 − 25 %) = 1150 ; par action = 11,5
        assert merged.at["Capitaux propres + CSM nette", 2025] == pytest.approx(1150.0)
        assert merged.at["Capitaux propres + CSM nette par action", 2025] == pytest.approx(11.5)
        assert "Capitaux propres + CSM nette" in enriched
        assert "Capitaux propres + CSM nette par action" in enriched
        # 2024 n'a pas de CSM : reste vide.
        assert pd.isna(merged.at["Capitaux propres + CSM nette", 2024])

        # CSM présent mais Actif net absent : le dérivé reste vide (jamais inventé).
        fin_sans_actif = _df({"Net Income": [10.0]}, years=(2025,))
        bs_sans_actif = _df({"Total Assets": [200.0]}, years=(2025,))
        table_sans_actif = f.build_table(
            fin_sans_actif, bs_sans_actif, pd.DataFrame(), CompanyKind.FINANCIAL
        )
        merged_sans_actif, _ = f.merge_manual(
            table_sans_actif,
            {2025: {"CSM": 200.0, "Actions en circulation": 100.0}},
            CompanyKind.FINANCIAL,
        )
        assert pd.isna(merged_sans_actif.at["Capitaux propres + CSM nette", 2025])
        assert pd.isna(merged_sans_actif.at["Capitaux propres + CSM nette par action", 2025])

    def test_cout_du_risque_pb_et_recalcul_manuel_partage(self):
        fin_df, bs, cf = _financial_frames()
        table = f.build_table(fin_df, bs, cf, CompanyKind.FINANCIAL)
        merged, enriched = f.merge_manual(
            table,
            {
                2025: {
                    "Revenus": 1200.0,
                    "Charges d'exploitation": 720.0,
                    "Bénéfice net": 180.0,
                    "Actif net": 1200.0,
                    "Écarts d'acquisition et incorporels": 200.0,
                    "Actions en circulation": 120.0,
                    "Coût du risque": 60.0,
                    "Encours de crédits clients": 15000.0,
                }
            },
            CompanyKind.FINANCIAL,
        )
        assert merged.at["Actif net tangible", 2025] == pytest.approx(1000.0)
        assert merged.at["Actif net tangible par action", 2025] == pytest.approx(1000 / 120)
        # ROTE moyen : 180 / moyenne(1000, 700) = 21,176 %
        assert merged.at["ROTE", 2025] == pytest.approx(180.0 / 850.0 * 100)
        assert merged.at["Coefficient d'exploitation", 2025] == pytest.approx(60.0)
        assert merged.at["Coût du risque (pb)", 2025] == pytest.approx(40.0)
        assert merged.at["ROE", 2025] == pytest.approx(15.0)
        for name in (
            "Actif net tangible",
            "Actif net tangible par action",
            "ROTE",
            "Coefficient d'exploitation",
            "Coût du risque (pb)",
        ):
            assert name in enriched


class TestFinancialProfile:
    @pytest.mark.parametrize(
        "industry,expected",
        [
            ("Banks - Diversified", "bank"),
            ("Banks - Regional", "bank"),
            ("Insurance - Diversified", "insurer"),
            ("Insurance - Life", "insurer"),
            (None, "other"),
            ("Software - Infrastructure", "other"),
        ],
    )
    def test_profil(self, industry, expected):
        assert fin.financial_profile(industry) == expected


class TestFinancialValuationRows:
    def test_valuation_rows_expose_actif_net_tangible(self):
        fin_df, bs, cf = _financial_frames()
        rows = f.valuation_rows(fin_df, bs, cf, CompanyKind.FINANCIAL)
        assert "tangible_equity" in rows
        assert "fcf" not in rows and "ebitda" not in rows
        assert rows["tangible_equity"][pd.Timestamp("2025-12-31")] == pytest.approx(800.0)

    def test_valuation_build_calcule_p_tbv_et_per(self):
        fin_df, bs, cf = _financial_frames()
        rows = f.valuation_rows(fin_df, bs, cf, CompanyKind.FINANCIAL)
        idx = pd.date_range("2024-01-01", "2025-12-31", freq="D")
        prices = pd.Series(10.0, index=idx)  # capi = 10 × 100 = 1000
        val = v.build(pd.DataFrame(), rows, prices)
        # PER 2025 = 1000 / 120 ; P/TBV = 1000 / 800 = 1.25
        assert val.at["PER", 2025] == pytest.approx(1000 / 120)
        assert val.at["P/TBV", 2025] == pytest.approx(1.25)


class TestCsvCet1Integration:
    """#49 critère 6 — un import CSV de « Ratio CET1 » apparaît dans la carte Santé."""

    def test_import_csv_cet1_affiche_dans_sante(self, tmp_path, monkeypatch):
        from fastapi.testclient import TestClient
        from tests.test_analysis import _make_prices

        from obole import config
        from obole.api.app import app as fastapi_app
        from obole.data import yahoo

        monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")

        cols = [pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31")]
        fin_df = pd.DataFrame(
            {
                cols[0]: [1000.0, 600.0, 120.0, 1.2],
                cols[1]: [900.0, 560.0, 100.0, 1.0],
            },
            index=[
                "Operating Revenue",
                "Operating Expense",
                "Net Income Common Stockholders",
                "Diluted EPS",
            ],
        )
        bs = pd.DataFrame(
            {
                cols[0]: [20000.0, 1000.0, 200.0, 100.0],
                cols[1]: [19000.0, 900.0, 200.0, 100.0],
            },
            index=[
                "Total Assets",
                "Stockholders Equity",
                "Goodwill And Other Intangible Assets",
                "Ordinary Shares Number",
            ],
        )
        info = {
            "sector": "Financial Services",
            "industry": "Banks - Diversified",
            "longName": "Crédit Agricole",
            "trailingPE": 7.2,
            "priceToBook": 0.56,
        }

        class _FakeTicker:
            def __init__(self, _ticker):
                self.info = info
                self.financials = fin_df
                self.balance_sheet = bs
                self.cashflow = pd.DataFrame()
                self.dividends = pd.Series(dtype=float)
                self.revenue_estimate = None
                self.earnings_estimate = None
                self.calendar = {}

        monkeypatch.setattr(yahoo.yf, "Ticker", _FakeTicker)
        prices = _make_prices()
        monkeypatch.setattr("obole.services.analysis.yahoo.fetch_prices", lambda _t: prices)
        monkeypatch.setattr("obole.services.analysis.benchmark_prices", lambda: None)

        client = TestClient(fastapi_app)
        resp = client.post(
            "/api/manual/ACA.PA/csv",
            files={"file": ("cet1.csv", b"year;Ratio CET1\n2025;13,5\n", "text/csv")},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["entries"] == 1

        stock = client.get("/api/stock/ACA.PA")
        assert stock.status_code == 200, stock.text
        payload = stock.json()
        assert payload["identity"]["financial_profile"] == "bank"
        sante = next(c for c in payload["summary"] if c["id"] == "sante")
        cet1 = next(r for r in sante["rows"] if r["key"] == "cet1")
        assert cet1["value"] == pytest.approx(13.5)
        assert cet1["good"] is True


class TestFinancialValuationCalc:
    """#49 4.7 — calculatrice financière : PER + P/TBV, sans FCF, justifié."""

    def test_methodes_eps_tbv_et_justifie(self, tmp_path, monkeypatch):
        from datetime import date

        from obole import config
        from obole.data import cache
        from obole.models import Fundamentals, PriceSeries
        from obole.services.analysis import _valuation_calc_payload

        monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")
        years = [2025, 2024, 2023, 2022, 2021]
        table = pd.DataFrame(
            {
                "Actions en circulation": [100.0] * 5,
                "BNPA dilué": [1.2, 1.0, 0.9, 0.8, 0.7],
                "Actif net tangible par action": [8.0, 7.0, 6.0, 5.0, 4.0],
                "ROTE": [12.0, 11.0, 10.0, 9.0, 8.0],
            },
            index=years,
        ).T
        table.columns.name = None
        valuation = pd.DataFrame(
            {
                "PER": [10.0, 9.0, 8.0, 7.0, 6.0],
                "P/TBV": [1.25, 1.0, 0.9, 0.8, 0.7],
            },
            index=years,
        ).T
        fund = Fundamentals(
            table=table,
            kind=CompanyKind.FINANCIAL,
            available_years=5,
            fetched_at=date.today(),
            valuation=valuation,
        )
        idx = pd.date_range("2024-01-01", periods=10, freq="D")
        prices = PriceSeries(
            raw=pd.Series(10.0, index=idx),
            adjusted=pd.Series(10.0, index=idx),
            fetched_at=date.today(),
        )
        payload = _valuation_calc_payload(fund, prices, "ACA.PA")
        assert payload is not None
        keys = [m["key"] for m in payload["metrics"]]
        assert keys == ["eps", "tbv"]
        assert "fcf" not in keys
        tbv = next(m for m in payload["metrics"] if m["key"] == "tbv")
        assert tbv["multiple"] == "P/TBV"
        assert tbv["latest"] == pytest.approx(8.0)
        assert tbv["current_multiple"] == pytest.approx(10.0 / 8.0)
        assert tbv["median"]["10"] == pytest.approx(0.9)
        # ROTE moyen 5A = 10 % ; (10 - 2) / (10 - 2) = 1,0×
        assert payload["justified_ptbv"] == pytest.approx(1.0)
        # Le réglage du coût du capital modifie le justifié.
        cache.set_settings({"financial_cost_of_equity": 12, "financial_growth": 2})
        payload2 = _valuation_calc_payload(fund, prices, "ACA.PA")
        assert payload2["justified_ptbv"] == pytest.approx((10 - 2) / (12 - 2))

    def test_assureur_propose_csm_book_entre_eps_et_tbv(self, tmp_path, monkeypatch):
        from datetime import date

        from obole import config
        from obole.models import Fundamentals, Identity, PriceSeries
        from obole.services.analysis import _valuation_calc_payload

        monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")
        years = [2025, 2024, 2023, 2022, 2021]
        table = pd.DataFrame(
            {
                "Actions en circulation": [100.0] * 5,
                "BNPA dilué": [1.2, 1.0, 0.9, 0.8, 0.7],
                "Actif net tangible par action": [8.0, 7.0, 6.0, 5.0, 4.0],
                "Capitaux propres + CSM nette par action": [12.0, 11.0, 10.0, 9.0, 8.0],
                "ROTE": [12.0, 11.0, 10.0, 9.0, 8.0],
            },
            index=years,
        ).T
        table.columns.name = None
        valuation = pd.DataFrame(
            {
                "PER": [10.0, 9.0, 8.0, 7.0, 6.0],
                "P/TBV": [1.25, 1.0, 0.9, 0.8, 0.7],
            },
            index=years,
        ).T
        fund = Fundamentals(
            table=table,
            kind=CompanyKind.FINANCIAL,
            available_years=5,
            fetched_at=date.today(),
            valuation=valuation,
        )
        idx = pd.date_range("2024-01-01", periods=10, freq="D")
        prices = PriceSeries(
            raw=pd.Series(10.0, index=idx),
            adjusted=pd.Series(10.0, index=idx),
            fetched_at=date.today(),
        )
        insurer = Identity(ticker="CS.PA", industry="Insurance - Life")
        payload = _valuation_calc_payload(fund, prices, "CS.PA", insurer)
        assert payload is not None
        keys = [m["key"] for m in payload["metrics"]]
        assert keys == ["eps", "csm_book", "tbv"]
        csm = next(m for m in payload["metrics"] if m["key"] == "csm_book")
        assert csm["label"] == "Capitaux propres + CSM nette/Action"
        assert csm["multiple"] == "P/(CP+CSM)"
        assert csm["latest"] == pytest.approx(12.0)
        assert csm["current_multiple"] == pytest.approx(10.0 / 12.0, abs=1e-4)
        # Multiple historique absent -> médiane vide, sans erreur.
        assert csm["median"] == {}
        assert payload["default_metric"] == "csm_book"
        assert payload["justified_ptbv"] == pytest.approx(1.0)

        # Banque et « other » gardent eps + tbv comme aujourd'hui.
        bank = Identity(ticker="ACA.PA", industry="Banks - Diversified")
        bank_payload = _valuation_calc_payload(fund, prices, "ACA.PA", bank)
        assert [m["key"] for m in bank_payload["metrics"]] == ["eps", "tbv"]
        assert bank_payload["default_metric"] == "eps"
        other = Identity(ticker="OTHER.PA", industry="Asset Management")
        other_payload = _valuation_calc_payload(fund, prices, "OTHER.PA", other)
        assert [m["key"] for m in other_payload["metrics"]] == ["eps", "tbv"]
        assert other_payload["default_metric"] == "eps"
