"""Payload de `/api/meta` — la grille de seuils, partagée API ↔ MCP (#45).

Extrait de `api/app.get_meta` pour que la route REST et l'outil MCP
`get_method_reference` lisent **exactement la même** grille, sans dupliquer un
seuil : `config.py` reste la source unique, ce module ne fait que l'assembler.

La structure est **prête pour JSON** (les tuples deviennent des listes) : le
payload de la route et `meta_payload()` se comparent alors à l'identique, ce qui
rend le test de non-régression de `/api/meta` littéral.
"""

from __future__ import annotations

from typing import Any

from obole import config
from obole.data import cache


def _jsonable(value: Any) -> Any:
    """Convertit récursivement tuples et listes en listes (forme JSON)."""
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(item) for item in value]
    return value


def ma_windows() -> dict[str, int]:
    """Fenêtres réglées des moyennes mobiles (courte et longue).

    Les valeurs effectives vivent en base (table `settings`, réglables dans la
    modale Paramètres) ; `cache.get_settings` applique les défauts de
    `config.SETTING_DEFS` pour toute clé absente. L'outil MCP
    `get_method_reference` les expose pour que l'IA sache sur quelles durées la
    tendance est calculée.
    """
    settings = cache.get_settings()
    return {
        "short": settings["trend_ma_short"],
        "long": settings["trend_ma_long"],
    }


