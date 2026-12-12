// Partie « Résultats » (#46) — mixin `web/earnings.js`, sans réseau.
//
// Le mixin est un objet plat, comme les autres domaines : on teste le
// COMPORTEMENT (alignement par ticker, sources, consigne, historique) en stubant
// `fetch`, jamais en rendant Alpine. `renderThesis` exige marked/DOMPurify : les
// deux vendorisés sont évalués comme dans `thesis.test.js`.

import { beforeEach, describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const VENDOR = join(process.cwd(), "..", "src", "obole", "web", "vendor");
for (const file of ["marked.min.js", "dompurify.min.js"]) {
  window.eval(readFileSync(join(VENDOR, file), "utf8"));
}

const { earningsMixin } = await import("../src/obole/web/earnings.js");

const reply = (status, body) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => body,
});

const SOURCES = [
  { type: "communique", title: "Communiqué", url: "https://x.fr/c", date: "2025-08-28" },
  { type: "presentation", title: "Présentation", url: "https://x.fr/p", date: "2025-08-28" },
];

function ctx(over = {}) {
  const c = {
    ...earningsMixin,
    data: {
      kind_payload: "stock",
      identity: { ticker: "RI.PA", name: "Pernod Ricard", isin: "FR0000120693" },
      profile: { next_earnings: "2027-02-15" },
    },
  };
  return Object.assign(c, over);
}

