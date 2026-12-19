import { describe, expect, it } from "vitest";

import { C } from "../src/obole/web/theme.js";
import {
  applyIndexPerfMeta,
  indexPerfMixin,
  rebase100,
  periodCagr,
  medianGaps,
  intensity,
  perfClassName,
  perfClassWithLevel,
  clampRange,
  presetRange,
  visibleRange,
  stackLabels,
  tooltipRows,
  formatBase100,
  seriesColor,
  BENCHMARK_KEY,
} from "../src/obole/web/index-perf.js";

// #53 — performance comparée des indices : helpers purs (rebasage base 100,
// CAGR de période, médiane/écart/intensité, presets bornés et rognage) + état
// par catégorie alimenté par `/api/meta` (aucun seuil littéral côté front).

const META = {
  presets: ["1a", "3a", "5a", "10a", "max"],
  default_period: "5a",
  horizons: [["1a", 1], ["3a", 3], ["5a", 5]],
  levels_pts: [1.0, 3.0],
  max_points: 800,
  benchmark: { ticker: "CACC.PA", label: "CAC 40" },
};

applyIndexPerfMeta(META);

describe("rebasage base 100", () => {
  it("rebase à l'indice de début de période", () => {
    expect(rebase100([10, 20, 40], 0)).toEqual([100, 200, 400]);
    expect(rebase100([10, 20, 40], 1)).toEqual([50, 100, 200]);
    expect(rebase100([10, null, 40], 0)).toEqual([100, null, 400]);
  });

  it("série vide ou sans valeur valide : aucun point inventé", () => {
    expect(rebase100([], 0)).toEqual([]);
    expect(rebase100([null, null], 0)).toEqual([null, null]);
  });
});

describe("CAGR de période", () => {
  it("même formule annuelle 365,25 jours que le serveur", () => {
    const dates = ["2020-01-01", "2022-01-01"];
    const values = [100, 144];
    const days = 731; // 2020 bissextile
    const expected = ((144 / 100) ** (365.25 / days) - 1) * 100;
    expect(periodCagr(dates, values, 0, 1)).toBeCloseTo(expected, 9);
  });

  it("null sous 1 an ou sans deux valeurs valides", () => {
    expect(periodCagr(["2021-01-01", "2021-06-01"], [100, 120], 0, 1)).toBeNull();
    expect(periodCagr(["2020-01-01", "2022-01-01"], [null, 144], 0, 1)).toBeNull();
    expect(periodCagr(["2020-01-01", "2022-01-01"], [100, 0], 0, 1)).toBeNull();
  });
});

describe("médiane, écart et intensité", () => {
  it("médiane et écarts (impair, pair, valeurs nulles)", () => {
    expect(medianGaps({ a: 10, b: 20, c: 30 })).toEqual({
      median: 20,
      gaps: { a: -10, b: 0, c: 10 },
    });
    expect(medianGaps({ a: 10, b: 20, c: 30, d: 40 }).median).toBe(25);
    expect(medianGaps({ a: 10, b: null, c: 30 }).gaps).toEqual({ a: -10, b: null, c: 10 });
  });

  it("un seul indice : aucune médiane, aucun écart (tableau sans couleur)", () => {
    expect(medianGaps({ a: 10 })).toEqual({ median: null, gaps: { a: null } });
  });

  it("intensité 1..3 selon les seuils de /api/meta", () => {
    expect(intensity(0, [1, 3])).toBe(1);
    expect(intensity(0.99, [1, 3])).toBe(1);
    expect(intensity(-1, [1, 3])).toBe(2);
    expect(intensity(2.99, [1, 3])).toBe(2);
    expect(intensity(3, [1, 3])).toBe(3);
  });

  it("classe CSS bleu/rouge sans vert, neutre si nul", () => {
    expect(perfClassName(2, [1, 3])).toBe("idx-perf-good-2");
    expect(perfClassName(-3, [1, 3])).toBe("idx-perf-bad-3");
    expect(perfClassName(null, [1, 3])).toBe("");
    expect(perfClassName(0, [1, 3])).toBe("");
    expect(perfClassWithLevel(1.5, 2)).toBe("idx-perf-good-2");
  });
});

