import { describe, expect, it } from "vitest";

import {
  MEASURE_CAGR_MIN_YEARS,
  fmtMeasureCagr,
  fmtMeasureDuration,
  fmtMeasurePct,
  fmtMeasureSeries,
  measureBetween,
  measureLabelRows,
  measureZ,
} from "../src/obole/web/measure.js";

// Règle de mesure A→B du graphe héro (#35) : calcul et formatage PURS, sans
// DOM ni I/O. On construit des géométries minimales qui ont la forme de celles
// posées par `drawChart` dans `_cursorGeom` (xs, xms, ys, line, sigma, ccy).

const DAY = 864e5;
const YEAR = 365.25; // en JOURS (le helper multiplie par DAY)

function geom({ ys, line, days, sigma = 0.2, ccy = "EUR", raw = false }) {
  const start = Date.parse("2019-01-01");
  const xms = days.map((d) => start + d * DAY);
  return {
    xs: xms.map((ms) => new Date(ms).toISOString().slice(0, 10)),
    xms, ys, line, sigma, ccy, raw,
  };
}

describe("règle de mesure — calcul A → B", () => {
  it("mesure une hausse : variation, CAGR, σ et absence de hausse de retour", () => {
    const g = geom({ ys: [100, 120], line: [100, 110], days: [0, 730] });
    const m = measureBetween(g, 0, 1);
    expect(m).not.toBeNull();
    expect(m.a).toBe(0);
    expect(m.b).toBe(1);
    expect(m.pct).toBeCloseTo(20);
    expect(m.drop).toBe(false);
    expect(m.recovery).toBeNull();
    expect(m.cagr).not.toBeNull();
    // CAGR = (120/100)^(1/2) − 1 ≈ 9,54 %.
    expect(m.cagr).toBeCloseTo(9.54, 1);
    // Position σ : (ln p − ln line) / sigma, séries de la droite affichée.
    expect(m.zA).toBeCloseTo(0);
    expect(m.zB).toBeCloseTo(Math.log(120 / 110) / 0.2);
    expect(m.ccy).toBe("EUR");
  });

  it("mesure une chute et la hausse nécessaire pour revenir à A", () => {
    const g = geom({ ys: [100, 80], line: [100, 95], days: [0, 730] });
    const m = measureBetween(g, 0, 1);
    expect(m.pct).toBeCloseTo(-20);
    expect(m.drop).toBe(true);
    // 100 / 80 − 1 = 25 % : la hausse de retour n'est pas symétrique.
    expect(m.recovery).toBeCloseTo(25);
    expect(m.zB).toBeCloseTo(Math.log(80 / 95) / 0.2);
  });

  it("normalise un glissement vers la gauche (A toujours le plus ancien)", () => {
    const g = geom({ ys: [100, 120], line: [100, 110], days: [0, 730] });
    const direct = measureBetween(g, 0, 1);
    const reversed = measureBetween(g, 1, 0);
    expect(reversed.a).toBe(0);
    expect(reversed.b).toBe(1);
    expect(reversed.pct).toBeCloseTo(direct.pct);
    expect(reversed.dateA).toBe(direct.dateA);
    expect(reversed.dateB).toBe(direct.dateB);
  });

  it("gère A = B (mesure nulle, ni CAGR ni chute)", () => {
    const g = geom({ ys: [100, 120], line: [100, 110], days: [0, 730] });
    const m = measureBetween(g, 1, 1);
    expect(m.pct).toBe(0);
    expect(m.years).toBe(0);
    expect(m.cagr).toBeNull();
    expect(m.drop).toBe(false);
    expect(m.recovery).toBeNull();
  });

  it("masque le CAGR sous un an (seuil strict) et l'affiche à partir d'un an", () => {
    const short = geom({ ys: [100, 110], line: [100, 105], days: [0, 364] });
    const shortYear = geom({ ys: [100, 110], line: [100, 105], days: [0, 365] });
    const oneYear = geom({ ys: [100, 110], line: [100, 105], days: [0, YEAR] });
    expect(MEASURE_CAGR_MIN_YEARS).toBe(1);
    expect(measureBetween(short, 0, 1).cagr).toBeNull();
    expect(measureBetween(shortYear, 0, 1).cagr).toBeNull();
    expect(measureBetween(oneYear, 0, 1).years).toBeCloseTo(1);
    expect(measureBetween(oneYear, 0, 1).cagr).not.toBeNull();
  });

  it("refuse un point sans prix (mesure impossible, pas de valeur inventée)", () => {
    const g = geom({ ys: [100, null], line: [100, 110], days: [0, 730] });
    expect(measureBetween(g, 0, 1)).toBeNull();
    expect(measureBetween(g, -1, 1)).toBeNull();
  });

  it("measureZ relit la droite affichée sans jamais recalculer de régression", () => {
    const g = geom({ ys: [90], line: [100], days: [0], sigma: 0.5 });
    expect(measureZ(g, 0)).toBeCloseTo(Math.log(0.9) / 0.5);
    // σ nul (droite plate) : pas de position σ calculable.
    expect(measureZ({ ...g, sigma: 0 }, 0)).toBeNull();
  });
});

