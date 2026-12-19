"""Cas d'usage « indices personnalisés » : CRUD + analyse d'un panier.

Couche `services/` : elle assemble `data/` (persistance des définitions) et
`engine/` (séries chaînées) sans dupliquer la logique. C'est le point d'entrée
**partagé API ↔ MCP** du domaine indices : `api/app.py` et la couche `mcp/`
consomment les mêmes fonctions, donc la même validation (le MCP ne peut pas
importer `api/`).

Les erreurs sont **typées** pour que chaque transport les traduise dans son
vocabulaire (`api/` : HTTP 404/422 ; `mcp/` : erreur d'outil) :

- `IndexNotFound` -> ressource absente (indice, catégorie, ticker) -> 404 ;
- `ValueError` -> entrée invalide (nom vide, < 2 membres…) -> 422.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from obole import config
from obole.data import cache, indices, yahoo
from obole.engine import basket as basket_mod
from obole.engine import index_perf as index_perf_engine
from obole.engine import ratio as ratio_mod

if TYPE_CHECKING:
    from obole.models import BasketAnalysis


class IndexNotFound(Exception):
    """Ressource d'indice absente (indice, catégorie ou ticker membre)."""


def list_indices() -> list[dict]:
    """Catégories + indices personnalisés (définitions, aucun calcul)."""
    return indices.list_indices()


def get_index(index_id: int) -> dict:
    """Définition d'un indice (avec sa catégorie). Lève IndexNotFound si absent."""
    definition = indices.get_index(index_id)
    if definition is None:
        raise IndexNotFound(f"Indice inconnu : {index_id}")
    return definition


def flat_definitions() -> list[dict]:
    """Définitions aplaties (indice -> {id, name, tickers, category_id})."""
    out: list[dict] = []
    for cat in indices.list_indices():
        for ix in cat["indices"]:
            ix = dict(ix)
            ix["category_id"] = cat["id"]
            out.append(ix)
    return out


def create_category(name: object) -> int:
    """Crée une catégorie. Lève ValueError si le nom est vide ou déjà pris.

    `name` est **hostile par défaut** (vient de l'IA ou d'un corps HTTP libre) :
    on exige une chaîne avant de la confier à `data/`, qui rejette déjà le vide
    et les doublons (`ValueError`).
    """
    if not isinstance(name, str):
        raise ValueError("Nom de catégorie requis")
    return indices.create_category(name)


def delete_category(category_id: object) -> None:
    """Supprime une catégorie et ses indices. Lève IndexNotFound si inconnue."""
    cid = _as_int(category_id, "category_id")
    if not cache.category_exists(cid):
        raise IndexNotFound(f"Catégorie inconnue : {cid}")
    indices.delete_category(cid)


def create_index(category_id: object, name: object, tickers: object) -> int:
    """Crée un indice. Lève ValueError si invalide (nom, membres, catégorie)."""
    cid = _as_int(category_id, "category_id")
    if not isinstance(name, str):
        raise ValueError("Nom d'indice requis")
    return indices.create_index(cid, name, _as_tickers(tickers))


def update_index(index_id: object, category_id: object, name: object, tickers: object) -> None:
    """Remplace la définition complète d'un indice. Lève IndexNotFound/ValueError."""
    iid = _as_int(index_id, "index_id")
    cid = _as_int(category_id, "category_id")
    if not isinstance(name, str):
        raise ValueError("Nom d'indice requis")
    if indices.get_index(iid) is None:
        raise IndexNotFound(f"Indice inconnu : {iid}")
    # `data/` valide les membres et l'existence de la catégorie (ValueError -> 422).
    indices.update_index(iid, cid, name, _as_tickers(tickers))


def delete_index(index_id: object) -> None:
    """Supprime un indice. Lève IndexNotFound si inconnu."""
    iid = _as_int(index_id, "index_id")
    if indices.get_index(iid) is None:
        raise IndexNotFound(f"Indice inconnu : {iid}")
    indices.delete_index(iid)


