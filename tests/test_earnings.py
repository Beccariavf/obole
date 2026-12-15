"""Résultats d'entreprise (#46) — persistance, services et routes REST.

Sans réseau : l'analyse est simulée (identité factice) et le cache est isolé sur
une base temporaire (`config.CACHE_DB`), comme `tests/test_thesis.py`.

Couvre les critères de la fiche §5 : migration (cf. `test_schema_migration.py`),
sauvegarde/restauration, refus d'une période/contenu/source invalide, upsert par
période, coexistence de deux périodes, consigne servie par la route.
"""

from __future__ import annotations

import json
import tempfile
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from obole import config
from obole.data import backup, cache, yahoo
from obole.data import earnings as earnings_data
from obole.services import earnings as earnings_service
from obole.services.earnings import EarningsNotFound

PAYLOAD = {
    "identity": {
        "ticker": "RI.PA",
        "name": "Pernod Ricard",
        "isin": "FR0000120693",
        "website": "https://www.pernod-ricard.com",
        "sector": "Consumer Defensive",
        "industry": "Beverages - Wineries & Distilleries",
        "kind": "industrial",
    },
    "profile": {"next_earnings": "2027-02-15", "next_earnings_estimated": False},
}

SOURCES = [
    {
        "type": "communique",
        "title": "Communiqué annuel 2025",
        "url": "https://www.pernod-ricard.com/fr/investisseurs/communique-2025",
        "date": "2025-08-28",
    },
    {
        "type": "presentation",
        "title": "Présentation FY25",
        "url": "https://www.pernod-ricard.com/fr/investisseurs/presentation-fy25",
        "date": "2025-08-28",
    },
]


@pytest.fixture(autouse=True)
def _isolated_db():
    """Isole le cache sur une base temporaire (évite de toucher cache.sqlite)."""
    _orig = config.CACHE_DB
    config.CACHE_DB = tempfile.mktemp(suffix=".sqlite")
    yield
    config.CACHE_DB = _orig


@pytest.fixture
def client():
    from obole.api.app import app

    return TestClient(app)


def _patch_analysis():
    """Analyse simulée : identité + profil factices, aucune lecture réseau."""
    return (
        patch(
            "obole.services.earnings.analysis_service.analyze_ticker", return_value=(object(), None)
        ),
        patch("obole.services.earnings.serialize.analysis_to_dict", return_value=PAYLOAD),
    )


def _save(period="FY 2025", **overrides):
    args = {
        "ticker": "RI.PA",
        "period": period,
        "published_on": "2025-08-28",
        "content": "## Ce qui a changé\n\nMarge en hausse.",
        "sources": SOURCES,
    }
    args.update(overrides)
    return earnings_data.save_earnings_report(**args)


# --- Validation de la période -------------------------------------------------


class TestPeriod:
    def test_normalisation(self):
        assert earnings_data.normalize_period("  fy 2025 ") == "FY 2025"
        assert earnings_data.normalize_period("h1   2026") == "H1 2026"

    @pytest.mark.parametrize(
        "period",
        ["2025", "FY25", "S1 2025", "FY 25", "T1 2025", "", "   ", None, 42],
    )
    def test_invalide_refusee(self, period):
        with pytest.raises(ValueError):
            earnings_data.normalize_period(period)

    def test_toutes_les_formes_admises(self):
        for period in ("FY 2025", "H1 2026", "H2 2025", "Q1 2026", "Q2 2026", "Q3 2025", "Q4 2025"):
            assert earnings_data.normalize_period(period) == period


# --- Validation du contenu et des sources -------------------------------------


