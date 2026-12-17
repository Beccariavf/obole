"""Tests purs de la section Dividende (engine/dividends.py, sans réseau)."""

from __future__ import annotations

import pandas as pd
import pytest

from obole.engine import dividends as d


def _idx(start: str, end: str, freq: str = "D") -> pd.DatetimeIndex:
    return pd.date_range(start, end, freq=freq)


class TestFrequency:
    def test_semestrial(self):
        events = {"2024-06-15": 1.0, "2024-12-15": 1.0, "2025-06-15": 1.2, "2025-12-15": 1.2}
        assert d.frequency(events) == "Semestriel"

    def test_quarterly(self):
        events = {
            "2025-03-31": 0.5,
            "2025-06-30": 0.5,
            "2025-09-30": 0.5,
            "2025-12-31": 0.5,
        }
        assert d.frequency(events) == "Trimestriel"

    def test_annual(self):
        events = {"2025-06-15": 1.0}
        assert d.frequency(events) == "Annuel"

    def test_none_when_empty(self):
        assert d.frequency({}) is None


class TestIncreaseAndNoCut:
    def test_consecutive_increases(self):
        by_year = {2022: 1.0, 2023: 1.1, 2024: 1.2, 2025: 1.3}
        assert d.increase_years(by_year) == 3
        assert d.no_cut_years(by_year) == 3

    def test_cut_interrupts(self):
        by_year = {2022: 1.0, 2023: 1.2, 2024: 1.0, 2025: 1.1}
        assert d.increase_years(by_year) == 1

    def test_stable_counts_as_no_cut_not_increase(self):
        """« Augmentation » = hausse STRICTE ; « sans baisse » = hausse OU stabilité."""
        by_year = {2023: 1.0, 2024: 1.0, 2025: 1.0}
        assert d.increase_years(by_year) == 0
        assert d.no_cut_years(by_year) == 2

    def test_increase_and_no_cut_differ_on_plateau(self):
        by_year = {2020: 1.0, 2021: 1.1, 2022: 1.1, 2023: 1.2}
        assert d.increase_years(by_year) == 1  # seul 2022->2023 est strictement croissant
        assert d.no_cut_years(by_year) == 3

    def test_none_when_empty(self):
        assert d.increase_years({}) is None
        assert d.no_cut_years({}) is None


class TestCagr:
    def test_five_years(self):
        import pytest

        by_year = {2020: 1.0, 2021: 1.1, 2022: 1.2, 2023: 1.3, 2024: 1.4, 2025: 1.5}
        assert d.cagr(by_year, 5) == pytest.approx(8.447, abs=0.01)

    def test_too_short(self):
        assert d.cagr({2024: 1.0, 2025: 1.1}, 5) is None

    def test_negative_base_is_none(self):
        assert (
            d.cagr({2020: -1.0, 2021: 1.0, 2022: 1.0, 2023: 1.0, 2024: 1.0, 2025: 1.0}, 5) is None
        )


class TestGrowthSeries:
    def test_yoy(self):
        out = d.growth_series({2023: 1.0, 2024: 1.1, 2025: 0.55})
        assert out[2023] is None  # pas d'année précédente
        assert round(out[2024], 4) == 10.0
        assert round(out[2025], 4) == -50.0


