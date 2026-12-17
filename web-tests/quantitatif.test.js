import { describe, expect, it } from "vitest";
import { loadApp, metaFromConfig, readChartsSource, readConfigSource } from "./helpers/load-app.js";

// Chantier Quantitatif : la section quantitative est pilotée par la taxonomie
// `config.QUANT_GROUPS` (source unique via /api/meta). Ce fichier verrouille
// les invariants de lisibilité : une métrique par graphe, un axe honnête (puce
// « N ans »), et le comparateur multi-métriques en base 100.
const app = loadApp();
app.applyMeta(metaFromConfig(readConfigSource()));
const { obole } = app;

// Fiche de test : comptes sur 4 ans (2023-2026), dont une série COURTE (Agilité
// renseignée sur 2 ans seulement) — le cas Pernod qui étirait l'axe.
function fiche({ years = [2023, 2024, 2025, 2026], metrics } = {}) {
  const comp = obole();
  comp.$nextTick = (fn) => fn();
  const n = years.length;
  const full = (vals) => vals.concat(Array(Math.max(0, n - vals.length)).fill(null)).slice(0, n);
  comp.data = {
    kind_payload: "stock",
    identity: { last_price: 100, currency: "EUR" },
    fundamentals: {
      kind: "industrial",
      years,
      metrics: metrics || {
        "Chiffre d'affaires": full([100, 110, 120, 130]),
        "Bénéfice net": full([10, 11, 12, 13]),
        "Marge brute": full([40, 40, 41, 41]),
        "Marge opérationnelle": full([20, 20, 21, 21]),
        "Marge nette": full([10, 10, 10, 10]),
        "ROE": full([10, 11, 12, 13]),
        "ROIC": full([12, 13, 14, 15]),
        "Gearing": full([60, 58, 55, 52]),
        "Agilité": [null, null, 120, 150],
        "Actions en circulation": full([1000, 990, 980, 970]),
      },
      growth: { cagr_revenue_3y: 5, cagr_eps_3y: 4, cagr_fcf_3y: 3 },
      valuation: null,
      dividend: null,
    },
  };
  return comp;
}

describe("Quantitatif — une métrique par graphe (sauf familles de ratios)", () => {
  it("aucune carte combo : les flux sont séparés, les ratios groupés par famille", () => {
    const comp = fiche();
    for (const g of comp.fundamentalGroups()) {
      for (const c of g.cards) {
        expect(["line", "bars", "shares", "cagr"]).toContain(c.type);
      }
    }
  });

  it("les marges et les rentabilités (dont ROIC) partagent un graphe multi-lignes", () => {
    const comp = fiche();
    const cards = comp.fundamentalGroups().flatMap((g) => g.cards);
    const marges = cards.find((c) => c.title === "Marges");
    expect(marges.metrics).toEqual(["Marge brute", "Marge opérationnelle", "Marge nette"]);
    const rent = cards.find((c) => c.title === "Rentabilités (ROE · ROA · ROCE · ROIC)");
    expect(rent.metrics).toContain("ROIC");
  });

  it("le Free Cash Flow est tracé dans « Génération de cash », jamais dupliqué", () => {
    const comp = fiche({
      metrics: { "Free Cash Flow": [12, 10, 9, 11], "Cash-flow d'exploitation": [15, 13, 11, 12] },
    });
    const cards = comp.fundamentalGroups().flatMap((g) => g.cards);
    const titles = cards.map((c) => c.title);
    // Pas de carte FCF dédiée : il vit dans « Génération de cash » (OCF vs FCF).
    expect(titles).not.toContain("Free Cash Flow");
    const cash = cards.find((c) => c.title === "Génération de cash");
    expect(cash.metrics).toEqual(["Cash-flow d'exploitation", "Free Cash Flow"]);
  });

  it("chaque carte du Quantitatif a une info-bulle non vide", () => {
    const comp = fiche();
    for (const g of comp.fundamentalGroups()) {
      for (const c of g.cards) {
        // Le bouton ⓘ est rendu sur CHAQUE carte : une clé manquante ouvre un
        // panneau vide (régression #2). On verrouille la couverture.
        expect(comp.infoText(c.id), `infoText(${c.id}) est vide`).not.toBe("");
      }
    }
  });

  it("les cartes proviennent de la taxonomie config.py (source unique)", () => {
    const comp = fiche();
    const groups = comp.fundamentalGroups();
    const titles = groups.map((g) => g.title);
    expect(titles).toContain("Croissance & flux");
    expect(titles).toContain("Rentabilité & marges");
    expect(titles).toContain("Structure financière");
    const cardTitles = groups.flatMap((g) => g.cards.map((c) => c.title));
    expect(cardTitles).toContain("Chiffre d'affaires");
    expect(cardTitles).toContain("Marges");
    expect(cardTitles).toContain("Actions en circulation");
  });

  it("une carte dont la métrique est absente n'est pas créée", () => {
    const comp = fiche({ metrics: { "Chiffre d'affaires": [100, 110, 120, 130] } });
    const titles = comp.fundamentalGroups().flatMap((g) => g.cards.map((c) => c.title));
    expect(titles).toContain("Chiffre d'affaires");
    expect(titles).not.toContain("Marges");
    expect(titles).not.toContain("Actions en circulation");
  });

  it("la carte CAGR n'existe que si les comptes portent des croissances", () => {
    const withGrowth = fiche();
    expect(withGrowth.fundamentalGroups().flatMap((g) => g.cards.map((c) => c.title)))
      .toContain("Croissance annualisée (CAGR)");
    const noGrowth = fiche({ metrics: { "Chiffre d'affaires": [1, 2, 3, 4] } });
    noGrowth.data.fundamentals.growth = null;
    expect(noGrowth.fundamentalGroups().flatMap((g) => g.cards.map((c) => c.title)))
      .not.toContain("Croissance annualisée (CAGR)");
  });
});