// Répartit les appels par URL : sources, fiches, consigne, suppression.
function mockApi({ sources = {}, reports = [], prompt = "", del = { status: 200, body: {} } } = {}) {
  globalThis.fetch = vi.fn(async (url, opts) => {
    if (opts?.method === "DELETE") return reply(del.status, del.body);
    if (url.endsWith("/sources")) return reply(200, sources);
    if (url.endsWith("/prompt")) return reply(200, { prompt });
    return reply(200, reports);
  });
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("visibilité et alignement (CA-46)", () => {
  it("visible seulement pour une action", () => {
    expect(ctx().earnVisible()).toBe(true);
    expect(ctx({ data: { kind_payload: "ratio" } }).earnVisible()).toBe(false);
    expect(ctx({ data: null }).earnVisible()).toBeFalsy();
  });

  it("l'ISIN serveur sert de placeholder quand le champ est vide", () => {
    expect(ctx().earnIsinPlaceholder()).toBe("FR0000120693");
    expect(
      ctx({ data: { kind_payload: "stock", identity: { ticker: "X" } } }).earnIsinPlaceholder(),
    ).toBe("12 caractères");
  });

  it("le badge « renseignées » suit l'état enregistré, pas la saisie", () => {
    expect(ctx().earnSourcesFilled()).toBe(false);
    expect(ctx({ earnSourcesSaved: { ir_url: "https://x.fr/ir" } }).earnSourcesFilled()).toBe(true);
  });
});

describe("chargement (CA-46)", () => {
  it("charge sources et fiches du ticker courant", async () => {
    const c = ctx();
    mockApi({
      sources: { ir_url: "https://x.fr/ir", isin: "FR0000120693", lei: null },
      reports: [{ period: "FY 2025", published_on: "2025-08-28", content: "## x", sources: SOURCES }],
    });
    await c.loadEarnings();
    expect(c.earnTicker).toBe("RI.PA");
    expect(c.earnSourcesSaved).toEqual({
      ir_url: "https://x.fr/ir",
      isin: "FR0000120693",
      lei: "",
    });
    expect(c.earnSources.ir_url).toBe("https://x.fr/ir");
    expect(c.earnReports).toHaveLength(1);
    expect(c.earnLoaded).toBe(true);
    expect(c.earnError).toBe("");
  });

  it("une erreur réseau est visible, jamais avalée", async () => {
    const c = ctx();
    globalThis.fetch = vi.fn(async () => reply(500, { detail: "Boom" }));
    await c.loadEarnings();
    expect(c.earnError).toBe("Boom");
    expect(c.earnReports).toEqual([]);
    expect(c.earnLoaded).toBe(true);
  });

  it("ne charge rien hors d'une action", async () => {
    const c = ctx({ data: { kind_payload: "basket" } });
    globalThis.fetch = vi.fn();
    await c.loadEarnings();
    expect(globalThis.fetch).not.toHaveBeenCalled();
  });

  it("changer de ticker repart de zéro (pas de fuite d'état)", async () => {
    const c = ctx({
      earnTicker: "RI.PA",
      earnLoaded: true,
      earnReports: [{ period: "FY 2025" }],
      earnSources: { ir_url: "https://ancien.fr" },
    });
    c.data.identity.ticker = "AI.PA";
    mockApi({ sources: {}, reports: [] });
    await c.loadEarnings();
    expect(c.earnTicker).toBe("AI.PA");
    expect(c.earnReports).toEqual([]);
    expect(c.earnSources.ir_url).toBe("");
  });

  it("une réponse tardive d'un ancien ticker n'écrase pas l'état courant", async () => {
    // Course inter-fiches : A (RI.PA) répond APRÈS B (AI.PA). Sans garde, les
    // sources et fiches de A s'afficheraient sous B, et une suppression viserait
    // la mauvaise société.
    const c = ctx();
    let resolveRI;
    const riReponse = new Promise((resolve) => {
      resolveRI = resolve;
    });
    globalThis.fetch = vi.fn((url) => {
      if (url.includes("RI.PA")) return riReponse;
      if (url.endsWith("/sources")) return Promise.resolve(reply(200, { ir_url: "" }));
      return Promise.resolve(reply(200, []));
    });

    const chargeA = c.loadEarnings(); // RI.PA, suspendu
    c.data.identity.ticker = "AI.PA";
    await c.loadEarnings(); // AI.PA, répond d'abord

    resolveRI(reply(200, { ir_url: "https://ri.fr", isin: "", lei: "" }));
    await chargeA;

    expect(c.earnTicker).toBe("AI.PA");
    expect(c.earnSourcesSaved.ir_url).toBe("");
    expect(c.earnReports).toEqual([]);
    expect(c.earnLoading).toBe(false);
  });

  it("le reset remet l'état à zéro", () => {
    const c = ctx({ earnReports: [{ period: "FY 2025" }], earnTicker: "RI.PA", earnLoaded: true });
    c.resetEarnings();
    expect(c.earnReports).toEqual([]);
    expect(c.earnTicker).toBe(null);
    expect(c.earnLoaded).toBe(false);
    expect(c.earnCopied).toBe(false);
  });
});

describe("sources de la société", () => {
  it("enregistre les champs trimés et met à jour l'état serveur", async () => {
    const c = ctx({ earnSources: { ir_url: "  https://x.fr/ir  ", isin: " fr0000120693 ", lei: "" } });
    const calls = [];
    globalThis.fetch = vi.fn(async (url, opts) => {
      calls.push({ url, method: opts?.method, body: opts?.body });
      return reply(200, { ir_url: "https://x.fr/ir", isin: "FR0000120693", lei: null });
    });
    const ev = { preventDefault: vi.fn() };
    await c.earnSaveSources(ev);
    expect(ev.preventDefault).toHaveBeenCalled();
    expect(calls[0].method).toBe("PUT");
    expect(calls[0].url).toBe("/api/earnings/RI.PA/sources");
    expect(JSON.parse(calls[0].body)).toEqual({
      ir_url: "https://x.fr/ir",
      isin: "fr0000120693",
      lei: "",
    });
    expect(c.earnSourcesSaved.isin).toBe("FR0000120693");
    expect(c.earnMsg).toBe("Sources enregistrées.");
    expect(c.earnError).toBe("");
  });

  it("un refus serveur est visible et ne touche pas l'état enregistré", async () => {
    const c = ctx({ earnSources: { ir_url: "ftp://x", isin: "", lei: "" } });
    globalThis.fetch = vi.fn(async () => reply(422, { detail: "URL non http(s) refusée" }));
    await c.earnSaveSources({ preventDefault() {} });
    expect(c.earnError).toBe("URL non http(s) refusée");
    expect(c.earnSourcesSaved.ir_url).toBe("");
    expect(c.earnMsg).toBe("");
  });

  it("une sauvegarde tardive n'écrase pas le formulaire de la fiche suivante", async () => {
    const c = ctx({ earnSources: { ir_url: "https://ri.fr", isin: "", lei: "" } });
    let resolveSave;
    globalThis.fetch = vi.fn(
      () =>
        new Promise((resolve) => {
          resolveSave = resolve;
        }),
    );
    const envoi = c.earnSaveSources({ preventDefault() {} });
    c.data.identity.ticker = "AI.PA";
    c.resetEarnings();
    c.earnSources = { ir_url: "", isin: "", lei: "" };
    resolveSave(reply(200, { ir_url: "https://ri.fr", isin: "", lei: "" }));
    await envoi;
    expect(c.earnSources.ir_url).toBe("");
    expect(c.earnSourcesSaved.ir_url).toBe("");
    expect(c.earnSavingSources).toBe(false);
  });

  it("une panne réseau réactive le bouton et affiche l'erreur", async () => {
    const c = ctx({ earnSources: { ir_url: "https://x.fr", isin: "", lei: "" } });
    globalThis.fetch = vi.fn(async () => {
      throw new Error("Réseau coupé");
    });
    await c.earnSaveSources({ preventDefault() {} });
    expect(c.earnSavingSources).toBe(false);
    expect(c.earnError).toBe("Réseau coupé");
    expect(c.earnMsg).toBe("");
  });

  it("une sauvegarde en vol n'en lance pas une seconde", async () => {
    const c = ctx({ earnSavingSources: true });
    globalThis.fetch = vi.fn();
    await c.earnSaveSources({ preventDefault() {} });
    expect(globalThis.fetch).not.toHaveBeenCalled();
  });
});

describe("consigne", () => {
  it("copie le texte servi par la route (GET, même texte que le MCP)", async () => {
    const c = ctx();
    mockApi({ prompt: "Tu es analyste actions long terme." });
    let copied = "";
    c.earnWriteClipboard = async (text) => {
      copied = text;
      return true;
    };
    await c.earnCopyPrompt();
    expect(copied).toBe("Tu es analyste actions long terme.");
    const [url, opts] = globalThis.fetch.mock.calls[0];
    expect(url).toBe("/api/earnings/RI.PA/prompt");
    expect(opts?.method).toBeUndefined(); // GET
    expect(c.earnCopied).toBe(true);
    expect(c.earnError).toBe("");
  });

  it("un échec réseau est visible, sans retour visuel « copiée »", async () => {
    const c = ctx();
    globalThis.fetch = vi.fn(async () => reply(404, { detail: "Ticker introuvable" }));
    c.earnCopyPrompt();
    await vi.waitFor(() => expect(c.earnError).toBe("Ticker introuvable"));
    expect(c.earnCopied).toBe(false);
  });

  it("un presse-papiers refusé ne prétend pas avoir copié", async () => {
    const c = ctx();
    mockApi({ prompt: "Consigne" });
    c.earnWriteClipboard = async () => false;
    await c.earnCopyPrompt();
    expect(c.earnCopied).toBe(false);
    expect(c.earnError).toContain("Copie impossible");
  });

  it("le fallback presse-papiers renvoie un vrai résultat", async () => {
    // Aucune API moderne : `execCommand` refusé -> false (pas de mensonge).
    const c = ctx();
    const initial = navigator.clipboard;
    const execInitial = document.execCommand;
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: undefined });
    document.execCommand = vi.fn(() => false);
    try {
      await expect(c.earnWriteClipboard("x")).resolves.toBe(false);
      document.execCommand = vi.fn(() => true);
      await expect(c.earnWriteClipboard("x")).resolves.toBe(true);
    } finally {
      Object.defineProperty(navigator, "clipboard", { configurable: true, value: initial });
      document.execCommand = execInitial;
    }
  });

  it("sans ticker, aucun appel", () => {
    const c = ctx({ data: { kind_payload: "stock", identity: {} } });
    globalThis.fetch = vi.fn();
    c.earnCopyPrompt();
    expect(globalThis.fetch).not.toHaveBeenCalled();
  });
});