class TestInForceYieldSeries:
    def test_aligned_on_prices_index(self):
        idx = _idx("2024-01-01", "2025-12-31", "ME")
        prices = pd.Series(100.0, index=idx)
        events = {"2024-06-15": 1.0, "2024-12-15": 1.0, "2025-06-15": 1.2, "2025-12-15": 1.2}
        s = d.in_force_yield_series(prices, events)
        assert len(s) == len(idx)
        assert list(s.index) == list(idx)
        # Fin 2025 : cadence semestrielle 2 -> 2 derniers versements = 1.2 + 1.2.
        assert round(s.iloc[-1], 3) == 2.4

    def test_tz_aware_prices(self):
        idx = pd.date_range("2024-01-01", "2025-12-31", freq="ME", tz="Europe/Paris")
        prices = pd.Series(100.0, index=idx)
        events = {"2024-06-15": 1.0, "2024-12-15": 1.0}
        s = d.in_force_yield_series(prices, events)
        assert len(s) == len(idx)
        assert s.iloc[-1] is not None

    def test_zero_price_is_none(self):
        idx = _idx("2025-01-01", "2025-12-31", "ME")
        prices = pd.Series([0.0] * len(idx), index=idx)
        s = d.in_force_yield_series(prices, {"2025-06-15": 1.0})
        assert pd.isna(s.iloc[-1])

    def test_extra_by_year_staircase(self):
        idx = _idx("2024-01-01", "2025-12-31", "ME")
        prices = pd.Series(100.0, index=idx)
        events = {"2024-06-15": 1.0, "2024-12-15": 1.0, "2025-06-15": 1.0, "2025-12-15": 1.0}
        s = d.in_force_yield_series(prices, events, extra_by_year={2025: 2.0})
        # Fin 2025 : 2 versements (cadence 2) + 2 de rachats = 4 %.
        # Fin 2024 : aucun historique avant 2024 -> cadence 1 -> 1 % (pas de rachat).
        assert round(s.iloc[-1], 3) == 4.0
        dec2024 = idx.get_loc(pd.Timestamp("2024-12-31"))
        assert round(s.iloc[dec2024], 3) == 1.0

    def test_no_events_returns_empty(self):
        idx = _idx("2025-01-01", "2025-12-31", "ME")
        prices = pd.Series(100.0, index=idx)
        s = d.in_force_yield_series(prices, {})
        assert s.dropna().empty

    def test_mixed_naive_and_aware_events(self):
        idx = pd.date_range("2024-01-01", "2025-12-31", freq="ME", tz="Europe/Paris")
        prices = pd.Series(100.0, index=idx)
        events = {
            "2024-06-15T00:00:00+02:00": 1.0,
            "2024-12-15": 1.0,
        }
        s = d.in_force_yield_series(prices, events)
        assert len(s) == len(idx)
        assert pd.notna(s.iloc[-1])

    def test_exceptionnel_excluded_from_series(self):
        idx = _idx("2024-01-01", "2025-12-31", "ME")
        prices = pd.Series(100.0, index=idx)
        events = {"2024-06-15": 1.0, "2024-12-15": 1.0, "2025-06-15": 1.0, "2025-12-15": 1.0}
        marks = {"2025-12-15": "exceptionnel"}
        s = d.in_force_yield_series(prices, events, marks=marks)
        # Le versement exceptionnel de fin 2025 est exclu : cadence 2 -> 2025-06-15 + 2024-12-15.
        assert round(s.iloc[-1], 3) == 2.0


class TestBuybacksPerShare:
    """Rachats TOTAUX (cash-flow) ramenés par action — sinon rendement aberrant."""

    def test_divides_total_by_shares(self):
        # 230 800 000 € de rachats / 635 000 000 actions = 0,3635 €/action.
        out = d.buybacks_per_share({2024: 230_800_000.0}, {2024: 635_000_000.0})
        assert out[2024] == pytest.approx(0.3635, abs=1e-4)

    def test_closest_year_fallback(self):
        # Exercice 2023 absent des comptes -> repli sur 2024 (le plus proche).
        out = d.buybacks_per_share({2023: 1_000_000.0}, {2024: 500_000.0})
        assert out[2023] == pytest.approx(2.0)

    def test_missing_shares_returns_empty(self):
        assert d.buybacks_per_share({2024: 1_000_000.0}, None) == {}
        assert d.buybacks_per_share({2024: 1_000_000.0}, {}) == {}

    def test_zero_shares_ignored(self):
        # Actions nulles -> exercice ignoré (jamais d'infini).
        assert d.buybacks_per_share({2024: 1_000_000.0}, {2024: 0.0}) == {}

    def test_no_buybacks_returns_empty(self):
        assert d.buybacks_per_share(None, {2024: 1_000_000.0}) == {}
        assert d.buybacks_per_share({}, {2024: 1_000_000.0}) == {}


class TestShareholderYieldMagnitude:
    """Garde-fou de magnitude : un rendement actionnaire reste de l'ordre de
    quelques % (jamais des milliards, symptôme d'un total non divisé par action)."""

    def test_shareholder_yield_is_few_percent(self):
        idx = _idx("2024-01-01", "2025-12-31", "ME")
        prices = pd.Series(150.0, index=idx)
        events = {"2024-06-15": 3.0, "2024-12-15": 3.0, "2025-06-15": 3.0, "2025-12-15": 3.0}
        # Rachats : 230,8 M€ / 635 M actions = 0,3635 €/action (déjà par action).
        extra = d.buybacks_per_share({2025: 230_800_000.0}, {2025: 635_000_000.0})
        s = d.in_force_yield_series(prices, events, extra_by_year=extra)
        # 6 € de dividendes (cadence 2, 2 derniers) + 0,36 € de rachats -> ~4,2 %.
        assert s.iloc[-1] == pytest.approx(4.24, abs=0.1)
        assert s.max() < 100  # jamais de valeur aberrante


