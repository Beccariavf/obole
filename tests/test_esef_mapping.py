"""Correspondance ESEF -> métriques canoniques (#50) — fonction pure, hors réseau."""

from __future__ import annotations

import logging

from obole import config
from obole.data.esef_mapping import _parse_expression, map_facts
from obole.models import CompanyKind


def _facts(*rows: tuple[str, str | None, str, str, float]) -> dict:
    return {(concept, start, end, unit): value for concept, start, end, unit, value in rows}


def _flow(
    concept: str,
    year: int,
    value: float,
    *,
    unit: str = "iso4217:EUR",
    start: str | None = None,
    end: str | None = None,
) -> tuple:
    return (
        concept,
        start or f"{year}-01-01",
        end or f"{year}-12-31",
        unit,
        value,
    )


def _stock(
    concept: str, year: int, value: float, *, unit: str = "iso4217:EUR", day: str = "12-31"
) -> tuple:
    return (concept, None, f"{year}-{day}", unit, value)


class TestExpressions:
    def test_alternative_ordonnee_et_repli(self):
        # Les deux alternatives existent : la première gagne.
        facts = _facts(
            _flow("ifrs-full:Revenue", 2025, 100.0),
            _flow("ifrs-full:RevenueFromContractsWithCustomers", 2025, 90.0),
            _flow("ifrs-full:RevenueFromContractsWithCustomers", 2024, 80.0),
        )
        out = map_facts(facts, CompanyKind.INDUSTRIAL, "other", "EUR")
        assert out[2025]["Chiffre d'affaires"] == 100.0
        assert out[2024]["Chiffre d'affaires"] == 80.0

    def test_signe_unaire_initial_n_affecte_que_le_premier_terme(self):
        assert _parse_expression("- x:A + x:B") == [(-1, "x:A"), (1, "x:B")]
        assert _parse_expression("+ x:A - x:B") == [(1, "x:A"), (-1, "x:B")]

    def test_somme_signed_capex_abs_et_fcf(self):
        # Achats reportés négativement (sortie de cash) alors que la table
        # yfinance stocke CAPEX POSITIF : la valeur absolue rétablit la convention.
        facts = _facts(
            _flow(
                "ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                2025,
                -60.0,
            ),
            _flow(
                "ifrs-full:PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities", 2025, -15.0
            ),
            _flow("ifrs-full:CashFlowsFromUsedInOperatingActivities", 2025, 120.0),
        )
        out = map_facts(facts, CompanyKind.INDUSTRIAL, "other", "EUR")
        assert out[2025]["CAPEX"] == 75.0
        assert out[2025]["Free Cash Flow"] == 45.0  # 120 − |75|

    def test_prefiixe_extension_variable_selon_annee(self):
        # Le préfixe d'extension change chaque année (CASAP3_2024_FR / 2025_FR).
        facts = _facts(
            _flow("CASAP3_2024_FR:NetBankingIncome", 2024, 900.0),
            _flow("CASAP3_2024_FR:GrossOperatingIncome", 2024, 400.0),
            _flow("CASAP3_2025_FR:NetBankingIncome", 2025, 1000.0),
            _flow("CASAP3_2025_FR:GrossOperatingIncome", 2025, 450.0),
        )
        out = map_facts(facts, CompanyKind.FINANCIAL, "bank", "EUR")
        assert out[2024]["Revenus"] == 900.0
        assert out[2024]["Charges d'exploitation"] == 500.0
        assert out[2025]["Revenus"] == 1000.0
        assert out[2025]["Charges d'exploitation"] == 550.0

    def test_sous_total_incorporels_et_csm_additionnee(self):
        all_facts = _facts(
            _stock("ifrs-full:Goodwill", 2025, 300.0),
            _stock("ifrs-full:IntangibleAssetsOtherThanGoodwill", 2025, 50.0),
            _stock("axa:ContractualServiceMarginInsuranceLiabilities", 2025, 34669.0),
            _stock("axa:ContractualServiceMarginInsuranceAssets", 2025, 1417.0),
        )
        out = map_facts(all_facts, CompanyKind.FINANCIAL, "insurer", "EUR")
        assert out[2025]["Écarts d'acquisition et incorporels"] == 350.0
        assert out[2025]["CSM"] == 36086.0

    def test_dette_nette_derivee(self):
        facts = _facts(
            _stock("ifrs-full:Borrowings", 2025, 40.0),
            _stock("ifrs-full:CashAndCashEquivalents", 2025, 15.0),
        )
        out = map_facts(facts, CompanyKind.INDUSTRIAL, "other", "EUR")
        assert out[2025]["Dette brute"] == 40.0
        assert out[2025]["Dette nette"] == 25.0

    def test_dette_nette_absente_si_tresorerie_manque(self):
        facts = _facts(_stock("ifrs-full:Borrowings", 2025, 40.0))
        out = map_facts(facts, CompanyKind.INDUSTRIAL, "other", "EUR")
        assert out[2025]["Dette brute"] == 40.0
        assert "Dette nette" not in out[2025]