def normalize_tickers(tickers: object) -> list[str]:
    """Normalise une liste de tickers (casse, espaces, doublons), sans minimum.

    Règle **unique** de `data/indices.normalize_tickers`, exposée aux transports
    qui doivent comparer des membres avant de réécrire la définition (#44).
    Lève `ValueError` si l'entrée n'est pas une liste de chaînes.
    """
    return indices.normalize_tickers(_as_tickers(tickers))


def purge_index_series(index_id: int) -> None:
    """Purge UNIQUEMENT la série chaînée cachée d'un indice (pas ses membres).

    Utilisé par le refresh du résumé : la boucle appelante dédoublonne elle-même
    les membres partagés par plusieurs indices (un seul appel réseau par ticker).
    """
    indices.refresh_index(index_id)


def refresh_index(index_id: int) -> dict:
    """Refresh d'un indice : purge les prix de ses membres ET sa série cachée.

    Lève IndexNotFound si l'indice est inconnu. Renvoie `{"index_id": int}` :
    la forme de la réponse (statut, statut HTTP…) appartient au transport, qui
    l'enrichit.
    """
    definition = get_index(index_id)
    indices.refresh_index(index_id)
    for ticker in definition["tickers"]:
        yahoo.refresh(ticker)
    return {"index_id": index_id}


def analyze_index(index_id: int) -> tuple[BasketAnalysis, pd.Series]:
    """Analyse complète d'un indice (définition + prix membres + panier chaîné).

    Lève IndexNotFound si l'indice est inconnu. Les erreurs de données (membre
    introuvable, panier trop court) remontent en `yahoo.TickerNotFound` /
    `ValueError`, comme les autres cas d'usage d'analyse.

    Import paresseux de `services.analysis` : `analysis` ne dépend pas de ce
    module, mais on évite un import croisé à l'initialisation.
    """
    from obole.services import analysis

    definition = get_index(index_id)
    return analysis.analyze_index(index_id, definition)