describe("Quantitatif — axe honnête (couverture réelle)", () => {
  it("cardSpan compte les années réellement renseignées", () => {
    const comp = fiche();
    const cards = comp.fundamentalGroups().flatMap((g) => g.cards);
    const agilite = cards.find((c) => c.title === "Agilité (FCF / CAPEX)");
    // Agilité n'a que 2 valeurs (2025, 2026) sur 4 années de colonnes.
    expect(comp.cardSpan(agilite)).toBe(2);
    const ca = cards.find((c) => c.title === "Chiffre d'affaires");
    expect(comp.cardSpan(ca)).toBe(4);
  });

  it("pastilles : dernière valeur + couleur par polarité", () => {
    const comp = fiche();
    const pill = comp.metricPill("Marge nette"); // 10 % -> >= 5 (seuil) = bon
    expect(pill.display).toBe("10 %");
    expect(pill.good).toBe(true);
    // Multiple : suffixe « × » (jamais « % »), coloré par son seuil.
    expect(comp.metricPill("Gearing").display).toBe("52 %");
    // Montant : pastille neutre (pas de couleur), abrégée.
    const ca = comp.metricPill("Chiffre d'affaires");
    expect(ca.good).toBeNull();
    // Métrique absente -> pas de pastille.
    expect(comp.metricPill("Inexistante")).toBeNull();
  });

  it("metricUnit distingue pourcentage, multiple et montant", () => {
    const comp = fiche();
    expect(comp.metricUnit("Marge nette")).toBe("pct");
    expect(comp.metricUnit("Liquidité")).toBe("mult");
    expect(comp.metricUnit("PER")).toBe("mult");
    expect(comp.metricUnit("Couverture des intérêts")).toBe("mult");
    expect(comp.metricUnit("Chiffre d'affaires")).toBe("money");
  });

  it("pastille « Couverture des intérêts » : multiple « × » coloré", () => {
    const comp = fiche();
    comp.data.fundamentals.metrics["Couverture des intérêts"] = [null, null, null, 8.2];
    const pill = comp.metricPill("Couverture des intérêts");
    expect(pill.display).toBe("8,2×");
    expect(pill.good).toBe(true); // 8,2 >= 3 (seuil RATIO_THRESHOLDS)
  });

  it("cardPills liste une pastille par métrique tracée", () => {
    const comp = fiche();
    const marges = comp.fundamentalGroups().flatMap((g) => g.cards).find((c) => c.title === "Marges");
    expect(comp.cardPills(marges).map((p) => p.label))
      .toEqual(["Marge brute", "Marge opérationnelle", "Marge nette"]);
  });

  it("metricSeries ne conserve que les années renseignées (pas de trous)", () => {
    const comp = fiche();
    const { years, values } = comp.metricSeries({}, "Agilité");
    // Une série de 2 ans n'est pas étirée sur 4 années : l'axe est honnête.
    expect(years).toEqual([2025, 2026]);
    expect(values).toEqual([120, 150]);
  });

  it("cardEmpty : état vide explicite si la série a moins de 2 points", () => {
    const comp = fiche();
    // Métrique à un seul point : pas de tracé (message dans le template).
    comp.data.fundamentals.metrics["Un seul point"] = [null, null, null, 42];
    expect(comp.cardPointCount({ metrics: ["Un seul point"] })).toBe(1);
    expect(comp.cardEmpty({ metrics: ["Un seul point"] })).toBe(true);
    // Métrique entièrement vide (ligne présente, valeurs nulles) -> vide aussi.
    comp.data.fundamentals.metrics["Vide"] = [null, null, null, null];
    expect(comp.cardEmpty({ metrics: ["Vide"] })).toBe(true);
    // Série complète : tracé normal.
    expect(comp.cardEmpty({ metrics: ["Chiffre d'affaires"] })).toBe(false);
  });

  it("cardEmpty : les cartes hors `metrics` (dividende, rachats) ne sont jamais vides", () => {
    const comp = fiche();
    // Ces cartes lisent `f.dividend.per_share` / `dividend_series`, pas `metrics` :
    // le garde-fou ne doit PAS les masquer (régression : section Dividende cassée).
    // Types de la taxonomie actuelle `config.DIVIDEND_GROUPS`.
    expect(comp.cardEmpty({ type: "divbars", title: "Dividende / Action" })).toBe(false);
    expect(comp.cardEmpty({ type: "stacked", title: "Shareholder Returns" })).toBe(false);
    expect(comp.cardEmpty({ type: "kpi", title: "Métriques clés" })).toBe(false);
    expect(comp.cardEmpty({ type: "cagr", title: "Croissance annualisée (CAGR)" })).toBe(false);
  });

  it("yearRange = plage réelle de la donnée de la carte (échelle relative)", () => {
    const comp = fiche();
    // CA : 4 ans renseignés -> la carte couvre ~4 ans (bornes ±0,5).
    expect(comp.yearRange({ metrics: ["Chiffre d'affaires"] })).toEqual([2022.5, 2026.5]);
    // Agilité : 2 ans renseignés -> la carte couvre ~2 ans, jamais 4.
    expect(comp.yearRange({ metrics: ["Agilité"] })).toEqual([2024.5, 2026.5]);
    // Métrique absente : pas de plage.
    expect(comp.yearRange({ metrics: ["Inexistante"] })).toBeNull();
  });
});