describe("règle de mesure — formatage français", () => {
  it("formate le pourcentage avec signe typographique et virgule", () => {
    expect(fmtMeasurePct(12.34)).toBe("+12,3 %");
    expect(fmtMeasurePct(-4.5)).toBe("−4,5 %");
    expect(fmtMeasurePct(0)).toBe("0,0 %");
    // Le signe suit la valeur arrondie : jamais « −0,0 % ».
    expect(fmtMeasurePct(-0.04)).toBe("0,0 %");
    expect(fmtMeasurePct(0.04)).toBe("0,0 %");
    expect(fmtMeasurePct(null)).toBe("—");
    expect(fmtMeasurePct(NaN)).toBe("—");
  });

  it("formate le CAGR en %/an", () => {
    expect(fmtMeasureCagr(8.4)).toBe("+8,4 %/an");
    expect(fmtMeasureCagr(-2.2)).toBe("−2,2 %/an");
    expect(fmtMeasureCagr(null)).toBe("—");
  });

  it("formate la durée en années et mois", () => {
    expect(fmtMeasureDuration(1 + 7 / 12)).toBe("1 an 7 mois");
    expect(fmtMeasureDuration(1)).toBe("1 an");
    expect(fmtMeasureDuration(2)).toBe("2 ans");
    expect(fmtMeasureDuration(11 / 12)).toBe("11 mois");
    // Sous le seuil du CAGR, l'arrondi n'écrit jamais « 1 an » (cohérence
    // durée / CAGR) : 364 et 365 jours restent « 11 mois ».
    expect(fmtMeasureDuration(364 / 365.25)).toBe("11 mois");
    expect(fmtMeasureDuration(365 / 365.25)).toBe("11 mois");
    expect(fmtMeasureDuration(0.01)).toBe("moins d'un mois");
    expect(fmtMeasureDuration(0)).toBe("moins d'un mois");
    expect(fmtMeasureDuration(-1)).toBe("—");
  });

  it("nomme la série mesurée : brut ou dividendes réinvestis", () => {
    expect(fmtMeasureSeries(false)).toBe("brut");
    expect(fmtMeasureSeries(true)).toBe("div. réinv.");
  });
});

describe("règle de mesure — étiquette", () => {
  const g = geom({ ys: [100, 120], line: [100, 110], days: [0, 730] });

  it("porte la variation, la durée, les dates, les prix et les positions σ", () => {
    const rows = measureLabelRows(measureBetween(g, 0, 1), false);
    expect(rows[0]).toContain("+20,0 %");
    expect(rows[0]).toContain("2 ans");
    expect(rows.some((r) => r.startsWith("CAGR "))).toBe(true);
    expect(rows.some((r) => r.includes("→") && r.includes("2019"))).toBe(true);
    expect(rows.some((r) => r.includes("100,00 EUR") && r.includes("120,00 EUR"))).toBe(true);
    expect(rows.some((r) => r.includes("σ → ") && r.includes("σ"))).toBe(true);
    // Mention de la série : dernière ligne.
    expect(rows.at(-1)).toBe("brut");
  });

  it("ajoute la hausse de retour UNIQUEMENT sur une chute", () => {
    const chute = geom({ ys: [100, 80], line: [100, 95], days: [0, 730] });
    const dropRows = measureLabelRows(measureBetween(chute, 0, 1), true);
    expect(dropRows.some((r) => r.startsWith("retour à A : +25,0 %"))).toBe(true);
    expect(dropRows.at(-1)).toBe("div. réinv.");
    const riseRows = measureLabelRows(measureBetween(g, 0, 1), true);
    expect(riseRows.some((r) => r.startsWith("retour à A"))).toBe(false);
  });

  it("masque la ligne CAGR quand la durée est sous le seuil", () => {
    const short = geom({ ys: [100, 110], line: [100, 105], days: [0, 300] });
    const rows = measureLabelRows(measureBetween(short, 0, 1), false);
    expect(rows.some((r) => r.startsWith("CAGR "))).toBe(false);
    expect(measureLabelRows(null, false)).toEqual([]);
  });

  it("ne dit jamais « 1 an » sans CAGR (cohérence durée / seuil)", () => {
    const justUnder = geom({ ys: [100, 110], line: [100, 105], days: [0, 365] });
    const m = measureBetween(justUnder, 0, 1);
    expect(m.cagr).toBeNull();
    const rows = measureLabelRows(m, false);
    expect(rows[0]).toContain("11 mois");
    expect(rows[0]).not.toContain("1 an");
  });
});
