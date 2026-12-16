"""Outil MCP `get_method_reference` (#45) — la grille de lecture de la méthode.

L'IA reçoit des libellés (« Très décoté », « Haussière »…) et des nombres, mais
les seuils vivaient jusqu'ici dans `config.py`, exposés seulement au front par
`/api/meta`. Cet outil de **lecture** sert à l'IA le sous-ensemble utile : labels
et polarité, seuils de ratios, fenêtres de régression, horizons de potentiel,
fenêtres de la table Markovitz, fenêtres réglées des moyennes mobiles et un
glossaire court.

Aucun seuil n'est dupliqué : le sous-ensemble vient de
`services.meta.meta_payload` (même source que le front), les fenêtres MM de
`services.meta.ma_windows` (réglages persistés), et le glossaire est un texte du
module, en français. Lecture seule, disponible dans tous les modes.
"""

from __future__ import annotations

from obole import config
from obole.services.meta import ma_windows, meta_payload

# Glossaire des termes de la méthode (une à deux phrases chacun). Les valeurs
# numériques de la doctrine sont interpolées depuis `config.py` : le texte ne
# peut pas dériver d'un seuil réglé ailleurs.
_GLOSSARY: dict[str, str] = {
    "droite d'Obole": (
        "Régression OLS de ln(prix) sur le temps, en années : la pente annualisée "
        "donne la performance de fond et les résidus donnent σ."
    ),
    "distance σ": (
        "Écart vertical du cours à la droite d'Obole, exprimé en écarts-types de "
        "résidus (z) : c'est la valorisation, et un z négatif signifie que le cours "
        "est sous sa tendance."
    ),
    "raw / adjusted": (
        "`raw` est le cours de clôture brut, qui sert la valorisation ; `adjusted` "
        "réinvestit les dividendes et sert la performance passée — ne jamais les "
        "confondre."
    ),
    "potentiel 5 / 10 ans": (
        "Rendement annualisé nécessaire pour rejoindre la droite d'Obole à "
        f"l'horizon de {config.POTENTIAL_HORIZONS[0]} ou {config.POTENTIAL_HORIZONS[-1]} ans."
    ),
    "écart-type": (
        "Volatilité du titre (e^σ − 1), affichée en label : un écart faible est "
        "favorable selon la polarité de la méthode."
    ),
    "tendance": (
        "Sens des moyennes mobiles courte et longue (fenêtres réglables) : "
        "haussière quand la courte est au-dessus de la longue."
    ),
    "qualité": (
        "Score composite 0-100 (croissance, rentabilité, endettement), calculé "
        "serveur uniquement et affiché en label."
    ),
    "marge de sécurité": (
        "Écart entre le prix juste et le cours actuel ; elle ne coïncide pas avec "
        "l'écart à la droite."
    ),
    "prix juste": (
        "Prix cible enregistré par l'utilisateur ; à défaut, prix d'entrée à "
        f"{config.VALUATION_TARGET_YIELD_DEFAULT:g} %/an jusqu'à la droite à "
        f"{config.VALUATION_HORIZON_YEARS} ans, converti en unités du cours brut."
    ),
    "fenêtre de référence": (
        "Fenêtre de confiance persistée par titre qui sert la droite de "
        f"valorisation ; à défaut, {config.REGRESSION_YEARS_DEFAULT} ans "
        f"({config.REGRESSION_YEARS_FINANCIAL} ans pour une financière non synchronisée)."
    ),
    "tier": (
        "Rang fixe 1 à 3 de la watchlist, choisi par l'utilisateur, qui exprime sa " "conviction."
    ),
    "confiance (1 − R²)": (
        "Part de la variance du cours que la droite n'explique pas ; proche de 1, "
        "la droite explique peu et le z est fragile."
    ),
}


def get_method_reference() -> dict:
    """Grille de lecture de la méthode « droite d'Obole » : labels, seuils et glossaire.

    À appeler dès qu'il faut **expliquer** un libellé, une couleur ou un seuil
    (« pourquoi −2,3 σ est “Décotée” ? », « que veut dire “Haussière” ? »), ou
    pour savoir à partir de quelle valeur un label change. Les libellés sont des
    listes `[borne_sup_exclue, label]` : la première borne qui dépasse la valeur
    donne le label, la dernière entrée (`null`) capte le reste.

    Formes exactes :
    - `label_polarity` : `{famille: [sens, seuil]}` — `"lt"` = bon si la valeur
      est sous le seuil, `"ge"` = bon si elle est au-dessus ;
    - `ratio_thresholds` : `{nom du ratio: [seuil, sens]}` — sens `"ge"` = bon
      si ≥ seuil, `"le"` = bon si ≤ seuil ;
    - `summary_colors` : seuils et polarités de la synthèse « Résumé », dont les
      seuils métier des financières (#49) : coefficient d'exploitation, coût du
      risque (pb), CET1, Solvabilité II, ROTE, croissance de la CSM ;
    - `markowitz.table_windows` : fenêtres en années, où `0` désigne
      l'historique complet (`MAX`).

    Returns:
        `{labels, label_polarity, ratio_thresholds, reg_years_default,
        reg_years_financial, potential_horizons, markowitz, ma_windows,
        glossary}`. `labels` couvre distance σ, écart-type, performance,
        potentiel, qualité, β et ρ ; `ma_windows` donne les fenêtres réglées des
        moyennes mobiles (`short`, `long`) ; `glossary` associe chaque terme de
        la méthode à une définition courte, en français.
    """
    meta = meta_payload()
    return {
        "labels": {
            **meta["labels"],
            # `QUALITY_LABELS` reste calculé serveur uniquement : absent de
            # `/api/meta`, il est lu directement ici pour que l'IA puisse
            # expliquer le label de qualité.
            "quality": [list(entry) for entry in config.QUALITY_LABELS],
        },
        "label_polarity": meta["label_polarity"],
        "ratio_thresholds": meta["ratio_thresholds"],
        "summary_colors": meta["summary_colors"],
        "reg_years_default": meta["reg_years_default"],
        "reg_years_financial": meta["reg_years_financial"],
        "potential_horizons": meta["potential_horizons"],
        "markowitz": meta["markowitz"],
        "ma_windows": ma_windows(),
        "glossary": dict(_GLOSSARY),
    }


def register(server) -> None:
    """Enregistre l'outil de lecture sur le serveur MCP."""
    server.tool()(get_method_reference)