class TestContentAndSources:
    def test_contenu_vide_refuse(self):
        with pytest.raises(ValueError, match="vide"):
            _save(content="   \n ")

    def test_contenu_non_texte_refuse(self):
        with pytest.raises(ValueError, match="markdown"):
            _save(content=42)

    def test_contenu_trop_volumineux_refuse(self):
        with pytest.raises(ValueError, match="volumineux"):
            _save(content="a" * (config.EARNINGS_CONTENT_MAX + 1))

    def test_sources_vides_refusees(self):
        with pytest.raises(ValueError, match="au moins une source"):
            _save(sources=[])

    def test_sources_non_liste_refusees(self):
        with pytest.raises(ValueError, match="au moins une source"):
            _save(sources={"type": "communique"})

    def test_trop_de_sources_refusees(self):
        with pytest.raises(ValueError, match="Trop de sources"):
            _save(sources=SOURCES * (config.EARNINGS_MAX_SOURCES + 1))

    def test_type_inconnu_refuse(self):
        with pytest.raises(ValueError, match="type invalide"):
            _save(sources=[{**SOURCES[0], "type": "blog"}])

    def test_titre_vide_refuse(self):
        with pytest.raises(ValueError, match="titre"):
            _save(sources=[{**SOURCES[0], "title": "  "}])

    @pytest.mark.parametrize(
        "url",
        ["file:///etc/passwd", "javascript:alert(1)", "www.pernod-ricard.com", "", None, 42],
    )
    def test_url_non_http_refusee(self, url):
        with pytest.raises(ValueError, match="URL"):
            _save(sources=[{**SOURCES[0], "url": url}])

    def test_date_de_source_invalide_refusee(self):
        with pytest.raises(ValueError, match="date"):
            _save(sources=[{**SOURCES[0], "date": "2025-02-31"}])

    def test_date_de_publication_invalide_refusee(self):
        with pytest.raises(ValueError, match="Date de publication"):
            _save(published_on="28/08/2025")

    def test_cles_inconnues_ignorees(self):
        report = _save(sources=[{**SOURCES[0], "html": "<b>x</b>"}])
        got = earnings_data.get_earnings_report("RI.PA", "FY 2025")
        assert got["id"] == report
        assert set(got["sources"][0]) == {"type", "title", "url", "date"}


# --- Sources de la société ----------------------------------------------------


class TestCompanySources:
    def test_absentes_renvoient_des_champs_none(self):
        assert earnings_data.get_company_sources("ri.pa") == {
            "ticker": "RI.PA",
            "ir_url": None,
            "isin": None,
            "lei": None,
            "updated_at": None,
        }

    def test_aller_retour(self):
        saved = earnings_data.save_company_sources(
            "ri.pa",
            "https://www.pernod-ricard.com/fr/investisseurs",
            "fr0000120693",
            "52990012345678901234",
        )
        assert saved["ir_url"] == "https://www.pernod-ricard.com/fr/investisseurs"
        assert saved["isin"] == "FR0000120693"
        assert saved["lei"] == "52990012345678901234"
        assert saved["updated_at"]

    def test_url_ir_non_http_refusee(self):
        with pytest.raises(ValueError, match="URL"):
            earnings_data.save_company_sources("RI.PA", "ftp://x.fr", None, None)

    def test_isin_invalide_refuse(self):
        with pytest.raises(ValueError, match="ISIN"):
            earnings_data.save_company_sources("RI.PA", None, "FR123", None)

    def test_lei_invalide_refuse(self):
        with pytest.raises(ValueError, match="LEI"):
            earnings_data.save_company_sources("RI.PA", None, None, "ABC")

    def test_champs_vides_normalises_en_none(self):
        saved = earnings_data.save_company_sources("RI.PA", "  ", "", "   ")
        assert saved["ir_url"] is None
        assert saved["isin"] is None
        assert saved["lei"] is None


# --- Fiches : upsert, coexistence, tri ----------------------------------------


class TestReports:
    def test_upsert_remplace_la_meme_periode(self):
        first = _save()
        second = _save(content="## Ce qui a changé\n\nVersion corrigée.")
        assert first == second
        reports = earnings_data.list_earnings_reports("RI.PA")
        assert len(reports) == 1
        assert "Version corrigée" in reports[0]["content"]

    def test_deux_periodes_coexistent(self):
        _save("FY 2025", published_on="2025-08-28")
        _save("H1 2026", published_on="2026-02-12")
        periods = [r["period"] for r in earnings_data.list_earnings_reports("RI.PA")]
        assert periods == ["H1 2026", "FY 2025"]

    def test_tri_par_date_de_publication_decroissante(self):
        _save("Q1 2025", published_on="2025-04-30")
        _save("Q3 2025", published_on="2025-10-29")
        _save("Q2 2025", published_on="2025-07-30")
        dates = [r["published_on"] for r in earnings_data.list_earnings_reports("RI.PA")]
        assert dates == ["2025-10-29", "2025-07-30", "2025-04-30"]

    def test_liste_sans_contenu(self):
        _save()
        row = earnings_data.list_earnings_reports("RI.PA", include_content=False)[0]
        assert "content" not in row
        assert row["sources"] == SOURCES

    def test_absente_leve_erreur_typee(self):
        with pytest.raises(EarningsNotFound):
            earnings_service.get_earnings_report("RI.PA", "FY 2025")
        with pytest.raises(EarningsNotFound):
            earnings_service.delete_earnings_report("RI.PA", "FY 2025")

    def test_suppression(self):
        _save()
        assert earnings_service.delete_earnings_report("ri.pa", "fy 2025") == {
            "status": "deleted",
            "ticker": "RI.PA",
            "period": "FY 2025",
        }
        assert earnings_data.list_earnings_reports("RI.PA") == []

    def test_ticker_vide_refuse(self):
        with pytest.raises(ValueError, match="vide"):
            earnings_data.list_earnings_reports("  ")
        with pytest.raises(ValueError, match="Ticker"):
            earnings_data.get_company_sources(None)


