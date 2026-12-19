// Obole — performance comparée des indices d'une catégorie (#53).
//
// Helpers PURS (rebasage base 100, CAGR de période, médiane/écart/intensité,
// presets -> dates bornées, empilement des étiquettes, lignes d'info-bulle) +
// mixin Alpine de l'état par catégorie. Toutes les constantes (puces, période
// par défaut, seuils d'intensité, benchmark) viennent de `config.py` via
// `/api/meta` (bloc `index_perf` appliqué par app.js).
import { api } from "./api.js";
import { C } from "./theme.js";

let INDEX_PERF = {};

// Applique le bloc `index_perf` reçu de /api/meta (source unique config.py).
export function applyIndexPerfMeta(meta) {
  INDEX_PERF = meta || {};
}

// Clé de mise en avant de la ligne benchmark (les indices gardent leur id).
export const BENCHMARK_KEY = "benchmark";

function isFiniteNumber(v) {
  return v != null && Number.isFinite(Number(v));
}

function parseIso(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
  if (!m) return null;
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
}

function toIso(ms) {
  return new Date(ms).toISOString().slice(0, 10);
}

function daysInMonth(year, month) {
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

function subtractYears(iso, years) {
  const ms = parseIso(iso);
  if (ms == null) return null;
  const d = new Date(ms);
  const year = d.getUTCFullYear() - years;
  const month = d.getUTCMonth() + 1;
  const day = Math.min(d.getUTCDate(), daysInMonth(year, month));
  return toIso(Date.UTC(year, month - 1, day));
}

// Rebase une série en base 100 à l'indice `startIndex` (première valeur non
// nulle à partir de cet indice si la valeur exacte manque). Les trous restent
// des trous (null) pour que Plotly ne relie pas deux points distants.
export function rebase100(values, startIndex) {
  if (!Array.isArray(values) || !values.length) return [];
  let base = null;
  const start = Math.max(0, Math.min(Number(startIndex) || 0, values.length - 1));
  for (let i = start; i < values.length; i++) {
    if (isFiniteNumber(values[i]) && Number(values[i]) !== 0) {
      base = Number(values[i]);
      break;
    }
  }
  if (base == null) return values.map(() => null);
  return values.map((v) => {
    if (!isFiniteNumber(v)) return null;
    return (Number(v) / base) * 100;
  });
}

// CAGR de période en % sur la série décimée : même annualisation 365,25 jours
// que le serveur. Une plage sous 1 an (ou sans deux valeurs valides) donne null.
export function periodCagr(dates, values, startIndex, endIndex) {
  if (!Array.isArray(dates) || !Array.isArray(values) || !dates.length) return null;
  const n = Math.min(dates.length, values.length);
  let a = Math.max(0, Math.min(Number(startIndex) || 0, n - 1));
  let b = Math.max(0, Math.min(Number(endIndex) || 0, n - 1));
  if (a > b) [a, b] = [b, a];
  let i0 = a;
  while (i0 <= b && !(isFiniteNumber(values[i0]) && Number(values[i0]) > 0)) i0 += 1;
  let i1 = b;
  while (i1 >= i0 && !(isFiniteNumber(values[i1]) && Number(values[i1]) > 0)) i1 -= 1;
  if (i0 > i1 || i0 === i1) return null;
  const ms0 = parseIso(dates[i0]);
  const ms1 = parseIso(dates[i1]);
  if (ms0 == null || ms1 == null || ms1 <= ms0) return null;
  const days = (ms1 - ms0) / 86400000;
  if (days < 365) return null;
  const v0 = Number(values[i0]);
  const v1 = Number(values[i1]);
  return ((v1 / v0) ** (365.25 / days) - 1) * 100;
}

// Médiane des valeurs non nulles et écart de chaque valeur (même règle que le
// serveur) : sous 2 valeurs valides (catégorie d'un seul indice), aucun écart.
export function medianGaps(valuesById) {
  const keys = Object.keys(valuesById || {});
  const gaps = {};
  for (const key of keys) gaps[key] = null;
  const valid = keys
    .map((key) => valuesById[key])
    .filter((v) => isFiniteNumber(v))
    .map(Number);
  if (valid.length < 2) return { median: null, gaps };
  const sorted = [...valid].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  const median =
    sorted.length % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  for (const key of keys) {
    const v = valuesById[key];
    gaps[key] = isFiniteNumber(v) ? Number(v) - median : null;
  }
  return { median, gaps };
}

// Intensité 1..3 selon |écart| (seuils lus dans config.py via /api/meta).
export function intensity(gap, levels) {
  const bounds = Array.isArray(levels) ? levels : [];
  const magnitude = Math.abs(Number(gap));
  if (!(magnitude >= Number(bounds[0]))) return 1;
  if (!(magnitude >= Number(bounds[1]))) return 2;
  return 3;
}

// Classe CSS de la cellule à partir d'un écart et de son intensité.
export function perfClassWithLevel(gap, level) {
  if (!isFiniteNumber(gap) || Number(gap) === 0) return "";
  const lvl = Number(level);
  if (!Number.isFinite(lvl) || lvl < 1 || lvl > 3) return "";
  return `${Number(gap) > 0 ? "idx-perf-good" : "idx-perf-bad"}-${Math.round(lvl)}`;
}

export function perfClassName(gap, levels) {
  if (!isFiniteNumber(gap) || Number(gap) === 0) return "";
  return perfClassWithLevel(gap, intensity(gap, levels));
}

// Borne une plage [from, to] aux dates start/end de l'historique commun et
// signale tout rognage demandé par l'utilisateur (preset ou champ date).
export function clampRange(from, to, start, end) {
  if (parseIso(start) == null || parseIso(end) == null) return null;
  const reqFrom = parseIso(from) == null ? start : String(from);
  const reqTo = parseIso(to) == null ? end : String(to);
  const clipped =
    reqFrom < start || reqTo > end || reqFrom > end || reqTo < start;
  let a = reqFrom < start ? start : reqFrom > end ? end : reqFrom;
  let b = reqTo < start ? start : reqTo > end ? end : reqTo;
  if (a > b) [a, b] = [b, a];
  return { from: a, to: b, clipped };
}

// Preset ("1a"…"10a", "max") -> dates bornées par l'historique commun.
export function presetRange(preset, start, end) {
  if (parseIso(start) == null || parseIso(end) == null) return null;
  const key = String(preset || "");
  if (key === "max") return { from: start, to: end, clipped: false };
  const m = /^(\d+)a$/.exec(key);
  if (!m) return null;
  const requested = subtractYears(end, Number(m[1]));
  if (requested == null) return null;
  return clampRange(requested, end, start, end);
}

// Indices [i0, i1] des dates décimées visibles dans [from, to] : la borne de
// début prend la séance décimée la plus proche ≤ `from` (même convention que
// le CAGR serveur), la fin la dernière ≤ `to`.
export function visibleRange(dates, from, to) {
  if (!Array.isArray(dates) || !dates.length || !from || !to) return null;
  if (from > dates[dates.length - 1] || to < dates[0]) return null;
  let i0 = 0;
  for (let i = 0; i < dates.length; i++) {
    if (dates[i] <= from) i0 = i;
    else break;
  }
  if (dates[i0] > from) return null;
  let i1 = dates.length - 1;
  while (i1 >= 0 && dates[i1] > to) i1 -= 1;
  if (i0 > i1 || i1 < 0) return null;
  return [i0, i1];
}

// Couleur d'un indice selon sa position dans l'ordre de la catégorie (jamais
// son rang de valeur) : la palette de 10 jetons reboucle au-delà.
export function seriesColor(position) {
  const palette = Array.isArray(C.series) ? C.series : [];
  if (!palette.length) return C.accent;
  const n = palette.length;
  const slot = ((Math.trunc(Number(position) || 0) % n) + n) % n;
  return palette[slot];
}

// Valeur base 100 en entier, format français (« 1 235 »).
export function formatBase100(value) {
  if (!isFiniteNumber(value)) return "—";
  return Number(value).toLocaleString("fr-FR", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  });
}