describe("presets -> dates bornées et rognage signalé", () => {
  const start = "2010-01-01";
  const end = "2024-06-30";

  it("1A/3A/5A/10A et MAX calculés depuis la fin", () => {
    expect(presetRange("5a", start, end)).toEqual({
      from: "2019-06-30",
      to: end,
      clipped: false,
    });
    expect(presetRange("1a", start, end).from).toBe("2023-06-30");
    expect(presetRange("10a", start, end).from).toBe("2014-06-30");
    expect(presetRange("max", start, end)).toEqual({ from: start, to: end, clipped: false });
  });

  it("une période plus ancienne que l'historique commun est rognée et signalée", () => {
    const range = presetRange("10a", "2021-01-01", end);
    expect(range.from).toBe("2021-01-01");
    expect(range.clipped).toBe(true);
  });

  it("champs date bornés à l'historique commun", () => {
    const clipped = clampRange("2000-01-01", "2025-01-01", start, end);
    expect(clipped).toEqual({ from: start, to: end, clipped: true });
    expect(clampRange(end, start, start, end).from).toBe(start);
    expect(clampRange(end, start, start, end).to).toBe(end);
  });

  it("plage visible sur les dates décimées", () => {
    const dates = ["2020-01-01", "2021-01-01", "2022-01-01"];
    expect(visibleRange(dates, "2020-06-01", "2021-06-01")).toEqual([0, 1]);
    expect(visibleRange(dates, "2030-01-01", "2031-01-01")).toBeNull();
  });
});

describe("étiquettes en bout de ligne (empilement)", () => {
  it("écarte les étiquettes qui se chevauchent sans changer l'ordre", () => {
    const out = stackLabels(
      [
        { key: "a", y: 40 },
        { key: "b", y: 42 },
        { key: "c", y: 43 },
      ],
      { minGap: 14, top: 0, bottom: 300 },
    );
    expect(out.map((o) => o.key)).toEqual(["a", "b", "c"]);
    expect(out[0].y).toBe(40);
    expect(out[1].y).toBe(54);
    expect(out[2].y).toBe(68);
    for (let i = 1; i < out.length; i++) {
      expect(out[i].y - out[i - 1].y).toBeGreaterThanOrEqual(14);
    }
  });

  it("pousse vers le bas puis recale dans la borne basse", () => {
    const out = stackLabels(
      [
        { key: "a", y: 250 },
        { key: "b", y: 250 },
        { key: "c", y: 250 },
      ],
      { minGap: 14, top: 0, bottom: 260 },
    );
    expect(out.map((o) => o.y)).toEqual([232, 246, 260]);
    expect(out.every((o) => o.y >= 0 && o.y <= 260)).toBe(true);
  });

  it("une seule étiquette reste dans les bornes, liste vide sans effet", () => {
    expect(stackLabels([{ key: "a", y: -20 }], { minGap: 14, top: 0, bottom: 100 })[0].y).toBe(0);
    expect(stackLabels([{ key: "a", y: 400 }], { minGap: 14, top: 0, bottom: 100 })[0].y).toBe(100);
    expect(stackLabels([], { minGap: 14, top: 0, bottom: 100 })).toEqual([]);
  });

  it("onze étiquettes tiennent sans chevauchement dans la hauteur du tracé", () => {
    const items = Array.from({ length: 11 }, (_, i) => ({
      key: `s${i}`,
      y: 100 + i * 0.2,
    }));
    const out = stackLabels(items, { minGap: 14, top: 8, bottom: 292 });
    expect(out).toHaveLength(11);
    expect(out[0].y).toBeGreaterThanOrEqual(8);
    expect(out[10].y).toBeLessThanOrEqual(292);
    for (let i = 1; i < out.length; i++) {
      expect(out[i].y - out[i - 1].y).toBeGreaterThanOrEqual(14);
      expect(out[i].key).toBe(`s${i}`);
    }
  });
});

describe("info-bulle à points (tooltipRows)", () => {
  const dates = ["2025-06-02", "2025-06-03", "2025-06-04", "2025-06-05", "2025-06-06"];
  const series = [
    { index_id: 1, name: "B", values: [100, 112.4, 101, 103, 104] },
    { index_id: 2, name: "A", values: [100, 130.6, 120, 121, 122] },
    { index_id: 3, name: "Trou", values: [100, null, 100, 100, 100] },
  ];
  const bench = { label: "CAC 40", values: [100, 115.2, 110, 111, 112] };

  it("trie de la plus haute à la plus basse, CAC 40 inclus, valeurs nulles exclues", () => {
    const { date, rows } = tooltipRows(dates, series, bench, 1);
    expect(date).toBe("3 juin 2025");
    expect(rows.map((r) => r.name)).toEqual(["A", "CAC 40", "B"]);
    expect(rows.map((r) => r.text)).toEqual(["131", "115", "112"]);
    expect(rows.map((r) => r.key)).toEqual([2, BENCHMARK_KEY, 1]);
    expect(rows[1].color).toBe(C.ma2);
    expect(rows[0].color).toBe(C.series[1]);
    expect(rows[2].color).toBe(C.series[0]);
    expect(rows.find((r) => r.name === "Trou")).toBeUndefined();
  });

  it("format français entier et date mensuelle selon le pas", () => {
    expect(formatBase100(1234.6)).toBe("1\u202f235");
    expect(formatBase100(99.4)).toBe("99");
    expect(formatBase100(null)).toBe("—");
    const monthly = ["2024-12-01", "2025-01-01", "2025-02-01"];
    const res = tooltipRows(
      monthly,
      [{ index_id: 1, name: "I", values: [100, 110, 120] }],
      null,
      1,
    );
    expect(res.date).toBe("janvier 2025");
    expect(res.rows.map((r) => r.text)).toEqual(["110"]);
  });
});

