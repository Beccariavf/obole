"""Profil des entreprises financières (#49 4.5) — fonctions pures.

Le schéma financier est commun aux banques et aux assureurs, mais leurs
métriques métier diffèrent (coefficient d'exploitation et coût du risque pour
une banque ; croissance de la CSM pour un assureur). Le profil est déduit de
l'industrie yfinance via la table unique `config.FINANCIAL_PROFILES`.
"""

from __future__ import annotations

from obole import config


def financial_profile(industry: str | None) -> str:
    """Profil d'une financière : `bank`, `insurer` ou `other` (défaut).

    Recherche exacte d'abord (casse/espaces normalisés), puis par préfixe : les
    industries yfinance déclinent les grandes familles (« Banks - Regional »,
    « Insurance - Life »…). Toute industrie inconnue ou absente reste `other`.
    """
    if not industry:
        return config.FINANCIAL_PROFILE_DEFAULT
    key = " ".join(str(industry).split()).casefold()
    for name, profile in config.FINANCIAL_PROFILES.items():
        if key == " ".join(name.split()).casefold():
            return profile
    for name, profile in config.FINANCIAL_PROFILES.items():
        if key.startswith(" ".join(name.split()).casefold()):
            return profile
    return config.FINANCIAL_PROFILE_DEFAULT