class TestProfilsEtSchemas:
    def test_cout_du_risque_banque_absolu_et_absent_assureur(self):
        facts = _facts(
            _flow("CASAP3_2025_FR:CostOfRisk", 2025, -1973.0),
            _stock("axa:ContractualServiceMarginInsuranceLiabilities", 2025, 100.0),
            _stock("axa:ContractualServiceMarginInsuranceAssets", 2025, 10.0),
        )
        bank = map_facts(facts, CompanyKind.FINANCIAL, "bank", "EUR")
        assert bank[2025]["Coût du risque"] == 1973.0
        assert "CSM" not in bank[2025]
        insurer = map_facts(facts, CompanyKind.FINANCIAL, "insurer", "EUR")
        assert insurer[2025]["CSM"] == 110.0
        assert "Coût du risque" not in insurer[2025]

    def test_metriques_industrielles_absentes_en_financier_et_inverse(self):
        facts = _facts(
            _flow("ifrs-full:Revenue", 2025, 100.0),
            _flow("ifrs-full:InsuranceRevenue", 2025, 80.0),
            _stock("ifrs-full:Assets", 2025, 500.0),
        )
        industrial = map_facts(facts, CompanyKind.INDUSTRIAL, "other", "EUR")
        assert "Chiffre d'affaires" in industrial[2025]
        assert "Total de l'actif" not in industrial[2025]
        financial = map_facts(facts, CompanyKind.FINANCIAL, "bank", "EUR")
        assert financial[2025]["Revenus"] == 100.0
        assert "Chiffre d'affaires" not in financial[2025]

    def test_metriques_jamais_mappees(self):
        facts = _facts(
            _flow("ifrs-full:Revenue", 2025, 100.0),
            _flow("ifrs-full:EBITDA", 2025, 20.0),
            _flow("ifrs-full:RatioCET1", 2025, 15.0),
        )
        out = map_facts(facts, CompanyKind.INDUSTRIAL, "other", "EUR")
        for metric in out[2025]:
            assert metric not in {"EBITDA", "Ratio CET1", "Ratio Solvabilité II"}
        assert not any(
            name in spec
            for name, spec in config.ESEF_METRIC_MAP.items()
            if name in {"EBITDA", "Ratio CET1", "Ratio Solvabilité II"}
        )