describe("couleur par indice (ordre de catégorie)", () => {
  it("suit la position dans la catégorie et reboucle au-delà de 10", () => {
    expect(seriesColor(0)).toBe(C.series[0]);
    expect(seriesColor(9)).toBe(C.series[9]);
    expect(seriesColor(10)).toBe(C.series[0]);
    expect(seriesColor(11)).toBe(C.series[1]);
  });

  it("idxPerfColor lit l'ordre de la catégorie, jamais le rang, CAC 40 en encre", () => {
    const app = { ...indexPerfMixin, idxPerf: {} };
    const st = app.idxPerfState(1);
    st.data = {
      series: Array.from({ length: 12 }, (_, i) => ({
        index_id: 100 + i,
        name: `I${i}`,
      })),
      perf: [],
    };
    expect(app.idxPerfColor(1, 100)).toBe(C.series[0]);
    expect(app.idxPerfColor(1, 109)).toBe(C.series[9]);
    expect(app.idxPerfColor(1, 111)).toBe(C.series[1]);
    expect(app.idxPerfColor(1, app.idxPerfBenchmarkKey())).toBe(C.ma2);
  });
});

describe("état par catégorie (mixin)", () => {
  const makeApp = () => ({ ...indexPerfMixin, idxPerf: {} });

  it("fermé par défaut, période par défaut lue dans /api/meta", () => {
    const app = makeApp();
    const st = app.idxPerfState(1);
    expect(st.open).toBe(false);
    expect(st.loading).toBe(false);
    expect(st.data).toBeNull();
    expect(st.period).toBe("5a");
    expect(app.idxPerfPresets()).toEqual(["1a", "3a", "5a", "10a", "max"]);
    expect(app.idxPerfPresetLabel("max")).toBe("MAX");
  });

  it("applique le preset par défaut et signale le rognage", () => {
    const app = makeApp();
    const st = app.idxPerfState(1);
    st.data = { start: "2022-01-01", end: "2024-06-30", dates: [], series: [], perf: [] };
    app._idxPerfApplyPeriod(1, "5a");
    expect(st.from).toBe("2022-01-01");
    expect(st.clipped).toBe(true);
    app._idxPerfApplyPeriod(1, "1a");
    expect(st.from).toBe("2023-06-30");
    expect(st.clipped).toBe(false);
  });

  it("le ↻ invalide les données ; un bloc ouvert relance le chargement", () => {
    const app = makeApp();
    const st = app.idxPerfState(1);
    st.data = { start: "2020-01-01", end: "2024-01-01" };
    st.open = false;
    app.invalidateIndexPerf(1);
    expect(st.data).toBeNull();
    let calls = 0;
    app.loadIndexPerf = () => {
      calls += 1;
    };
    st.open = true;
    st.data = { start: "2020-01-01", end: "2024-01-01" };
    app.invalidateIndexPerf(1);
    expect(calls).toBe(1);
    expect(st.data).toBeNull();
  });

  it("colonne Période : un seul indice reste sans couleur", () => {
    const app = makeApp();
    const st = app.idxPerfState(1);
    st.data = {
      start: "2020-01-01",
      end: "2022-01-01",
      dates: ["2020-01-01", "2022-01-01"],
      series: [{ index_id: 7, name: "Solo", values: [100, 144] }],
      perf: [{ index_id: 7, name: "Solo", cagr: {}, gap_pts: {}, level: {} }],
    };
    st.from = "2020-01-01";
    st.to = "2022-01-01";
    expect(app.idxPerfPeriodValue(1, 7)).toBeGreaterThan(0);
    expect(app.idxPerfPeriodClass(1, 7)).toBe("");
  });
});