# --- Consigne -----------------------------------------------------------------


class TestPrompt:
    def test_contient_societe_identifiants_et_gabarit(self):
        earnings_data.save_company_sources(
            "RI.PA",
            "https://www.pernod-ricard.com/fr/investisseurs",
            None,
            "52990012345678901234",
        )
        _save()
        p1, p2 = _patch_analysis()
        with p1, p2:
            prompt = earnings_service.build_prompt("ri.pa")
        for expected in (
            "Pernod Ricard",
            "RI.PA",
            "https://www.pernod-ricard.com/fr/investisseurs",
            "FR0000120693",  # ISIN de repli : `identity.isin`
            "52990012345678901234",
            "2027-02-15",
            # Rôle : un analyste du secteur, pas un vérificateur de conformité.
            "analyste sell-side spécialiste du secteur Consumer Defensive",
            "Beverages - Wineries & Distilleries",
            # Matériau : transcription d'abord, via le MCP Equibles.
            "XPAR:RI",
            "**GetEarningsCallEvent**",
            "URL « Listen and read »",
            "type transcription",
            "**GetEarningsCallTranscript**",
            "pagine toute la transcription",
            "limit 200",
            "offset",
            "**GetEarningsCallQuestions**",
            "**GetGuidance**",
            "**GetEarningsBrief**",
            "recoupement",
            "Repli (MCP absent/sans conférence)",
            "transcription collée par l'utilisateur",
            "Transcription auto de repli",
            "note méthodologique",
            "Synthèse exécutive",
            "Chiffres clés",
            "Analyse par pôle",
            "Guidance et stratégie",
            "Points de vigilance",
            # Bloc métier d'une industrielle (pas celui d'une banque).
            "free cash flow",
            "n'invente aucun chiffre",
            "`save_earnings_report`",
            "n'appelle pas `save_earnings_report`",
            "site relations investisseurs",
        ):
            assert expected in prompt, expected
        assert "CET1" not in prompt
        # Plus de grille de conformité : ni verdict triple ni « non mesurable ».
        assert "non mesurable" not in prompt
        # La dernière fiche est citée par sa période et son extrait, et ouvre la
        # rubrique « Ce qui a changé ».
        assert "FY 2025" in prompt
        assert "Marge en hausse" in prompt
        assert "Ce qui a changé depuis FY 2025" in prompt
        # Le réenregistrement d'une même période ne se compare pas à lui-même.
        assert "ne te compare pas à elle-même" in prompt
        # Equibles « Brief » n'est qu'un recoupement, jamais une source de chiffre.
        assert prompt.index("**GetEarningsBrief**") < prompt.index(
            "recoupement, jamais source de chiffre"
        )
        # Ordre du matériau : transcription, puis communiqué, puis vérification.
        assert prompt.index("1. **Transcription") < prompt.index("2. **Communiqué")
        assert prompt.index("2. **Communiqué") < prompt.index("3. Dépôt réglementé")

    def test_banque_recoit_les_blocs_du_secteur_financier(self):
        payload = {**PAYLOAD, "identity": {**PAYLOAD["identity"], "kind": "financial"}}
        with (
            patch(
                "obole.services.earnings.analysis_service.analyze_ticker",
                return_value=(object(), None),
            ),
            patch("obole.services.earnings.serialize.analysis_to_dict", return_value=payload),
        ):
            prompt = earnings_service.build_prompt("RI.PA")
        assert "secteur financier" in prompt
        assert "CET1" in prompt
        assert "free cash flow" not in prompt

    def test_sans_fiche_pas_de_rubrique_changements(self):
        p1, p2 = _patch_analysis()
        with p1, p2:
            prompt = earnings_service.build_prompt("RI.PA")
        assert "Ce qui a changé depuis" not in prompt

    @pytest.mark.parametrize(
        ("ticker", "expected"),
        [
            ("RI.PA", "XPAR:RI"),
            ("MC.PA", "XPAR:MC"),
            ("ASML.AS", "XAMS:ASML"),
            ("AAPL", "AAPL"),
            ("FOO.XX", None),
        ],
    )
    def test_symbole_equibles(self, ticker, expected):
        assert earnings_service._equibles_symbol(ticker) == expected

    def test_tous_les_suffixes_de_la_table_mic(self):
        for suffix, mic in config.EQUIBLES_MIC_BY_SUFFIX.items():
            assert earnings_service._equibles_symbol(f"ABC.{suffix}") == f"{mic}:ABC"

    def test_gabarit_ne_s_alourdit_pas(self):
        # Longueur du gabarit avant #46.1 : la consigne doit rester aussi courte.
        assert len(earnings_service.PROMPT_TEMPLATE) <= 2934

    def test_suffixe_inconnu_renvoie_vers_searchlistings(self):
        p1, p2 = _patch_analysis()
        with p1, p2:
            prompt = earnings_service.build_prompt("FOO.XX")
        assert "symbole à retrouver dans Equibles (**SearchListings**)" in prompt

    def test_repli_page_equibles_conserve_paris(self):
        p1, p2 = _patch_analysis()
        with p1, p2:
            prompt = earnings_service.build_prompt("RI.PA")
        assert "https://equibles.com/stocks/xpar/ri/earnings-calls" in prompt
        assert earnings_service._equibles_page("RI.PA") == (
            "https://equibles.com/stocks/xpar/ri/earnings-calls"
        )
        assert earnings_service._equibles_page("ASML.AS") == (
            "https://equibles.com/stocks/xams/asml/earnings-calls"
        )
        assert earnings_service._equibles_page("AAPL") == "equibles.com"
        assert earnings_service._equibles_page("FOO.XX") == "equibles.com"

    def test_sans_site_ir_le_dit(self):
        p1, p2 = _patch_analysis()
        with p1, p2:
            prompt = earnings_service.build_prompt("RI.PA")
        assert "non enregistré" in prompt
        assert "propose-le à" in prompt

    def test_cable_reel_analyse_et_serialisation(self):
        """Sans patcher `serialize` : le vrai câblage identité/profil est exercé.

        Les tests voisins simulent `analysis_to_dict` ; celui-ci ne simule que
        yfinance (prix et identité factices) et laisse `analyze_ticker` +
        `serialize.analysis_to_dict` produire le payload réel. Une rupture de
        câblage (`identity.isin`, `profile.next_earnings`) devient visible.
        """
        from dataclasses import replace

        from tests.test_analysis import _fake_identity, _make_prices

        def _identity_identifiants(ticker: str, last_price: float | None):
            """Identité factice AVEC les deux champs que la consigne doit citer."""
            return replace(
                _fake_identity(ticker, last_price),
                isin="FR0000120693",
                next_earnings="2027-02-15",
            )

        with (
            patch(
                "obole.services.analysis.yahoo.fetch_identity",
                side_effect=_identity_identifiants,
            ),
            patch("obole.services.analysis.yahoo.fetch_fundamentals", return_value=None),
            patch("obole.services.analysis.yahoo.fetch_prices", return_value=_make_prices()),
        ):
            prompt = earnings_service.build_prompt("fake")
        assert "Fake Corp" in prompt
        assert "FAKE" in prompt
        # Le câblage réel des deux champs est prouvé, pas seulement la forme.
        assert "FR0000120693" in prompt
        assert "2027-02-15" in prompt

    def test_sans_fiche_le_dit(self):
        p1, p2 = _patch_analysis()
        with p1, p2:
            prompt = earnings_service.build_prompt("RI.PA")
        assert "Aucune fiche enregistrée" in prompt

    def test_ticker_inconnu_propage(self):
        with patch(
            "obole.services.earnings.analysis_service.analyze_ticker",
            side_effect=yahoo.TickerNotFound(),
        ):
            with pytest.raises(yahoo.TickerNotFound):
                earnings_service.build_prompt("NOPE")