describe("Quantitatif — comparateur de métriques", () => {
  it("sélectionne au plus 3 métriques", () => {
    const comp = fiche();
    comp.toggleCompare("Chiffre d'affaires");
    comp.toggleCompare("Bénéfice net");
    comp.toggleCompare("Marge nette");
    comp.toggleCompare("Agilité"); // 4e -> ignorée (plafond 3)
    expect(comp.compareKeys).toEqual(["Chiffre d'affaires", "Bénéfice net", "Marge nette"]);
  });

  it("re-cliquer une métrique active la retire", () => {
    const comp = fiche();
    comp.toggleCompare("Chiffre d'affaires");
    comp.toggleCompare("Chiffre d'affaires");
    expect(comp.compareKeys).toEqual([]);
  });

  it("les options du comparateur sont les métriques disponibles", () => {
    const comp = fiche();
    const keys = comp.compareOptions().map((o) => o.key);
    expect(keys).toContain("Chiffre d'affaires");
    expect(keys).toContain("Agilité");
  });
});

describe("Quantitatif — financières pilotées par le profil (#51)", () => {
  function ficheFin(profile, metrics) {
    const comp = fiche({ metrics });
    comp.data.identity.financial_profile = profile;
    comp.data.fundamentals.kind = "financial";
    return comp;
  }

  it("choisit le jeu de cartes du profil banque et filtre les métriques absentes", () => {
    const comp = ficheFin("bank", {
      "ROTE": [12, 11, 10, 9],
      "ROE": [10, 9, 8, 7],
      "ROA": [0.6, 0.5, 0.5, 0.4],
      "Bénéfice net": [120, 110, 100, 90],
      "BNPA dilué": [1.2, 1.1, 1.0, 0.9],
      "Coefficient d'exploitation": [60, 61, 62, 63],
      "Ratio CET1": [13.5, 13.2, 13.0, 12.8],
      "Actions en circulation": [100, 100, 100, 100],
    });
    const groups = comp.financialGroups(comp.data.fundamentals);
    expect(groups.map((g) => g.title)).toEqual(["Rentabilité", "Exploitation & risque", "Bilan & solvabilité"]);
    const cards = groups.flatMap((g) => g.cards);
    expect(cards.map((c) => c.title)).toEqual([
      "Rentabilités (ROTE · ROE · ROA)",
      "Bénéfice net",
      "BNPA dilué",
      "Coefficient d'exploitation",
      "Ratio CET1",
      "Actions en circulation",
    ]);
    expect(cards[0].metrics).toEqual(["ROTE", "ROE", "ROA"]);
    for (const c of cards) expect(comp.infoText(c.id), `infoText(${c.id})`).not.toBe("");
  });

  it("profil assureur : ordre des cartes, ratio combiné et CP + CSM", () => {
    const comp = ficheFin("insurer", {
      "ROE": [10, 9, 8, 7],
      "Bénéfice net": [120, 110, 100, 90],
      "BNPA dilué": [1.2, 1.1, 1.0, 0.9],
      "Ratio combiné": [96.5, 97, 98, 99],
      "CSM": [200, 190, 180, 170],
      "Capitaux propres + CSM nette": [1150, 1100, 1050, 1000],
      "Capitaux propres + CSM nette par action": [11.5, 11, 10.5, 10],
      "Actif net tangible par action": [8, 7.5, 7, 6.5],
      "Ratio Solvabilité II": [210, 205, 200, 195],
      "Actif net": [1000, 950, 900, 850],
      "Actions en circulation": [100, 100, 100, 100],
    });
    const groups = comp.financialGroups(comp.data.fundamentals);
    expect(groups.map((g) => g.title)).toEqual(["Rentabilité", "Valeur & CSM", "Solvabilité"]);
    const titles = groups.flatMap((g) => g.cards.map((c) => c.title));
    expect(titles).toEqual([
      "Rentabilités (ROE · ROA)",
      "Bénéfice net",
      "BNPA dilué",
      "Ratio combiné (dommages)",
      "CSM",
      "Capitaux propres + CSM nette",
      "Capitaux propres + CSM nette par action",
      "Actif net tangible par action",
      "Ratio Solvabilité II",
      "Actif net",
      "Actions en circulation",
    ]);
    const valeur = groups[1].cards.map((c) => c.title);
    expect(valeur.indexOf("Actif net tangible par action"))
      .toBeGreaterThan(valeur.indexOf("Capitaux propres + CSM nette par action"));
    for (const c of groups.flatMap((g) => g.cards)) {
      expect(comp.infoText(c.id), `infoText(${c.id})`).not.toBe("");
    }
  });

  it("repli « other » quand le profil est absent ou inconnu", () => {
    const comp = ficheFin(undefined, {
      "ROE": [10, 9, 8, 7],
      "Bénéfice net": [120, 110, 100, 90],
      "Actif net": [1000, 950, 900, 850],
    });
    const groups = comp.financialGroups(comp.data.fundamentals);
    expect(groups.map((g) => g.title)).toEqual(["Rentabilité", "Bilan"]);
    expect(groups[0].cards.map((c) => c.title)).toEqual(["Rentabilités (ROE · ROA)", "Bénéfice net"]);
  });

  it("filtre les cartes dont la métrique est vide dans le payload réel (lignes réindexées)", () => {
    // Forme réelle du serveur : toutes les lignes du schéma financier sont
    // présentes dans `metrics`, avec des séries nulles quand la donnée manque.
    const comp = ficheFin("insurer", {
      "ROE": [10, 9, 8, 7],
      "ROA": [0.6, 0.5, 0.5, 0.4],
      "Bénéfice net": [120, 110, 100, 90],
      "BNPA dilué": [1.2, 1.1, 1.0, 0.9],
      "Ratio combiné": [null, null, null, null],
      "CSM": [null, null, null, null],
      "Capitaux propres + CSM nette": [null, null, null, null],
      "Capitaux propres + CSM nette par action": [null, null, null, null],
      "Actif net tangible par action": [8, 7.5, 7, 6.5],
      "Ratio Solvabilité II": [null, null, null, null],
      "Actif net": [1000, 950, 900, 850],
      "Actions en circulation": [100, 100, 100, 100],
    });
    const groups = comp.financialGroups(comp.data.fundamentals);
    const titles = groups.flatMap((g) => g.cards.map((c) => c.title));
    expect(titles).toEqual([
      "Rentabilités (ROE · ROA)",
      "Bénéfice net",
      "BNPA dilué",
      "Actif net tangible par action",
      "Actif net",
      "Actions en circulation",
    ]);
    expect(titles).not.toContain("Ratio combiné (dommages)");
    expect(titles).not.toContain("CSM");
    expect(titles).not.toContain("Ratio Solvabilité II");
  });

  it("financialGroups ne contient plus de titre ni de métrique littéral", () => {
    const src = readChartsSource();
    const start = src.indexOf("financialGroups(f) {");
    const end = src.indexOf("\n  },", start);
    const body = src.slice(start, end);
    expect(body).not.toMatch(/Rentabilit|Bénéfice net|ROE|ROA|CET1|Solvabilit|CSM|Total de l'actif/);
    expect(body).toContain("FINANCIAL_QUANT_GROUPS");
  });
});

describe("Quantitatif — lecture des mini-graphes (format français, légende)", () => {
  it("fmtCap met la virgule décimale (« 12,9 Md »)", () => {
    const comp = fiche();
    expect(comp.fmtCap(12.9e9)).toBe("12,9 Md");
    expect(comp.fmtCap(391e6)).toBe("391 M");
  });

  it("les ticks de montants sont calculés en k / M / Md, jamais en B anglo-saxon", () => {
    const comp = fiche();
    const axis = comp._frAmountAxis([0, 4e9, 12.9e9]);
    expect(axis.tickmode).toBe("array");
    expect(axis.ticktext).toContain("5 Md");
    expect(axis.ticktext).toContain("10 Md");
    expect(axis.ticktext.some((t) => t.endsWith("B"))).toBe(false);
    const small = comp._frAmountAxis([0, 500, 1200]);
    expect(small.ticktext.some((t) => t.endsWith(" k"))).toBe(true);
  });

  it("le layout des mini-graphes porte separators: ', '", () => {
    const comp = fiche();
    expect(comp.miniLayout().separators).toBe(", ");
  });

  it("une seule série masque la légende Plotly ; plusieurs séries la gardent", () => {
    const comp = fiche();
    comp.data.fundamentals.metrics["Chiffre d'affaires"] = [1e9, 2e9, 3e9, 4e9];
    const layouts = [];
    globalThis.Plotly = { react: (el, traces, layout) => { layouts.push(layout); } };
    comp.drawBars("mc-ca", { type: "bars", metrics: ["Chiffre d'affaires"] });
    const marges = comp.fundamentalGroups().flatMap((g) => g.cards).find((c) => c.title === "Marges");
    comp.drawLines("mc-marges", marges);
    expect(layouts[0].showlegend).toBe(false);
    expect(layouts[0].separators).toBe(", ");
    expect(layouts[0].yaxis.ticktext.some((t) => / Md$/.test(t))).toBe(true);
    expect(layouts[1].showlegend).toBe(true);
  });
});