def meta_payload() -> dict[str, Any]:
    """Seuils calibrés exposés au front — SOURCE UNIQUE (`config.py`).

    Le front ne redéfinit aucun seuil : il lit ce payload au démarrage
    (`app.js::applyMeta`) et calcule ses labels/couleurs à partir d'ici. Modifier
    un seuil dans `config.py` le propage au front sans toucher au JS. L'outil MCP
    `get_method_reference` en sert un sous-ensemble à l'IA.

    Contenu : listes de labels (`labels`), polarité couleur (`label_polarity`),
    seuils des ratios fondamentaux (`ratio_thresholds`), fenêtres de régression
    non synchronisée (`reg_years_default`/`reg_years_financial`), seuils de
    fiabilité β/ρ (`beta_min_points`/`corr_min_points`), horizons de potentiel,
    **taxonomie des cartes du Quantitatif** (`quant_groups`) et des financières
    par profil (`financial_quant_groups`), **taxonomie de la
    section Dividende** (`dividend_groups`), polarité couleur du dividende
    (`dividend_colors`) et unité d'affichage par métrique (`metric_units`,
    complétée par les unités du dividende).
    """
    return _jsonable(
        {
            "labels": {
                "distance": config.DISTANCE_SIGMA_LABELS,
                "ecart": config.ECART_TYPE_LABELS,
                "perf": config.PERF_LABELS,
                "potential": config.POTENTIAL_LABELS,
                "beta": config.BETA_LABELS,
                "corr": config.CORR_LABELS,
            },
            "label_polarity": config.LABEL_POLARITY,
            "ratio_thresholds": config.RATIO_THRESHOLDS,
            # Seuils et polarités de la synthèse « Résumé », dont les seuils
            # métier des financières (#49) : source unique SUMMARY_COLORS.
            "summary_colors": config.SUMMARY_COLORS,
            "reg_years_default": config.REGRESSION_YEARS_DEFAULT,
            "reg_years_financial": config.REGRESSION_YEARS_FINANCIAL,
            "beta_min_points": config.BETA_MIN_POINTS,
            "corr_min_points": config.CORR_MIN_POINTS,
            "potential_horizons": list(config.POTENTIAL_HORIZONS),
            # Table « monde de Markovitz » (#33) : fenêtres du sélecteur, seule
            # constante serveur d'un calcul entièrement client.
            "markowitz": {
                "table_windows": list(config.MARKOWITZ_TABLE_WINDOWS),
            },
            # Section « Risque & dynamique » (#33) : fenêtres, centile d'anomalie et
            # benchmark sont lus par le front. Aucun seuil littéral dans risk.js.
            "risk": {
                "vol_window": config.RISK_VOL_WINDOW,
                "vol_anomaly_pctile": config.RISK_VOL_ANOMALY_PCTILE,
                "vol_min_points": config.RISK_VOL_MIN_POINTS,
                "mom_lookback": config.RISK_MOM_LOOKBACK,
                "mom_skip": config.RISK_MOM_SKIP,
                "benchmark": config.RISK_BENCHMARK,
                "default_years": config.RISK_DEFAULT_YEARS,
            },
            # Performance comparée des indices d'une catégorie (#53) : puces,
            # période par défaut, horizons, seuils d'intensité, plafond de points
            # et benchmark — aucune constante en dur dans index-perf.js.
            "index_perf": {
                "presets": list(config.INDEX_PERF_PRESETS),
                "default_period": config.INDEX_PERF_DEFAULT_PERIOD,
                "horizons": config.INDEX_PERF_HORIZONS,
                "levels_pts": list(config.INDEX_PERF_LEVELS_PTS),
                "max_points": config.INDEX_PERF_MAX_POINTS,
                "benchmark": {
                    "ticker": config.INDEX_PERF_BENCHMARK,
                    "label": config.INDEX_PERF_BENCHMARK_LABEL,
                },
            },
            "quant_groups": config.QUANT_GROUPS,
            "financial_quant_groups": config.FINANCIAL_QUANT_GROUPS,
            "dividend_groups": config.DIVIDEND_GROUPS,
            # Page Dividende du PORTEFEUILLE (#17.5) : taxonomie des tuiles KPI,
            # polarité couleur et unités — même source unique que le reste.
            "portfolio_dividend_groups": config.PORTFOLIO_DIVIDEND_GROUPS,
            "portfolio_dividend_polarity": config.PORTFOLIO_DIVIDEND_POLARITY,
            "portfolio_dividend_units": config.PORTFOLIO_DIVIDEND_METRIC_UNITS,
            # Échelle visuelle de la micro-barre « Écart » (points de %) : le front ne
            # code pas cette amplitude en dur, il lit `config.py`.
            "portfolio_dividend_gap_scale_pp": config.PORTFOLIO_DIVIDEND_GAP_SCALE_PP,
            # Stats agrégées de la Performance (#17.4) : taxonomie (ordre, libellés,
            # unités, sens) rendue par le front, source unique `config.py`.
            "portfolio_stat_groups": config.PORTFOLIO_STAT_GROUPS,
            "portfolio_months": config.PORTFOLIO_MONTHS,
            "dividend_colors": config.DIVIDEND_COLORS,
            "dividend_cagr_horizons": list(config.DIVIDEND_CAGR_HORIZONS),
            "dividend_default_window_years": config.DIVIDEND_DEFAULT_WINDOW_YEARS,
            "dividend_min_window_years": config.DIVIDEND_MIN_WINDOW_YEARS,
            # Marques de versement (#52) : le front construit le sélecteur
            # Ordinaire / Acompte / Exceptionnel à partir de cette liste.
            "dividend": {
                "mark_kinds": list(config.DIVIDEND_MARK_KINDS),
            },
            "chart_heights": {
                "hero": config.CHART_HEIGHT_HERO,
                "mini": config.CHART_HEIGHT_MINI,
                "dividend_hero": config.CHART_HEIGHT_DIVIDEND_HERO,
                "valuation_hero": config.CHART_HEIGHT_VALUATION_HERO,
                "portfolio_resume": config.CHART_HEIGHT_PORTFOLIO_RESUME,
                "portfolio_donut": config.CHART_HEIGHT_PORTFOLIO_DONUT,
                "portfolio_drawdown": config.CHART_HEIGHT_PORTFOLIO_DRAWDOWN,
                "portfolio_corr": config.CHART_HEIGHT_PORTFOLIO_CORR,
                "portfolio_corr_test": config.CHART_HEIGHT_PORTFOLIO_CORR_TEST,
                "portfolio_monthly": config.CHART_HEIGHT_PORTFOLIO_MONTHLY,
                "portfolio_contrib": config.CHART_HEIGHT_PORTFOLIO_CONTRIB,
                "portfolio_dividends": config.CHART_HEIGHT_PORTFOLIO_DIVIDENDS,
                "portfolio_div_conc": config.CHART_HEIGHT_PORTFOLIO_DIV_CONC,
                "portfolio_div_conc_row": config.CHART_HEIGHT_PORTFOLIO_DIV_CONC_ROW,
                "portfolio_div_conc_pad": config.CHART_HEIGHT_PORTFOLIO_DIV_CONC_PAD,
                "detail": config.CHART_HEIGHT_DETAIL,
                "risk": config.CHART_HEIGHT_RISK,
            },
            "metric_units": {**config.METRIC_UNITS, **config.DIVIDEND_METRIC_UNITS},
            # Taxonomie des comptes (document financier CSV) : {nom, rôle}. Union des
            # deux schémas (industriel + financier) : le front lit cette liste pour
            # l'aperçu d'import — aucun nom de métrique en dur dans `web/exportcsv.js`.
            "fundamental_metrics": [
                {"name": n, "role": r} for n, r in config.FUNDAMENTAL_METRICS_ALL
            ],
            "valuation_metrics": config.VALUATION_METRICS,
            "valuation_groups": config.VALUATION_GROUPS,
            "valuation_horizon_years": config.VALUATION_HORIZON_YEARS,
            "valuation_target_default": config.VALUATION_TARGET_YIELD_DEFAULT,
            "valuation_periods": list(config.VALUATION_PERIODS),
            "valuation_period_default": config.VALUATION_PERIOD_DEFAULT,
            "valuation_matrix": {
                "rows": config.VALUATION_MATRIX_ROWS,
                "cols": config.VALUATION_MATRIX_COLS,
                "growth_step": config.VALUATION_MATRIX_GROWTH_STEP,
                "multiple_step": config.VALUATION_MATRIX_MULTIPLE_STEP,
            },
            "valuation_color_ratios": list(config.VALUATION_COLOR_RATIOS),
            # Graphe « Prix et valorisation » (#34) : fenêtre, éventail, plafond
            # d'échelle et seuil de statut — aucune valeur littérale dans le JS.
            "valuation_chart": {
                "years": config.VALUATION_CHART_YEARS,
                "fan_growth_span": config.VALUATION_FAN_GROWTH_SPAN,
                "fan_multiple_span": config.VALUATION_FAN_MULTIPLE_SPAN,
                "y_cap": config.VALUATION_CHART_Y_CAP,
                "gap_ratio_limit": config.VALUATION_GAP_RATIO_LIMIT,
            },
            # Bornes des libellés de points de contrôle suivis (#21) : le champ de
            # saisie du front lit `maxlength` ici, jamais une constante en dur.
            "checkpoint_label_max": config.CHECKPOINT_LABEL_MAX,
            # Étiquettes du portefeuille (#17.6) : borne du libellé (miroir de la
            # validation de `data/portfolio`), lue par le `maxlength` du champ.
            "portfolio_tag_max": config.PORTFOLIO_TAG_MAX,
            # Risque du portefeuille (#17.3) : observations minimales par paire
            # (lignes sous ce seuil écartées de la matrice, badge explicite) et seuil
            # au-delà duquel la heatmap masque les annotations (cellules illisibles).
            "portfolio_corr_min_obs": config.PORTFOLIO_CORR_MIN_OBS,
            "portfolio_corr_annotate_max": config.PORTFOLIO_CORR_ANNOTATE_MAX,
            # Watchlist (#25) : tiers fixes, point minimal d'une fenêtre de confiance
            # et plafond de valeurs. Le front n'écrit aucun de ces nombres en dur.
            "watch": {
                "tiers": [dict(t) for t in config.WATCH_TIERS],
                "min_ref_points": config.REGRESSION_MIN_POINTS,
                "max_items": config.WATCHLIST_MAX_ITEMS,
            },
            # Calendrier (#47) : fenêtre d'événements (jours avant / après) — le
            # front ne réécrit aucune de ces bornes en dur.
            "calendar": {
                "past_days": config.CALENDAR_PAST_DAYS,
                "future_days": config.CALENDAR_FUTURE_DAYS,
            },
        }
    )
