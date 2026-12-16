"""Correspondance des faits ESEF vers les métriques canoniques (#50) — pur.

Aucun accès réseau ni base : le module recevoit le dictionnaire de faits fourni
par `data/esef.py` (`{(concept, début, fin, unité): valeur}`) et la
correspondance unique `config.ESEF_METRIC_MAP`. Il ignore les notions de
ticker, de cache et de réseau ; seuls `config.py` et le module feuille
`observability` sont importés.

Règles :
- **Flux** : faits de durée annuelle (~`ESEF_ANNUAL_DURATION_MIN_DAYS` à
  `ESEF_ANNUAL_DURATION_MAX_DAYS` jours) finissant à la clôture de l'exercice.
- **Stocks** : faits instantanés (`period_start` nul) à la clôture.
- **Exercice** : année de la date de clôture (un exercice clos en juin 2025
  vaut 2025, comme yfinance).
- **Expressions** : première alternative dont tous les termes existent ; chaque
  terme est un concept `ifrs-full:Nom` exact ou `*:Nom` (nom local, quel que
  soit le préfixe d'extension), avec un signe `+`/`-`.
- **Unités** : monétaire = une seule devise `iso4217:*` (si elle diffère de la
  devise attendue des comptes yfinance, aucune valeur ESEF n'est utilisée et un
  avertissement est journalisé), BPA = `iso4217:*/xbrli:shares`, actions =
  `xbrli:shares`.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from datetime import date

from obole import config
from obole.models import CompanyKind
from obole.observability import get_logger, safe_label

logger = get_logger(__name__)

FactsMapping = Mapping[tuple[str, str | None, str, str], float]

_CURRENCY_UNIT_RE = re.compile(r"^iso4217:([A-Za-z]{3})$")
_CONCEPT_PART_RE = re.compile(r"^(?:\*|[A-Za-z0-9_.\-]+):[A-Za-z0-9_.\-]+$")


def _parse_date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None


def _parse_expression(expr: str) -> list[tuple[int, str]]:
    """`A + B - C` -> `[(1, "A"), (1, "B"), (-1, "C")]` (opérateurs espacés)."""
    text = expr.strip()
    if not text:
        raise ValueError("Expression ESEF vide")
    sign = 1
    if text.startswith("-"):
        sign = -1
        text = text[1:].strip()
    elif text.startswith("+"):
        text = text[1:].strip()
    if not text:
        raise ValueError(f"Expression ESEF invalide : {expr!r}")
    parts = re.split(r"\s+([+-])\s+", text)
    terms: list[tuple[int, str]] = []
    current_sign = sign
    for index, part in enumerate(parts):
        if index % 2 == 0:
            concept = part.strip()
            if not concept or not _CONCEPT_PART_RE.match(concept):
                raise ValueError(f"Concept ESEF invalide dans {expr!r} : {concept!r}")
            terms.append((current_sign, concept))
        else:
            # Le signe unaire initial ne concerne que le premier terme ; les
            # opérateurs internes portent leur propre signe (+/-).
            current_sign = 1 if part == "+" else -1
    return terms


def _concept_matches(pattern: str, concept: str) -> bool:
    if pattern.startswith("*:"):
        local = pattern[2:]
        if ":" in concept:
            return concept.split(":", 1)[1] == local
        return concept == local
    return concept == pattern


def _unit_currency(unit: str) -> str | None:
    match = _CURRENCY_UNIT_RE.match(unit)
    return match.group(1).upper() if match else None


def _select_monetary_unit(facts: FactsMapping, expected: str | None) -> tuple[str | None, bool]:
    """Choisit l'unique unité monétaire `iso4217:*` réellement utilisée.

    Seules les unités monétaires simples comptent : les ratios (BPA) et les
    actions ne participent pas à la détection de devise. Une valeur attendue
    (devise des comptes yfinance) est privilégiée ; si elle est absente des
    faits alors que ceux-ci portent une autre devise, renvoie le drapeau
    d'incompatibilité (aucune valeur ESEF ne sera utilisée).
    """
    counts: dict[str, int] = {}
    for _concept, _start, _end, raw_unit in facts:
        unit = str(raw_unit)
        if _unit_currency(unit) is not None and "*" not in unit:
            counts[unit] = counts.get(unit, 0) + 1
    if not counts:
        return None, False
    if expected is not None:
        matching = sorted(unit for unit in counts if _unit_currency(unit) == expected)
        if matching:
            return matching[0], False
        return None, True
    # Sans devise attendue : une seule unité majoritaire, déterministe.
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0], False


def _accepted_unit(unit_type: str, money_unit: str | None) -> str | None:
    if unit_type == "shares":
        return "xbrli:shares"
    if unit_type == "money":
        return money_unit
    if unit_type == "eps":
        return f"{money_unit}/xbrli:shares" if money_unit else None
    return None


def _build_indexes(
    facts: FactsMapping,
) -> tuple[
    dict[str, dict[str, dict[str, float]]],
    dict[str, dict[str, dict[str, float]]],
    list[str],
]:
    """Sépare faits annuels (par clôture) et instantanés, avec contrôle durée.

    Pour un même `(clôture, concept, unité)`, garde le fait dont la durée est la
    plus proche de 365 jours (les comparatifs et exercices décalés restent des
    durées ~12 mois).
    """
    annual: dict[str, dict[str, dict[str, float]]] = {}
    annual_score: dict[tuple[str, str, str], int] = {}
    instant: dict[str, dict[str, dict[str, float]]] = {}
    for (raw_concept, raw_start, raw_end, raw_unit), raw_value in facts.items():
        concept = str(raw_concept)
        unit = str(raw_unit)
        end = _parse_date(raw_end)
        if end is None:
            continue
        end_iso = end.isoformat()
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value):
            continue
        if unit.endswith("/xbrli:shares") and abs(value) > config.ESEF_MAX_PER_SHARE:
            # Erreur de balisage du déposant (échelle appliquée à un montant par
            # action) : écarté pour ne jamais fausser BPA et CAGR.
            logger.warning(
                "ESEF : %s au %s écarté (%s par action, invraisemblable)",
                safe_label(concept),
                end_iso,
                value,
            )
            continue
        if raw_start is None:
            instant.setdefault(end_iso, {}).setdefault(concept, {})[unit] = value
            continue
        start = _parse_date(raw_start)
        if start is None:
            continue
        days = (end - start).days
        if not (
            config.ESEF_ANNUAL_DURATION_MIN_DAYS <= days <= config.ESEF_ANNUAL_DURATION_MAX_DAYS
        ):
            continue
        key = (end_iso, concept, unit)
        score = abs(days - 365)
        if key in annual_score and annual_score[key] <= score:
            continue
        annual_score[key] = score
        annual.setdefault(end_iso, {}).setdefault(concept, {})[unit] = value
    closes = sorted(annual)
    if not closes:
        closes = sorted(instant)
    return annual, instant, closes


def _closes_by_year(closes: list[str]) -> dict[int, str]:
    """Une clôture par exercice : la plus récente de l'année civile."""
    out: dict[int, str] = {}
    for close in closes:
        parsed = _parse_date(close)
        if parsed is None:
            continue
        year = parsed.year
        if year not in out or close > out[year]:
            out[year] = close
    return out