const FR_MONTHS = [
  "janvier", "février", "mars", "avril", "mai", "juin",
  "juillet", "août", "septembre", "octobre", "novembre", "décembre",
];

// Pas médian (en jours) des dates fournies : décide mois-année ou jour complet.
function medianStepDays(dates) {
  if (!Array.isArray(dates) || dates.length < 2) return null;
  const gaps = [];
  for (let i = 1; i < dates.length; i++) {
    const a = parseIso(dates[i - 1]);
    const b = parseIso(dates[i]);
    if (a != null && b != null && b > a) gaps.push((b - a) / 86400000);
  }
  if (!gaps.length) return null;
  gaps.sort((a, b) => a - b);
  const mid = Math.floor(gaps.length / 2);
  return gaps.length % 2 === 1 ? gaps[mid] : (gaps[mid - 1] + gaps[mid]) / 2;
}

// Date française de l'info-bulle : « juin 2025 » pour un pas mensuel,
// « 19 juin 2025 » pour un pas quotidien.
export function tooltipDateLabel(dates, index) {
  const iso = Array.isArray(dates) ? dates[index] : "";
  const ms = parseIso(iso);
  if (ms == null) return String(iso || "");
  const d = new Date(ms);
  const month = FR_MONTHS[d.getUTCMonth()];
  const year = d.getUTCFullYear();
  const step = medianStepDays(dates);
  if (step != null && step >= 25) return `${month} ${year}`;
  return `${d.getUTCDate()} ${month} ${year}`;
}