# --- Routes REST --------------------------------------------------------------


class TestEarningsApi:
    def test_sources_get_put(self, client):
        got = client.get("/api/earnings/ri.pa/sources")
        assert got.status_code == 200
        assert got.json()["ticker"] == "RI.PA"
        assert got.json()["ir_url"] is None

        put = client.put(
            "/api/earnings/RI.PA/sources",
            json={"ir_url": "https://x.fr/ir", "isin": "FR0000120693", "lei": ""},
        )
        assert put.status_code == 200
        assert put.json()["ir_url"] == "https://x.fr/ir"
        assert put.json()["isin"] == "FR0000120693"
        assert put.json()["lei"] is None

    def test_sources_invalides_422(self, client):
        assert (
            client.put("/api/earnings/RI.PA/sources", json={"ir_url": "ftp://x"}).status_code == 422
        )

    def test_liste_vide(self, client):
        assert client.get("/api/earnings/RI.PA").json() == []

    def test_put_then_get_avec_contenu(self, client):
        body = {
            "published_on": "2025-08-28",
            "content": "## Ce qui a changé\n\nMarge en hausse.",
            "sources": SOURCES,
        }
        put = client.put("/api/earnings/RI.PA/FY%202025", json=body)
        assert put.status_code == 200
        assert put.json()["period"] == "FY 2025"

        rows = client.get("/api/earnings/RI.PA").json()
        assert len(rows) == 1
        assert rows[0]["content"] == body["content"]
        assert rows[0]["sources"] == SOURCES

    def test_put_invalide_422(self, client):
        body = {"published_on": "2025-08-28", "content": "x", "sources": []}
        assert client.put("/api/earnings/RI.PA/FY%202025", json=body).status_code == 422
        assert client.put("/api/earnings/RI.PA/2025", json=body).status_code == 422

    def test_delete_then_404(self, client):
        body = {"published_on": "2025-08-28", "content": "x", "sources": SOURCES}
        client.put("/api/earnings/RI.PA/FY%202025", json=body)
        assert client.delete("/api/earnings/RI.PA/FY%202025").json()["status"] == "deleted"
        assert client.delete("/api/earnings/RI.PA/FY%202025").status_code == 404

    def test_prompt_renvoie_le_texte_du_service(self, client):
        p1, p2 = _patch_analysis()
        with p1, p2:
            resp = client.get("/api/earnings/RI.PA/prompt")
        assert resp.status_code == 200
        assert resp.json()["prompt"].startswith("Tu es analyste sell-side spécialiste")

    def test_prompt_ticker_inconnu_404(self, client):
        with patch(
            "obole.services.earnings.analysis_service.analyze_ticker",
            side_effect=yahoo.TickerNotFound(),
        ):
            assert client.get("/api/earnings/NOPE/prompt").status_code == 404

    def test_prompt_ticker_vide_422(self, client):
        """Un ticker blanc est refusé par la validation du service (422)."""
        assert client.get("/api/earnings/%20/prompt").status_code == 422