class TestSummary:
    """`summary` = agrégat consommé par l'API (source unique des KPI dividende)."""

    def test_returns_all_keys(self):
        out = d.summary({"2024-06-15": 1.0}, {2020: 1.0, 2021: 1.1})
        assert set(out) == {
            "increase_years",
            "no_cut_years",
            "cagr",
            "frequency",
            "perf_pct",
            "growth",
        }

    def test_excludes_current_year_from_regularity(self):
        # 2026 (année en cours) est incomplète -> écartée des stats de régularité.
        current = pd.Timestamp.today().year
        per_share = {2023: 1.0, 2024: 1.1, 2025: 1.2, current: 0.4}
        out = d.summary({}, per_share)
        # Sans l'année partielle, la série est croissante sur 2 ans.
        assert out["increase_years"] == 2
        assert out["no_cut_years"] == 2

    def test_growth_excludes_current_partial_year(self):
        """La croissance YoY ne doit pas inclure l'année en cours (partielle).

        Sinon la dernière barre montre une fausse chute (ex. payeur trimestriel
        à −50 % en milieu d'année). Même exclusion que la régularité.
        """
        current = pd.Timestamp.today().year
        per_share = {2023: 1.0, 2024: 1.1, 2025: 1.2, current: 0.4}
        out = d.summary({}, per_share)
        # L'année en cours est absente de la série de croissance.
        assert current not in out["growth"]
        assert out["growth"][2024] == pytest.approx(10.0)

    def test_cagr_uses_config_horizons(self):
        from obole import config

        per_share = {y: 1.0 + 0.1 * (y - 2015) for y in range(2015, 2025)}
        out = d.summary({}, per_share)
        assert set(out["cagr"]) == set(config.DIVIDEND_CAGR_HORIZONS)

    def test_frequency_and_growth(self):
        out = d.summary(
            {"2024-06-15": 1.0, "2024-12-15": 1.0},
            {2023: 1.0, 2024: 1.1},
        )
        assert out["frequency"] == "Semestriel"
        assert out["growth"][2024] == pytest.approx(10.0)

    def test_perf_pct(self):
        out = d.summary({}, {2020: 1.0, 2024: 1.5})
        assert out["perf_pct"] == pytest.approx(50.0)


class TestPaymentCadence:
    def test_no_history_is_one(self):
        assert d.payment_cadence({}, 2026) == 1
        assert d.payment_cadence({"2026-05-26": 1.0}, 2026) == 1

    def test_mode_over_last_three_past_years(self):
        events = {
            "2022-05-01": 1.0,
            "2023-05-01": 1.0,
            "2024-05-01": 1.0,
            "2024-11-01": 1.0,
            "2025-05-01": 1.0,
            "2025-11-01": 1.0,
        }
        # Années retenues : 2025 (2), 2024 (2), 2023 (1) -> mode 2.
        assert d.payment_cadence(events, 2026) == 2

    def test_tie_picks_smallest(self):
        events = {
            "2024-05-01": 1.0,
            "2025-05-01": 1.0,
            "2025-11-01": 1.0,
        }
        # 2025 (2) et 2024 (1) : égalité de fréquence -> plus petite valeur = 1.
        assert d.payment_cadence(events, 2026) == 1

    def test_lookback_can_skip_an_empty_year(self):
        events = {
            "2022-05-01": 1.0,
            "2022-11-01": 1.0,
            "2024-05-01": 1.0,
            "2025-05-01": 1.0,
        }
        # 2025 (1), 2024 (1), 2022 (2) : 2023 vide est sauté, lookback 4 ans.
        assert d.payment_cadence(events, 2026) == 1
        events_only_2022 = {"2022-05-01": 1.0, "2022-11-01": 1.0}
        assert d.payment_cadence(events_only_2022, 2026) == 2
        assert d.payment_cadence(events_only_2022, 2027) == 1

    def test_bounded_to_four(self):
        events = {f"{y}-{m:02d}-15": 1.0 for y in (2024, 2025) for m in range(1, 13)}
        assert d.payment_cadence(events, 2026) == 4

    def test_exceptionnel_excluded_from_cadence(self):
        events = {"2024-05-01": 1.0, "2024-11-01": 1.0, "2025-05-01": 1.0}
        marks = {"2024-11-01": "exceptionnel"}
        # 2024 ne compte plus qu'un versement -> 2025 (1), 2024 (1) -> mode 1.
        assert d.payment_cadence(events, 2026, marks) == 1