// Lignes de l'info-bulle à la date `index` : valeurs base 100 finies, CAC 40
// inclus, triées de la plus haute à la plus basse (jamais l'ordre des traces).
export function tooltipRows(dates, series, bench, index) {
  const rows = [];
  const list = Array.isArray(series) ? series : [];
  list.forEach((s, pos) => {
    const raw = s?.values?.[index];
    if (!isFiniteNumber(raw)) return;
    const value = Number(raw);
    rows.push({
      key: s.index_id ?? s.key ?? `series-${pos}`,
      name: s.name || "",
      value,
      text: formatBase100(value),
      color: s.color || seriesColor(pos),
    });
  });
  if (bench) {
    const raw = bench.values?.[index];
    if (isFiniteNumber(raw)) {
      const value = Number(raw);
      rows.push({
        key: BENCHMARK_KEY,
        name: bench.label || bench.name || INDEX_PERF.benchmark?.label || "Benchmark",
        value,
        text: formatBase100(value),
        color: C.ma2,
      });
    }
  }
  rows.sort((a, b) => b.value - a.value);
  return { date: tooltipDateLabel(dates, index), rows };
}

// Empile des étiquettes verticalement dans [top, bottom] : ordre des valeurs
// conservé (y croissant = valeur décroissante), poussées vers le bas puis
// recalées dans la hauteur du tracé, écart minimal `minGap`.
export function stackLabels(items, options = {}) {
  const list = Array.isArray(items) ? items : [];
  if (!list.length) return [];
  const gap = Math.max(0, Number(options.minGap) || 0);
  const lo = Number.isFinite(Number(options.top)) ? Number(options.top) : -Infinity;
  const hi = Number.isFinite(Number(options.bottom)) ? Number(options.bottom) : Infinity;
  const sorted = list
    .map((item, order) => ({
      item,
      order,
      y: Number.isFinite(Number(item?.y)) ? Number(item.y) : 0,
    }))
    .sort((a, b) => a.y - b.y || a.order - b.order);
  for (const entry of sorted) entry.y = Math.min(Math.max(entry.y, lo), hi);
  for (let i = 1; i < sorted.length; i++) {
    sorted[i].y = Math.max(sorted[i].y, sorted[i - 1].y + gap);
  }
  if (sorted[sorted.length - 1].y > hi) {
    sorted[sorted.length - 1].y = hi;
    for (let i = sorted.length - 2; i >= 0; i--) {
      sorted[i].y = Math.min(sorted[i].y, sorted[i + 1].y - gap);
    }
  }
  if (sorted[0].y < lo) {
    const span = hi - lo;
    const step =
      sorted.length > 1 && Number.isFinite(span)
        ? Math.min(gap, Math.max(0, span) / (sorted.length - 1))
        : 0;
    const start = Number.isFinite(lo) ? lo : sorted[0].y;
    for (let i = 0; i < sorted.length; i++) sorted[i].y = start + i * step;
  }
  return sorted.map((entry) => ({ ...entry.item, y: entry.y }));
}

function nextFrame(fn) {
  if (typeof requestAnimationFrame === "function") requestAnimationFrame(fn);
  else setTimeout(fn, 16);
}