class TestPeriodesEtExercice:
    def test_exercice_decale_annee_de_cloture(self):
        # Clôture fin juin 2025 -> exercice 2025 (comme yfinance).
        facts = _facts(
            (
                "ifrs-full:Revenue",
                "2024-07-01",
                "2025-06-30",
                "iso4217:EUR",
                200.0,
            ),
            (
                "ifrs-full:Revenue",
                "2023-07-01",
                "2024-06-30",
                "iso4217:EUR",
                180.0,
            ),
            (
                "ifrs-full:EquityAttributableToOwnersOfParent",
                None,
                "2025-06-30",
                "iso4217:EUR",
                500.0,
            ),
        )
        out = map_facts(facts, CompanyKind.INDUSTRIAL, "other", "EUR")
        assert set(out) == {2024, 2025}
        assert out[2025]["Chiffre d'affaires"] == 200.0
        assert out[2025]["Capitaux propres"] == 500.0

    def test_flux_trimestriel_et_stock_hors_cloture_ignores(self):
        facts = _facts(
            _flow("ifrs-full:Revenue", 2025, 100.0),
            ("ifrs-full:Revenue", "2025-10-01", "2025-12-31", "iso4217:EUR", 30.0),
            (
                "ifrs-full:EquityAttributableToOwnersOfParent",
                None,
                "2025-09-30",
                "iso4217:EUR",
                999.0,
            ),
        )
        out = map_facts(facts, CompanyKind.INDUSTRIAL, "other", "EUR")
        assert out[2025]["Chiffre d'affaires"] == 100.0
        assert "Capitaux propres" not in out[2025]


class TestUnitesEtDevise:
    def test_unites_eps_et_actions(self):
        facts = _facts(
            _flow(
                "ifrs-full:DilutedEarningsLossPerShare", 2025, 2.5, unit="iso4217:EUR/xbrli:shares"
            ),
            _stock("ifrs-full:NumberOfSharesOutstanding", 2025, 1_000.0, unit="xbrli:shares"),
            # Mauvaises unités : ignorées, jamais converties.
            _flow("ifrs-full:DilutedEarningsLossPerShare", 2024, 9.9, unit="xbrli:shares"),
            _stock("ifrs-full:NumberOfSharesOutstanding", 2024, 9.9, unit="iso4217:EUR"),
        )
        out = map_facts(facts, CompanyKind.FINANCIAL, "bank", "EUR")
        assert out[2025]["BNPA dilué"] == 2.5
        assert out[2025]["Actions en circulation"] == 1000.0
        assert "BNPA dilué" not in out.get(2024, {})
        assert "Actions en circulation" not in out.get(2024, {})

    def test_devise_differente_aucune_valeur_et_avertissement(self, caplog):
        facts = _facts(
            _flow("ifrs-full:Revenue", 2025, 100.0),
            _stock("ifrs-full:EquityAttributableToOwnersOfParent", 2025, 500.0),
        )
        with caplog.at_level(logging.WARNING):
            out = map_facts(facts, CompanyKind.INDUSTRIAL, "other", "USD")
        assert out == {}
        assert any("devise" in record.message.lower() for record in caplog.records)

    def test_devise_attendue_choisie_parmi_faits_multi_devises(self):
        facts = _facts(
            _flow("ifrs-full:Revenue", 2025, 100.0),
            _flow("ifrs-full:Revenue", 2025, 1.0, unit="iso4217:KRW"),
        )
        out = map_facts(facts, CompanyKind.INDUSTRIAL, "other", "EUR")
        assert out[2025]["Chiffre d'affaires"] == 100.0

    def test_aucun_fait_renvoie_vide(self):
        assert map_facts({}, CompanyKind.INDUSTRIAL, "other", "EUR") == {}


def test_implausible_per_share_fact_is_dropped():
    # BPA Crédit Agricole 2020 balisé avec l'échelle des millions (804 000 €).
    facts = {
        (
            "ifrs-full:DilutedEarningsLossPerShare",
            "2020-01-01",
            "2020-12-31",
            "iso4217:EUR/xbrli:shares",
        ): 804_000.0,
        (
            "ifrs-full:DilutedEarningsLossPerShare",
            "2021-01-01",
            "2021-12-31",
            "iso4217:EUR/xbrli:shares",
        ): 1.836,
        ("ifrs-full:Revenue", "2020-01-01", "2020-12-31", "iso4217:EUR"): 1_000.0,
        ("ifrs-full:Revenue", "2021-01-01", "2021-12-31", "iso4217:EUR"): 1_100.0,
    }
    out = map_facts(facts, CompanyKind.INDUSTRIAL, "other", "EUR")
    assert "BNPA dilué" not in out.get(2020, {})
    assert out[2021]["BNPA dilué"] == 1.836