describe("historique", () => {
  it("déplie le markdown rendu au premier clic, puis le referme", () => {
    const report = { period: "FY 2025", content: "## Ce qui a changé\n\nMarge en hausse.", sources: SOURCES };
    const c = ctx({ earnReports: [report] });
    expect(c.earnReportOpen(report)).toBe(false);
    c.earnToggleReport(report);
    expect(c.earnReportOpen(report)).toBe(true);
    expect(report.html).toContain("Ce qui a changé");
    expect(report.html).toContain("<h2");
    const html = report.html;
    c.earnToggleReport(report);
    expect(c.earnReportOpen(report)).toBe(false);
    expect(report.html).toBe(html); // le rendu est réutilisé, jamais refait
  });

  it("libellés de source en français, badge neutre", () => {
    const c = ctx();
    expect(c.earnSourceLabel("communique")).toBe("communiqué");
    expect(c.earnSourceLabel("autre")).toBe("autre");
    expect(c.earnSourceLabel("inconnu")).toBe("inconnu");
    expect(c.earnSourceTitle(SOURCES[0])).toContain("communiqué");
    expect(c.earnSourceTitle(SOURCES[0])).toContain("2025-08-28");
  });

  it("supprime la fiche après confirmation", async () => {
    const report = { period: "FY 2025", content: "## x", sources: SOURCES };
    const c = ctx({ earnReports: [report] });
    globalThis.confirm = vi.fn(() => true);
    mockApi({ del: { status: 200, body: { status: "deleted" } } });
    await c.earnDelete(report);
    expect(c.earnReports).toEqual([]);
    expect(c.earnMsg).toBe("Fiche supprimée.");
    const [url, opts] = globalThis.fetch.mock.calls[0];
    expect(url).toBe("/api/earnings/RI.PA/FY%202025");
    expect(opts?.method).toBe("DELETE");
  });

  it("une confirmation refusée ne touche à rien", async () => {
    const report = { period: "FY 2025" };
    const c = ctx({ earnReports: [report] });
    globalThis.confirm = vi.fn(() => false);
    globalThis.fetch = vi.fn();
    await c.earnDelete(report);
    expect(c.earnReports).toEqual([report]);
    expect(globalThis.fetch).not.toHaveBeenCalled();
  });

  it("un 404 retire quand même la ligne (déjà absente)", async () => {
    const report = { period: "FY 2025" };
    const c = ctx({ earnReports: [report] });
    globalThis.confirm = vi.fn(() => true);
    mockApi({ del: { status: 404, body: { detail: "inconnue" } } });
    await c.earnDelete(report);
    expect(c.earnReports).toEqual([]);
    expect(c.earnError).toBe("");
  });

  it("une suppression refusée conserve la ligne et l'annonce", async () => {
    const report = { period: "FY 2025" };
    const c = ctx({ earnReports: [report] });
    globalThis.confirm = vi.fn(() => true);
    mockApi({ del: { status: 500, body: { detail: "Boom" } } });
    await c.earnDelete(report);
    expect(c.earnReports).toEqual([report]);
    expect(c.earnError).toBe("Boom");
  });
});