function nearestDateIndex(xs, ms) {
  if (!Array.isArray(xs) || !xs.length || ms == null || !Number.isFinite(ms)) return -1;
  let best = -1;
  let bestDistance = Infinity;
  for (let i = 0; i < xs.length; i++) {
    const day = parseIso(xs[i]);
    if (day == null) continue;
    const distance = Math.abs(day - ms);
    if (distance < bestDistance) {
      bestDistance = distance;
      best = i;
    }
  }
  return best;
}

export const indexPerfMixin = {
  idxPerfState(catId) {
    if (!this.idxPerf) this.idxPerf = {};
    const key = String(catId);
    if (!this.idxPerf[key]) {
      this.idxPerf[key] = {
        open: false,
        loading: false,
        data: null,
        error: "",
        period: INDEX_PERF.default_period || "",
        from: "",
        to: "",
        highlight: null,
        pinned: null,
        clipped: false,
        hover: null,
        labels: [],
      };
    }
    return this.idxPerf[key];
  },

  _afterRender(fn) {
    if (typeof this.$nextTick === "function") this.$nextTick(fn);
    else nextFrame(fn);
  },

  idxPerfPresets() {
    return Array.isArray(INDEX_PERF.presets) ? INDEX_PERF.presets : [];
  },

  idxPerfPresetLabel(preset) {
    return String(preset || "").toUpperCase();
  },

  idxPerfLevels() {
    return Array.isArray(INDEX_PERF.levels_pts) ? INDEX_PERF.levels_pts : [];
  },

  idxPerfBenchmarkKey() {
    return BENCHMARK_KEY;
  },

  idxPerfBenchmarkLabel(catId) {
    const st = this.idxPerfState(catId);
    const label = st.data?.benchmark?.label || INDEX_PERF.benchmark?.label || "";
    return label ? `${label} (ETF capitalisant)` : "Benchmark";
  },

  idxPerfBenchmarkName(catId) {
    const st = this.idxPerfState(catId);
    return st.data?.benchmark?.label || INDEX_PERF.benchmark?.label || "Benchmark";
  },

  idxPerfLabelItems(catId) {
    return this.idxPerfState(catId).labels || [];
  },

  // Couleur d'un indice : sa position dans l'ordre de la catégorie, jamais son
  // rang de valeur ; le CAC 40 est en encre.
  idxPerfColor(catId, key) {
    if (key === BENCHMARK_KEY) return C.ma2;
    const series = this.idxPerfState(catId).data?.series || [];
    const pos = series.findIndex((s) => s.index_id === key);
    return seriesColor(pos >= 0 ? pos : 0);
  },

  idxPerfDateFr(iso) {
    const parts = String(iso || "").split("-");
    if (parts.length !== 3) return String(iso || "");
    return `${parts[2]}/${parts[1]}/${parts[0]}`;
  },

  idxPerfPct(v) {
    if (!isFiniteNumber(v)) return "—";
    const text = Number(v).toLocaleString("fr-FR", {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    });
    return `${text} %`;
  },

  idxPerfWarnings(catId) {
    return this.idxPerfState(catId).data?.warnings || [];
  },

  idxPerfErrors(catId) {
    return (this.idxPerfState(catId).data?.errors || []).map(
      (e) => `${e.name} : ${e.error}`,
    );
  },

  idxPerfClipped(catId) {
    return !!this.idxPerfState(catId).clipped;
  },

  idxPerfClippedText(catId) {
    const data = this.idxPerfState(catId).data;
    if (!data?.start) return "";
    return `Période rognée au début de l'historique commun (${this.idxPerfDateFr(data.start)}).`;
  },

  async toggleIndexPerf(catId) {
    const st = this.idxPerfState(catId);
    st.open = !st.open;
    if (!st.open) return;
    if (!st.data && !st.loading) {
      await this.loadIndexPerf(catId);
    } else if (st.data) {
      this._afterRender(() => this.drawIndexPerf(catId));
    }
  },

  _idxPerfApplyPeriod(catId, preset) {
    const st = this.idxPerfState(catId);
    const data = st.data;
    if (!data?.start || !data?.end) {
      st.from = "";
      st.to = "";
      st.clipped = false;
      return;
    }
    const range = presetRange(preset, data.start, data.end);
    if (!range) {
      st.from = data.start;
      st.to = data.end;
      st.clipped = false;
      return;
    }
    st.from = range.from;
    st.to = range.to;
    st.clipped = range.clipped;
  },

  async loadIndexPerf(catId) {
    const st = this.idxPerfState(catId);
    st.loading = true;
    st.error = "";
    // Les constantes (puces, période par défaut, seuils d'intensité) viennent de
    // /api/meta : attendre sa résolution si le bloc s'ouvre avant elle.
    if (!this.metaReady && this._metaPromise) {
      try {
        await this._metaPromise;
      } catch {
        /* payload indisponible : le bloc reste servi sans seuils */
      }
    }
    try {
      const data = await api.indexCategoryPerformance(catId);
      st.data = data;
      st.pinned = null;
      st.highlight = null;
      st.hover = null;
      st.labels = [];
      st.period = INDEX_PERF.default_period || "";
      st._periodKey = null;
      st._periodStats = null;
      this._idxPerfApplyPeriod(catId, st.period);
      this._afterRender(() => {
        if (this.idxPerfState(catId).open) this.drawIndexPerf(catId);
      });
    } catch (e) {
      st.error = (e && e.message) || "Impossible de charger la performance comparée.";
    } finally {
      st.loading = false;
    }
  },

  setIndexPerfPeriod(catId, preset) {
    const st = this.idxPerfState(catId);
    if (!st.data) return;
    st.period = preset;
    this._idxPerfApplyPeriod(catId, preset);
    st._periodKey = null;
    st._periodStats = null;
    this.drawIndexPerf(catId);
  },

  setIndexPerfDate(catId, which, value) {
    const st = this.idxPerfState(catId);
    const data = st.data;
    if (!data?.start || !data?.end) return;
    const from = which === "from" ? value : st.from;
    const to = which === "to" ? value : st.to;
    const range = clampRange(from, to, data.start, data.end);
    if (!range) return;
    st.from = range.from;
    st.to = range.to;
    st.clipped = range.clipped;
    st.period = "custom";
    st._periodKey = null;
    st._periodStats = null;
    this.drawIndexPerf(catId);
  },

  idxPerfRange(catId) {
    const st = this.idxPerfState(catId);
    const data = st.data;
    if (!data || !st.from || !st.to) return null;
    return visibleRange(data.dates, st.from, st.to);
  },

  idxPerfPeriodStats(catId) {
    const st = this.idxPerfState(catId);
    const data = st.data;
    const range = this.idxPerfRange(catId);
    if (!data || !range) return { values: {}, median: null, gaps: {}, levels: {} };
    const cacheKey = `${st.from}|${st.to}`;
    if (st._periodKey === cacheKey && st._periodStats) return st._periodStats;
    const values = {};
    for (const s of data.series || []) {
      values[s.index_id] = periodCagr(data.dates, s.values, range[0], range[1]);
    }
    const { median, gaps } = medianGaps(values);
    const levels = {};
    const bounds = this.idxPerfLevels();
    for (const key of Object.keys(values)) {
      levels[key] = gaps[key] == null ? null : intensity(gaps[key], bounds);
    }
    const stats = { values, median, gaps, levels };
    st._periodKey = cacheKey;
    st._periodStats = stats;
    return stats;
  },

  idxPerfPeriodValue(catId, indexId) {
    return this.idxPerfPeriodStats(catId).values[indexId] ?? null;
  },

  idxPerfPeriodText(catId, indexId) {
    return this.idxPerfPct(this.idxPerfPeriodValue(catId, indexId));
  },

  idxPerfPeriodClass(catId, indexId) {
    const stats = this.idxPerfPeriodStats(catId);
    const gap = stats.gaps[indexId];
    if (gap == null) return "";
    return perfClassWithLevel(gap, stats.levels[indexId]);
  },

  idxPerfBenchmarkPeriodValue(catId) {
    const st = this.idxPerfState(catId);
    const data = st.data;
    const range = this.idxPerfRange(catId);
    if (!data?.benchmark || !range) return null;
    return periodCagr(data.dates, data.benchmark.values, range[0], range[1]);
  },

  idxPerfBenchmarkPeriodText(catId) {
    return this.idxPerfPct(this.idxPerfBenchmarkPeriodValue(catId));
  },

  idxPerfHorizonClass(row, key) {
    return perfClassWithLevel(row?.gap_pts?.[key], row?.level?.[key]);
  },

  // Mise en avant : uniquement par les étiquettes (survol/focus = aperçu,
  // clic = fixation). Le survol du graphe ne met jamais une ligne en avant.
  idxPerfHover(catId, key) {
    const st = this.idxPerfState(catId);
    const next = key == null ? st.pinned : key;
    if (st.highlight === next) return;
    st.highlight = next;
    this.drawIndexPerf(catId);
  },

  idxPerfLegendClick(catId, key) {
    const st = this.idxPerfState(catId);
    st.pinned = st.pinned === key ? null : key;
    st.highlight = st.pinned;
    this.drawIndexPerf(catId);
  },

  // ↻ d'une catégorie (ou de toutes) : invalide les données chargées ; le bloc
  // rouvert ou déjà ouvert relance la requête au lieu de garder une série périmée.
  invalidateIndexPerf(categoryId) {
    const all = this.idxPerf || {};
    const keys = categoryId == null ? Object.keys(all) : [String(categoryId)];
    for (const key of keys) {
      const st = all[key];
      if (!st) continue;
      st.data = null;
      st.error = "";
      st.highlight = null;
      st.pinned = null;
      st.hover = null;
      st.labels = [];
      st._periodKey = null;
      st._periodStats = null;
      if (st.open) this.loadIndexPerf(key);
    }
  },

  _scheduleIndexPerfLabels(catId, node) {
    const target =
      node ||
      (typeof document !== "undefined"
        ? document.getElementById(`idx-perf-chart-${catId}`)
        : null);
    if (!target || target._idxPerfLabelScheduled) return;
    target._idxPerfLabelScheduled = true;
    nextFrame(() => {
      target._idxPerfLabelScheduled = false;
      this._positionIndexPerfLabels(catId);
    });
  },

  // Étiquettes en bout de ligne : positionnées sur la valeur de fin de période
  // visible, empilées sans chevauchement dans la hauteur du tracé.
  _positionIndexPerfLabels(catId) {
    const st = this.idxPerfState(catId);
    const node =
      typeof document !== "undefined"
        ? document.getElementById(`idx-perf-chart-${catId}`)
        : null;
    if (!node) return;
    const viz = node._idxPerfViz;
    const fl = node._fullLayout;
    const size = fl && fl._size;
    if (
      !viz ||
      !size ||
      !(size.h > 0) ||
      !fl.yaxis ||
      typeof fl.yaxis.d2p !== "function"
    ) {
      if (st.labels?.length) st.labels = [];
      return;
    }
    const raw = [];
    const pushLabel = (item) => {
      let j = item.values.length - 1;
      while (j >= 0 && !isFiniteNumber(item.values[j])) j -= 1;
      if (j < 0) return;
      const value = Number(item.values[j]);
      raw.push({
        key: item.key,
        name: item.name,
        color: item.color,
        text: formatBase100(value),
        y: size.t + fl.yaxis.d2p(value),
      });
    };
    for (const s of viz.series) pushLabel(s);
    if (viz.bench) pushLabel(viz.bench);
    const stacked = stackLabels(raw, {
      minGap: 14,
      top: size.t + 8,
      bottom: size.t + size.h - 8,
    });
    const labels = stacked.map((l) => ({
      key: l.key,
      name: l.name,
      color: l.color,
      text: l.text,
      y: Math.round(l.y * 10) / 10,
    }));
    const sig = labels.map((l) => `${l.key}|${l.name}|${l.text}|${l.y}`).join(";");
    if (node._idxPerfLabelSig === sig) return;
    node._idxPerfLabelSig = sig;
    st.labels = labels;
  },

  _showIndexPerfHover(catId, node, index, ev) {
    const st = this.idxPerfState(catId);
    const viz = node._idxPerfViz;
    const fl = node._fullLayout;
    const size = fl && fl._size;
    if (!st.open || !viz || !size || !(size.w > 0) || !fl.xaxis || !fl.yaxis) return;
    if (typeof fl.xaxis.d2p !== "function" || typeof fl.yaxis.d2p !== "function") return;
    const i = Math.max(0, Math.min(index, viz.xs.length - 1));
    const xVal = viz.xs[i];
    if (node._idxPerfHoverIdx !== i) {
      node._idxPerfHoverIdx = i;
      if (typeof Plotly !== "undefined" && typeof Plotly.relayout === "function") {
        try {
          Plotly.relayout(node, {
            "shapes[1].x0": xVal,
            "shapes[1].x1": xVal,
            "shapes[1].line.width": 1,
          });
        } catch {
          /* graph démonté */
        }
      }
    }
    const ms = parseIso(xVal);
    const xPix = size.l + fl.xaxis.d2p(ms);
    const dots = [];
    const pushDot = (key, color, values) => {
      const raw = values?.[i];
      if (!isFiniteNumber(raw)) return;
      const yPix = size.t + fl.yaxis.d2p(Number(raw));
      dots.push({
        key,
        style: `left:${xPix.toFixed(1)}px;top:${yPix.toFixed(1)}px;background:${color}`,
      });
    };
    for (const s of viz.series) pushDot(s.key, s.color, s.values);
    if (viz.bench) pushDot(viz.bench.key, viz.bench.color, viz.bench.values);
    const tip = tooltipRows(viz.xs, viz.series, viz.bench, i);
    let pointer = null;
    if (ev?.event && typeof ev.event.clientX === "number") {
      const rect = node.getBoundingClientRect();
      pointer = {
        x: ev.event.clientX - rect.left,
        y: ev.event.clientY - rect.top,
      };
      node._idxPerfPointer = pointer;
    }
    if (!pointer) pointer = node._idxPerfPointer || { x: xPix, y: size.t + size.h / 2 };
    const side = pointer.x > size.l + size.w / 2 ? "left" : "right";
    const height = Number(fl.height) || node.clientHeight || 320;
    const estHeight = 34 + tip.rows.length * 20;
    const top = Math.max(
      4,
      Math.min(pointer.y - 8, Math.max(4, height - estHeight - 4)),
    );
    st.hover = {
      date: tip.date,
      rows: tip.rows,
      dots,
      side,
      style: `left:${pointer.x.toFixed(1)}px;top:${top.toFixed(1)}px`,
    };
  },

  _hideIndexPerfHover(catId, node) {
    const st = this.idxPerfState(catId);
    st.hover = null;
    if (node && node._idxPerfHoverIdx != null) {
      node._idxPerfHoverIdx = null;
      if (typeof Plotly !== "undefined" && typeof Plotly.relayout === "function") {
        try {
          Plotly.relayout(node, { "shapes[1].line.width": 0 });
        } catch {
          /* graph démonté */
        }
      }
    }
  },

  drawIndexPerf(catId, retry = 0) {
    if (typeof document === "undefined" || typeof Plotly === "undefined") return;
    const st = this.idxPerfState(catId);
    const data = st.data;
    if (!st.open || !data) return;
    const node = document.getElementById(`idx-perf-chart-${catId}`);
    if (!node) return;
    const range = this.idxPerfRange(catId);
    if (!range || !data.series || !data.series.length) {
      try {
        Plotly.purge(node);
      } catch {
        /* jamais monté */
      }
      node._idxPerfBound = false;
      node._idxPerfViz = null;
      node._idxPerfHoverIdx = null;
      node._idxPerfLabelSig = null;
      st.labels = [];
      st.hover = null;
      return;
    }
    if (!node.clientWidth && retry < 20) {
      nextFrame(() => this.drawIndexPerf(catId, retry + 1));
      return;
    }
    const [i0, i1] = range;
    const xs = data.dates.slice(i0, i1 + 1);
    const vizSeries = [];
    const traces = [];
    const addTrace = (key, name, values, color, isBenchmark) => {
      const rebased = rebase100(values, i0).slice(i0, i1 + 1);
      const active = st.highlight === key;
      const dimmed = st.highlight != null && !active;
      const line = {
        color,
        width: active ? 2.8 : 1.6,
      };
      if (isBenchmark) line.dash = "dash";
      traces.push({
        x: xs,
        y: rebased,
        mode: "lines",
        name,
        line,
        opacity: dimmed ? 0.12 : 1,
        hoverinfo: "none",
      });
      return rebased;
    };
    data.series.forEach((s, pos) => {
      const color = seriesColor(pos);
      const values = addTrace(s.index_id, s.name, s.values, color, false);
      vizSeries.push({
        index_id: s.index_id,
        key: s.index_id,
        name: s.name,
        color,
        values,
      });
    });
    let vizBench = null;
    if (data.benchmark) {
      const benchName = this.idxPerfBenchmarkName(catId);
      const values = addTrace(
        BENCHMARK_KEY,
        benchName,
        data.benchmark.values,
        C.ma2,
        true,
      );
      vizBench = { key: BENCHMARK_KEY, name: benchName, color: C.ma2, values };
    }
    const plot = node.parentElement;
    const compact = node.clientWidth > 0 && node.clientWidth < 560;
    const labelMargin = compact ? 96 : 132;
    if (plot) plot.style.setProperty("--idx-perf-label-w", `${labelMargin - 6}px`);
    node._idxPerfCompact = compact;
    const firstX = xs[0] || "";
    node._idxPerfViz = { xs, series: vizSeries, bench: vizBench };
    node._idxPerfHoverIdx = null;
    st.hover = null;
    const plotted = Plotly.react(
      node,
      traces,
      {
        margin: { l: 48, r: labelMargin, t: 10, b: 28 },
        height: 320,
        paper_bgcolor: "transparent",
        plot_bgcolor: "transparent",
        separators: ", ",
        font: { family: C.fontText, size: 12, color: C.text },
        xaxis: {
          type: "date",
          color: C.text,
          showgrid: false,
          zeroline: false,
          showline: false,
          ticks: "",
          tickfont: { size: 12, color: C.text },
        },
        yaxis: {
          color: C.text,
          gridcolor: C.grid,
          showgrid: true,
          zeroline: false,
          showline: false,
          ticks: "",
          tickfont: { size: 12, color: C.text },
        },
        shapes: [
          {
            type: "line",
            xref: "paper",
            x0: 0,
            x1: 1,
            yref: "y",
            y0: 100,
            y1: 100,
            line: { color: C.axis, width: 1 },
          },
          {
            type: "line",
            xref: "x",
            yref: "paper",
            x0: firstX,
            x1: firstX,
            y0: 0,
            y1: 1,
            layer: "above",
            line: { color: C.text, width: 0, dash: "dot" },
          },
        ],
        showlegend: false,
        hovermode: "x unified",
      },
      { displayModeBar: false, responsive: true },
    );
    const finish = () => {
      if (!node.isConnected) return;
      this._positionIndexPerfLabels(catId);
    };
    if (plotted && typeof plotted.then === "function") plotted.then(finish, () => {});
    else finish();
    if (!node._idxPerfBound) {
      node.addEventListener("mousemove", (ev) => {
        const rect = node.getBoundingClientRect();
        node._idxPerfPointer = { x: ev.clientX - rect.left, y: ev.clientY - rect.top };
      });
      node.addEventListener("mouseleave", () => {
        node._idxPerfPointer = null;
      });
      node.on("plotly_hover", (ev) => {
        const pts = (ev && ev.points) || [];
        if (!pts.length) return;
        const viz = node._idxPerfViz;
        if (!viz || !viz.xs.length) return;
        let idx = Number.isInteger(pts[0].pointIndex) ? pts[0].pointIndex : -1;
        if (idx < 0 || idx >= viz.xs.length) {
          const px = pts[0].x;
          const ms =
            typeof px === "number" ? px : parseIso(String(px || "").slice(0, 10));
          idx = nearestDateIndex(viz.xs, ms);
        }
        if (idx >= 0) this._showIndexPerfHover(catId, node, idx, ev);
      });
      node.on("plotly_unhover", () => this._hideIndexPerfHover(catId, node));
      node.on("plotly_relayout", (ev) => {
        const keys = Object.keys(ev || {});
        if (keys.length && keys.every((k) => k.startsWith("shapes"))) return;
        this._scheduleIndexPerfLabels(catId, node);
      });
      if (typeof ResizeObserver !== "undefined") {
        const observer = new ResizeObserver(() => {
          const compact = node.clientWidth > 0 && node.clientWidth < 560;
          if (
            node._idxPerfCompact !== undefined &&
            compact !== node._idxPerfCompact
          ) {
            this.drawIndexPerf(catId);
          } else {
            this._scheduleIndexPerfLabels(catId, node);
          }
        });
        observer.observe(node);
        node._idxPerfResizeObserver = observer;
      }
      node._idxPerfBound = true;
    }
  },
};