def category_performance(category_id: object) -> dict:
    """Performance comparée des indices d'une catégorie face au CAC 40 (#53).

    Séries de panier (total-return, mêmes clés cachées que `summarize_index`),
    benchmark tronqué à la fenêtre commune, grille alignée puis décimée,
    niveaux base 100 et CAGR 1A/3A/5A calculés sur la pleine résolution.
    Chaque indice en erreur est isolé dans `errors` ; un benchmark indisponible
    laisse `benchmark`/`benchmark_perf` à None avec un warning.
    """
    from obole.services import analysis

    cid = _as_int(category_id, "category_id")
    if not cache.category_exists(cid):
        raise IndexNotFound(f"Catégorie inconnue : {cid}")
    category = next((c for c in indices.list_indices() if c["id"] == cid), None)
    if category is None:
        raise IndexNotFound(f"Catégorie inconnue : {cid}")

    errors: list[dict] = []
    warnings: list[str] = []
    raw_series: dict[int, pd.Series] = {}
    names: dict[int, str] = {}
    for ix in category["indices"]:
        try:
            members = {ticker: yahoo.fetch_prices(ticker) for ticker in ix["tickers"]}
            frame = basket_mod.aligned_frame(
                {ticker: prices.adjusted for ticker, prices in members.items()}
            )
            series = analysis._basket_series(ix["id"], frame)
        except (yahoo.TickerNotFound, ValueError) as exc:
            errors.append({"index_id": ix["id"], "name": ix["name"], "error": str(exc)})
            continue
        raw_series[ix["id"]] = series
        names[ix["id"]] = ix["name"]

    horizons_payload = [{"key": key, "years": years} for key, years in config.INDEX_PERF_HORIZONS]
    payload: dict = {
        "category_id": cid,
        "name": category["name"],
        "start": None,
        "end": None,
        "dates": [],
        "series": [],
        "benchmark": None,
        "horizons": horizons_payload,
        "perf": [],
        "benchmark_perf": None,
        "median": {key: None for key, _ in config.INDEX_PERF_HORIZONS},
        "errors": errors,
        "warnings": warnings,
    }
    if not raw_series:
        return payload

    bench_series: pd.Series | None = None
    bench_ticker = config.INDEX_PERF_BENCHMARK
    bench_label = config.INDEX_PERF_BENCHMARK_LABEL
    try:
        bench_prices = yahoo.fetch_prices(bench_ticker)
        bench_series = ratio_mod._to_calendar_dates(bench_prices.adjusted.dropna())
        if bench_series.empty:
            bench_series = None
    except (yahoo.TickerNotFound, ValueError):
        bench_series = None
    if bench_series is None:
        warnings.append(f"Benchmark {bench_label} indisponible")

    start_ts = index_perf_engine.common_start(raw_series)
    if start_ts is None:
        warnings.append("Historique commun insuffisant")
        return payload
    end_ts = min(pd.Timestamp(s.index[-1]) for s in raw_series.values() if not s.empty)
    if end_ts < start_ts:
        warnings.append("Historique commun insuffisant")
        return payload

    grid_dates: set[pd.Timestamp] = set()
    for s in raw_series.values():
        grid_dates.update(pd.Timestamp(d) for d in s.loc[start_ts:end_ts].index)
    if not grid_dates:
        warnings.append("Historique commun insuffisant")
        return payload
    grid = pd.DatetimeIndex(sorted(grid_dates))

    aligned: dict[int, pd.Series] = {
        iid: _ffill_limited(s.loc[:end_ts], grid, config.INDEX_PERF_FFILL_DAYS)
        for iid, s in raw_series.items()
    }

    bench_aligned: pd.Series | None = None
    if bench_series is not None:
        candidate = _ffill_limited(bench_series.loc[:end_ts], grid, config.INDEX_PERF_FFILL_DAYS)
        if candidate.notna().any():
            bench_aligned = candidate
            first_valid = bench_aligned.first_valid_index()
            last_valid = bench_aligned.last_valid_index()
            if first_valid is not None and pd.Timestamp(first_valid) > grid[0]:
                warnings.append(
                    f"Benchmark {bench_label} plus court que la fenêtre "
                    f"(début {pd.Timestamp(first_valid):%d/%m/%Y})"
                )
            if last_valid is not None and pd.Timestamp(last_valid) < grid[-1]:
                warnings.append(
                    f"Benchmark {bench_label} plus court que la fenêtre "
                    f"(fin {pd.Timestamp(last_valid):%d/%m/%Y})"
                )
        else:
            warnings.append(f"Benchmark {bench_label} indisponible sur la période")

    positions = _keep_positions(len(grid), config.INDEX_PERF_MAX_POINTS)
    selected_dates = grid[positions]
    payload["start"] = start_ts.strftime("%Y-%m-%d")
    payload["end"] = end_ts.strftime("%Y-%m-%d")
    payload["dates"] = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in selected_dates]

    series_payload = []
    for iid, aligned_series in aligned.items():
        base = _first_valid_value(aligned_series)
        series_payload.append(
            {
                "index_id": iid,
                "name": names[iid],
                "values": _levels(aligned_series, base, positions),
            }
        )
    payload["series"] = series_payload

    if bench_aligned is not None:
        bench_base = _first_valid_value(bench_aligned)
        payload["benchmark"] = {
            "ticker": bench_ticker,
            "label": bench_label,
            "values": _levels(bench_aligned, bench_base, positions),
        }

    # Les CAGR d'horizon se mesurent dans la fenêtre COMMUNE [start, end] : un
    # indice plus ancien ne doit pas afficher un chiffre calculé avant le début
    # commun de la catégorie (sinon « — » si l'horizon dépasse l'historique commun).
    windowed = {iid: series.loc[start_ts:end_ts] for iid, series in raw_series.items()}
    raw_cagr: dict[int, dict[str, float | None]] = {}
    for iid, series in windowed.items():
        raw_cagr[iid] = {
            key: index_perf_engine.cagr(series, years, end_ts)
            for key, years in config.INDEX_PERF_HORIZONS
        }

    gaps_by_id: dict[int, dict[str, float | None]] = {iid: {} for iid in raw_series}
    levels_by_id: dict[int, dict[str, int | None]] = {iid: {} for iid in raw_series}
    for key, _years in config.INDEX_PERF_HORIZONS:
        horizon_values = {iid: raw_cagr[iid][key] for iid in raw_series}
        med, gaps = index_perf_engine.median_gaps(horizon_values)
        payload["median"][key] = _round_or_none(med)
        for iid in raw_series:
            gap = gaps[iid]
            gaps_by_id[iid][key] = _round_or_none(gap)
            levels_by_id[iid][key] = (
                index_perf_engine.intensity(gap, config.INDEX_PERF_LEVELS_PTS)
                if gap is not None
                else None
            )

    payload["perf"] = [
        {
            "index_id": iid,
            "name": names[iid],
            "cagr": {
                key: _round_or_none(raw_cagr[iid][key]) for key, _ in config.INDEX_PERF_HORIZONS
            },
            "gap_pts": gaps_by_id[iid],
            "level": levels_by_id[iid],
        }
        for iid in raw_series
    ]
    if bench_series is not None:
        bench_window = bench_series.loc[start_ts:end_ts]
        payload["benchmark_perf"] = {
            key: _round_or_none(index_perf_engine.cagr(bench_window, years, end_ts))
            for key, years in config.INDEX_PERF_HORIZONS
        }
    return payload


