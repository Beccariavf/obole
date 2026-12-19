import { describe, expect, it } from "vitest";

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