describe("structure du module", () => {
  it("aucun fetch hors api.js (le mixin passe par la couche api)", () => {
    const src = readFileSync(join(process.cwd(), "..", "src", "obole", "web", "earnings.js"), "utf8");
    expect(src).not.toMatch(/\bfetch\s*\(/);
    expect(src).toMatch(/import \{ api \}/);
  });

  it("Résultats est un ONGLET à part : Suivi, fiches puis sources, hors de Thèse & Société", () => {
    const html = readFileSync(join(process.cwd(), "..", "src", "obole", "web", "index.html"), "utf8");
    const start = html.indexOf('id="resultats-section"');
    expect(start).toBeGreaterThan(-1);
    expect(html).toMatch(/id="resultats-section" x-show="activeSection === 'resultats'"/);
    const section = html.slice(start, html.indexOf("</div><!-- /fiche-main -->"));
    // Thèse & Société ne porte plus ni la bande Suivi ni les fiches.
    const these = html.slice(html.indexOf('id="these-section"'), start);
    expect(these).not.toMatch(/suivi-card|earnings-/);
    // Ordre : Suivi, puis les fiches, puis les sources qui les guident.
    expect(section.indexOf("suivi-card")).toBeLessThan(section.indexOf("earnings-history"));
    expect(section.indexOf("earnings-history")).toBeLessThan(section.indexOf("earnings-sources"));
    // Les trois surfaces attendues.
    expect(section).toMatch(/@click="earnCopyPrompt\(\)"/);
    expect(section).toMatch(/@submit="earnSaveSources\(\$event\)"/);
    expect(section).toMatch(/@click="earnDelete\(r\)"/);
    expect(section).toMatch(/x-html="r.html \|\| ''"/);
  });

  it("le mixin est assemblé dans le composant (app.js)", () => {
    const app = readFileSync(join(process.cwd(), "..", "src", "obole", "web", "app.js"), "utf8");
    expect(app).toMatch(/import \{ earningsMixin \} from "\.\/earnings\.js"/);
    expect(app).toMatch(/\.\.\.earningsMixin/);
  });
});