class TestInForcePerShare:
    def test_none_without_events_or_before_first(self):
        assert d.in_force_per_share({}, "2026-01-01") is None
        assert d.in_force_per_share({"2025-05-01": 1.0}, "2025-04-30") is None

    def test_loreal_sliding_annual_date(self):
        events = {
            "2019-04-30": 3.85,
            "2020-07-02": 3.85,
            "2021-04-29": 4.00,
            "2022-04-26": 4.80,
        }
        assert d.in_force_per_share(events, "2021-05-15") == pytest.approx(4.00)
        idx = _idx("2021-04-29", "2021-07-02", "D")
        prices = pd.Series(100.0, index=idx)
        s = d.in_force_yield_series(prices, events)
        assert s.max() == pytest.approx(4.0)
        assert not any(abs(v - 7.85) < 1e-6 for v in s.dropna())

    def test_aca_without_mark_and_alert(self):
        events = {
            "2024-05-29": 1.05,
            "2025-05-26": 1.10,
            "2026-05-26": 1.13,
            "2026-10-13": 0.57,
        }
        assert d.in_force_per_share(events, "2026-12-17") == pytest.approx(0.57)
        assert "2026-10-13" in d.rhythm_alerts(events, today="2026-12-17")

    def test_aca_with_acompte_mark(self):
        events = {
            "2024-05-29": 1.05,
            "2025-05-26": 1.10,
            "2026-05-26": 1.13,
            "2026-10-13": 0.57,
        }
        marks = {"2026-10-13": "acompte"}
        assert d.in_force_per_share(events, "2026-12-17", marks) == pytest.approx(1.13)
        assert d.rhythm_alerts(events, marks=marks, today="2026-12-17") == []
        assert d.effective_cadence(events, "2026-12-17", marks) == 2

    def test_aca_suspension(self):
        events = {"2019-05-24": 0.69, "2021-05-18": 0.80}
        assert d.in_force_per_share(events, "2020-12-01") == 0.0
        assert d.in_force_per_share(events, "2021-06-01") == pytest.approx(0.80)
        assert d.in_force_per_share(events, "2022-05-20") == pytest.approx(0.80)

    def test_bnp_with_acompte_mark(self):
        events = {
            "2023-05-16": 3.90,
            "2024-05-16": 4.60,
            "2025-05-19": 4.79,
            "2025-09-26": 2.59,
            "2026-05-18": 2.57,
            "2026-09-24": 3.23,
        }
        marks = {"2025-09-26": "acompte"}
        assert d.in_force_per_share(events, "2026-12-17", marks) == pytest.approx(5.80)
        # Avant le solde, l'acompte garde le rendement d'avant l'acompte (4,79 €).
        assert d.in_force_per_share(events, "2025-10-01", marks) == pytest.approx(4.79)
        # Avec le rythme semestriel actif, le versement de septembre 2026 n'alerte pas.
        assert d.rhythm_alerts(events, marks=marks, today="2026-12-17") == []

    def test_bnp_deux_acomptes_marques_successifs(self):
        """Un second acompte annuel garde aussi le rendement d'avant l'acompte (k=2)."""
        events = {
            "2023-05-16": 3.90,
            "2024-05-16": 4.60,
            "2025-05-19": 4.79,
            "2025-09-26": 2.59,
            "2026-05-18": 2.57,
            "2026-09-24": 3.23,
        }
        marks = {"2025-09-26": "acompte", "2026-09-24": "acompte"}
        # Veille du 2e acompte : les deux derniers versements actifs (2026-05-18 + 2025-09-26).
        assert d.in_force_per_share(events, "2026-09-23", marks) == pytest.approx(5.16)
        # Au 2e acompte marqué : on conserve exactement le rendement d'avant.
        assert d.in_force_per_share(events, "2026-09-24", marks) == pytest.approx(5.16)
        # Puis le solde de mai 2027 ramène la somme des 2 versements les plus récents.
        events["2027-05-17"] = 2.80
        assert d.in_force_per_share(events, "2027-12-17", marks) == pytest.approx(6.03)

    def test_totalenergies_exceptionnel_excluded(self):
        events = {
            "2022-03-28": 0.69,
            "2022-06-27": 0.69,
            "2022-09-26": 0.69,
            "2022-12-06": 1.00,
            "2022-12-12": 0.69,
            "2023-03-27": 0.74,
            "2023-06-26": 0.74,
            "2023-09-25": 0.74,
            "2023-12-11": 0.74,
        }
        marks = {"2022-12-06": "exceptionnel"}
        assert d.in_force_per_share(events, "2023-12-31", marks) == pytest.approx(0.74 * 4)
        # À cette date, l'exceptionnel entrerait dans les 4 derniers versements sans marque.
        value = d.in_force_per_share(events, "2023-03-27", marks)
        assert value == pytest.approx(0.74 + 0.69 * 3)
        without_mark = d.in_force_per_share(events, "2023-03-27")
        assert without_mark is not None and without_mark > value

    def test_pernod_semestriel_exercice_juin(self):
        events = {
            "2022-11-23": 1.00,
            "2023-06-30": 1.00,
            "2023-11-28": 1.05,
            "2024-06-28": 1.05,
            "2024-11-27": 1.10,
            "2025-06-27": 1.10,
        }
        assert d.payment_cadence(events, 2025) == 2
        assert d.in_force_per_share(events, "2025-12-17") == pytest.approx(2.20)