def _resolve_term(
    bucket: dict[str, dict[str, float]],
    pattern: str,
    accepted_unit: str | None,
) -> float | None:
    """Valeur d'un concept dans un exercice, ou None si absent/mauvaise unité."""
    if accepted_unit is None:
        return None
    matches = sorted(concept for concept in bucket if _concept_matches(pattern, concept))
    for concept in matches:
        unit_values = bucket[concept]
        if accepted_unit in unit_values:
            return unit_values[accepted_unit]
    return None


def _evaluate_expression(
    expr: str,
    bucket: dict[str, dict[str, float]],
    accepted_unit: str | None,
) -> float | None:
    total = 0.0
    for sign, pattern in _parse_expression(expr):
        value = _resolve_term(bucket, pattern, accepted_unit)
        if value is None:
            return None
        total += sign * value
    return total


def map_facts(
    facts: FactsMapping,
    kind: CompanyKind | str,
    profile: str | None,
    currency: str | None,
) -> dict[int, dict[str, float]]:
    """Correspondance pure faits ESEF -> `{exercice: {métrique: valeur}}`.

    Args:
        facts: `{(concept, period_start, period_end, unit): valeur}` où
            `period_start` vaut None pour un instant.
        kind: schéma de comptes (`CompanyKind` ou `"industrial"`/`"financial"`).
        profile: profil d'une financière (`"bank"`, `"insurer"`, `"other"`).
        currency: devise des comptes yfinance (ex. `"EUR"`), ou None si inconnue.

    Returns:
        Dictionnaire `{année: {métrique: valeur}}` ; une métrique introuvable
        reste absente (jamais de None ni de zéro inventé). Une seule devise est
        utilisée pour les montants : `currency` (devise attendue) si elle figure
        dans les faits, sinon la devise majoritaire déterministe ; si la devise
        attendue est absente des faits alors que ceux-ci portent une autre devise,
        aucune valeur ESEF n'est utilisée et un avertissement est journalisé.
    """
    if not facts:
        return {}
    kind_value = kind.value if isinstance(kind, CompanyKind) else str(kind)
    expected = currency.strip().upper() if isinstance(currency, str) and currency.strip() else None
    money_unit, currency_mismatch = _select_monetary_unit(facts, expected)
    if currency_mismatch:
        available = sorted(
            {
                _unit_currency(str(unit)) or ""
                for (*_rest, unit) in facts
                if _unit_currency(str(unit)) is not None and "*" not in str(unit)
            }
        )
        logger.warning(
            "ESEF : devise des comptes %s différente de la devise des faits %s — "
            "aucune valeur ESEF utilisée",
            safe_label(expected or "?"),
            safe_label(", ".join(available) or "?"),
        )
        return {}

    annual, instant, closes = _build_indexes(facts)
    if not closes:
        return {}
    closes_by_year = _closes_by_year(closes)

    # Sélection des spécifications applicables (schéma + profil).
    applicable: list[tuple[str, dict[str, object]]] = []
    for metric, raw_spec in config.ESEF_METRIC_MAP.items():
        spec = raw_spec
        schema = spec.get("schema")
        if schema is not None and str(schema) != kind_value:
            continue
        required_profile = spec.get("profile")
        if required_profile is not None and str(required_profile) != (profile or ""):
            continue
        applicable.append((metric, spec))

    results: dict[int, dict[str, float]] = {}
    for year, close in sorted(closes_by_year.items()):
        annual_bucket = annual.get(close, {})
        instant_bucket = instant.get(close, {})
        metrics: dict[str, float] = {}
        derived_specs: list[tuple[str, dict[str, object]]] = []
        for metric, spec in applicable:
            if "derive" in spec:
                derived_specs.append((metric, spec))
                continue
            expressions = spec.get("expressions", ())
            if not isinstance(expressions, tuple | list):
                continue
            period = str(spec.get("period", "flow"))
            bucket = annual_bucket if period == "flow" else instant_bucket
            unit_type = str(spec.get("unit", "money"))
            accepted_unit = _accepted_unit(unit_type, money_unit)
            value: float | None = None
            for raw_expr in expressions:
                candidate = _evaluate_expression(str(raw_expr), bucket, accepted_unit)
                if candidate is not None:
                    value = candidate
                    break
            if value is None:
                continue
            if spec.get("absolute") is True:
                value = abs(value)
            metrics[metric] = value
        # Postes dérivés d'une seule devise, calculés après les postes directs.
        for metric, spec in derived_specs:
            raw_derive = spec.get("derive")
            if not isinstance(raw_derive, tuple) or len(raw_derive) != 2:
                continue
            left, right = str(raw_derive[0]), str(raw_derive[1])
            if left in metrics and right in metrics:
                metrics[metric] = metrics[left] - metrics[right]
        if metrics:
            results[year] = metrics
    return results
