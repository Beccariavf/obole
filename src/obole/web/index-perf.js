// Obole — performance comparée des indices d'une catégorie (#53).
//
// Helpers PURS (rebasage base 100, CAGR de période, médiane/écart/intensité,
// presets -> dates bornées) + mixin Alpine de l'état par catégorie. Toutes les
// constantes (puces, période par défaut, seuils d'intensité, benchmark) viennent
// de `config.py` via `/api/meta` (bloc `index_perf` appliqué par app.js).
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

function nextFrame(fn) {
  if (typeof requestAnimationFrame === "function") requestAnimationFrame(fn);
  else setTimeout(fn, 16);
}

// Trie les lignes de l'info-bulle `x unified` par valeur décroissante : Plotly
// 2.35 les rend dans l'ordre des traces, pas dans l'ordre de leur valeur.
function sortHoverRows(node) {
  const groups = node.querySelector(".hoverlayer .groups");
  if (!groups) return false;
  const rows = Array.from(groups.children).filter((el) => el.classList.contains("traces"));
  if (rows.length < 2) return true;
  const parsed = rows.map((row) => {
    const text = row.querySelector(".legendtext")?.getAttribute("data-unformatted") || "";
    const cut = text.lastIndexOf(" : ");
    const raw = cut >= 0 ? text.slice(cut + 3) : "";
    const value = Number(raw.replace(/\s/g, "").replace(",", "."));
    return { row, value: Number.isFinite(value) ? value : -Infinity };
  });
  const sorted = [...parsed].sort((a, b) => b.value - a.value);
  const match = /translate\(\s*([^,]+),\s*([^)]+)\)/.exec(
    rows[0].getAttribute("transform") || "",
  );
  if (!match) return true;
  const x = match[1];
  const y0 = parseFloat(match[2]);
  let rowH = 0;
  if (rows.length > 1) {
    const second = /translate\(\s*[^,]+,\s*([^)]+)\)/.exec(
      rows[1].getAttribute("transform") || "",
    );
    if (second) rowH = parseFloat(second[1]) - y0;
  }
  if (!Number.isFinite(rowH) || rowH <= 0) return true;
  const desired = sorted.map((item) => item.row);
  if (desired.every((row, index) => row === rows[index])) return true;
  sorted.forEach((item, index) => {
    item.row.setAttribute("transform", `translate(${x},${y0 + index * rowH})`);
    groups.appendChild(item.row);
  });
  return true;
}

// Ligne la plus proche du pointeur parmi les points de l'info-bulle unifiée.
function nearestTraceKey(node, ev) {
  const points = ev?.points || [];
  if (!points.length) return undefined;
  const keys = node._idxPerfTraceKeys || [];
  let key = keys[points[0].curveNumber];
  const pointer = node._idxPerfPointer;
  const yaxis = node._fullLayout?.yaxis;
  if (!pointer || !yaxis || typeof yaxis.l2p !== "function") return key;
  let best = Infinity;
  for (const point of points) {
    const pixelY = yaxis._offset + (yaxis._length - yaxis.l2p(point.y));
    const distance = Math.abs(pixelY - pointer.y);
    if (distance < best) {
      best = distance;
      key = keys[point.curveNumber];
    }
  }
  return key;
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
      st._periodKey = null;
      st._periodStats = null;
      if (st.open) this.loadIndexPerf(key);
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
      return;
    }
    if (!node.clientWidth && retry < 20) {
      nextFrame(() => this.drawIndexPerf(catId, retry + 1));
      return;
    }
    const [i0, i1] = range;
    const xs = data.dates.slice(i0, i1 + 1);
    const traceKeys = [];
    const traces = [];
    const addTrace = (key, name, values, isBenchmark) => {
      const y = rebase100(values, i0).slice(i0, i1 + 1);
      const active = st.highlight === key;
      let line;
      if (isBenchmark) {
        line = {
          color: active ? C.accent : C.ma2,
          width: active ? 2.5 : 1.5,
          dash: "dash",
        };
      } else {
        line = {
          color: active ? C.accent : C.text,
          width: active ? 2.5 : 1.25,
        };
      }
      traces.push({
        x: xs,
        y,
        mode: "lines",
        name,
        line,
        opacity: isBenchmark || active ? 1 : 0.55,
      });
      traceKeys.push(key);
    };
    for (const s of data.series) {
      addTrace(s.index_id, s.name, s.values, false);
    }
    if (data.benchmark) {
      addTrace(
        BENCHMARK_KEY,
        this.idxPerfBenchmarkLabel(catId),
        data.benchmark.values,
        true,
      );
    }

    Plotly.react(
      node,
      traces,
      {
        margin: { l: 48, r: 12, t: 10, b: 28 },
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
          hoverformat: "%d/%m/%Y",
        },
        yaxis: {
          color: C.text,
          gridcolor: C.grid,
          showgrid: true,
          zeroline: false,
          showline: false,
          ticks: "",
          tickfont: { size: 12, color: C.text },
          hoverformat: ".2f",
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
        ],
        showlegend: false,
        hovermode: "x unified",
        hoverlabel: {
          bgcolor: C.card,
          bordercolor: C.axis,
          namelength: -1,
          font: { family: C.fontText, size: 12, color: C.text },
        },
      },
      { displayModeBar: false, responsive: true },
    );
    node._idxPerfTraceKeys = traceKeys;
    if (!node._idxPerfBound) {
      node.addEventListener("mousemove", (ev) => {
        const rect = node.getBoundingClientRect();
        node._idxPerfPointer = { x: ev.clientX - rect.left, y: ev.clientY - rect.top };
      });
      node.addEventListener("mouseleave", () => {
        node._idxPerfPointer = null;
      });
      node.on("plotly_hover", (ev) => {
        const key = nearestTraceKey(node, ev);
        if (key !== undefined) this.idxPerfHover(catId, key);
        nextFrame(() => sortHoverRows(node));
      });
      node.on("plotly_unhover", () => this.idxPerfHover(catId, null));
      node.on("plotly_click", (ev) => {
        const key = nearestTraceKey(node, ev);
        if (key !== undefined) this.idxPerfLegendClick(catId, key);
      });
      if (typeof MutationObserver !== "undefined" && !node._idxPerfSortObserver) {
        let scheduled = false;
        const observer = new MutationObserver(() => {
          if (scheduled) return;
          scheduled = true;
          nextFrame(() => {
            scheduled = false;
            sortHoverRows(node);
          });
        });
        observer.observe(node, { childList: true, subtree: true });
        node._idxPerfSortObserver = observer;
      }
      node._idxPerfBound = true;
    }
  },
};