# --- Sauvegarde (#03) ---------------------------------------------------------


class TestEarningsBackup:
    def test_sources_et_fiches_dans_archive(self):
        earnings_data.save_company_sources("RI.PA", "https://x.fr/ir", None, None)
        _save()
        arch = backup.build_archive()
        assert arch["schema_version"] == 10
        assert arch["tables"]["company_sources"][0]["ticker"] == "RI.PA"
        assert arch["tables"]["earnings_reports"][0]["period"] == "FY 2025"

    def test_restauration_roundtrip(self):
        earnings_data.save_company_sources("RI.PA", "https://x.fr/ir", None, None)
        _save()
        archive = backup.build_archive()

        with cache.connect() as conn:
            conn.execute("DELETE FROM company_sources")
            conn.execute("DELETE FROM earnings_reports")
            conn.commit()
        assert earnings_data.list_earnings_reports("RI.PA") == []

        backup.restore_archive(archive["tables"])
        assert earnings_data.get_company_sources("RI.PA")["ir_url"] == "https://x.fr/ir"
        assert earnings_data.list_earnings_reports("RI.PA")[0]["sources"] == SOURCES

    def test_archive_v9_sans_les_tables_reste_restaurable(self, client):
        earnings_data.save_company_sources("RI.PA", "https://x.fr/ir", None, None)
        _save()
        archive = backup.build_archive()
        archive["schema_version"] = 9
        del archive["tables"]["company_sources"]
        del archive["tables"]["earnings_reports"]

        resp = client.post(
            "/api/restore",
            files={"file": ("b.json", json.dumps(archive), "application/json")},
        )
        assert resp.status_code == 200, resp.text
        assert earnings_data.list_earnings_reports("RI.PA") == []
        assert earnings_data.get_company_sources("RI.PA")["ir_url"] is None