def _ffill_limited(series: pd.Series, grid: pd.DatetimeIndex, max_days: int) -> pd.Series:
    """Réindexe `series` sur `grid` en reportant la dernière valeur ≤ `max_days` jours."""
    base = series.dropna().astype(float)
    if base.empty or grid.empty:
        return pd.Series(index=grid, dtype=float)
    union = base.index.union(grid)
    re = base.reindex(union).sort_index()
    values = re.ffill().reindex(grid)
    last_valid = pd.Series(re.index, index=re.index).where(re.notna()).ffill()
    last_on_grid = last_valid.reindex(grid)
    ages = (grid.to_series(index=grid) - pd.to_datetime(last_on_grid)).dt.days
    return values.where(ages <= max_days)


def _keep_positions(length: int, max_points: int) -> list[int]:
    """Indices de lignes décimés, premier et dernier gardés, au plus `max_points`."""
    if length <= 0 or max_points <= 0:
        return []
    if max_points == 1:
        return [length - 1]
    if length <= max_points:
        return list(range(length))
    raw = np.linspace(0, length - 1, num=max_points)
    positions = sorted({int(round(float(x))) for x in raw})
    if positions[0] != 0:
        positions.insert(0, 0)
    if positions[-1] != length - 1:
        positions.append(length - 1)
    return positions


def _first_valid_value(series: pd.Series) -> float | None:
    valid = series.dropna()
    if valid.empty:
        return None
    value = float(valid.iloc[0])
    return value if math.isfinite(value) and value > 0 else None


def _levels(series: pd.Series, base: float | None, positions: list[int]) -> list[float | None]:
    if base is None:
        return [None for _ in positions]
    out: list[float | None] = []
    for pos in positions:
        value = series.iloc[pos]
        if pd.isna(value):
            out.append(None)
            continue
        number = float(value)
        out.append(round(number / base * 100.0, 4) if math.isfinite(number) else None)
    return out


def _round_or_none(value: float | None, digits: int = 4) -> float | None:
    if value is None or not math.isfinite(float(value)):
        return None
    return round(float(value), digits)


def _as_int(value: object, what: str) -> int:
    """Coerce en entier (entrée hostile : `None`, str, float…). ValueError sinon."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{what} requis")
    if isinstance(value, int | str):
        try:
            return int(value)
        except ValueError:
            raise ValueError(f"{what} invalide : {value!r}") from None
    raise ValueError(f"{what} invalide : {value!r}")


def _as_tickers(tickers: object) -> list[str]:
    """Coerce en liste de chaînes (la validation métier reste dans `data/`)."""
    if not isinstance(tickers, list):
        raise ValueError("tickers doit être une liste")
    out: list[str] = []
    for t in tickers:
        if not isinstance(t, str):
            raise ValueError("chaque ticker doit être une chaîne")
        out.append(t)
    return out
