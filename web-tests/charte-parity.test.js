import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { readConfigSource, readStyleSource } from "./helpers/load-app.js";

// Charte Obole #48 : la source de vérité est triple (`config.py`, `theme.js::C`,
// `:root` de `style.css`). Ce test lit les TROIS fichiers et vérifie qu'ils
// portent les mêmes valeurs pour les rôles communs, que tous les jetons de la
// spec sont déclarés, et qu'aucun littéral couleur ne subsiste hors `:root`.
const themeSource = readFileSync(__THEME_JS_PATH__, "utf8");
const css = readStyleSource();
const configSource = readConfigSource();

function parseRootTokens(source) {
  const tokens = {};
  for (const block of source.matchAll(/:root\s*\{([\s\S]*?)\n\}/g)) {
    for (const line of block[1].split("\n")) {
      const m = line.match(/^\s*--([\w-]+)\s*:\s*(.*?);\s*$/);
      if (m) tokens[`--${m[1]}`] = m[2].trim();
    }
  }
  return tokens;
}

function parsePyColor(name) {
  const m = configSource.match(new RegExp(`^${name}\\s*=\\s*"([^"]+)"`, "m"));
  if (!m) throw new Error(`${name} introuvable dans config.py`);
  return m[1];
}

function parseJsColor(key) {
  const m = themeSource.match(new RegExp(`(?:^|[,{\\s])${key}:\\s*"([^"]+)"`, "m"));
  if (!m) throw new Error(`C.${key} introuvable dans theme.js`);
  return m[1];
}

const root = parseRootTokens(css);
const norm = (v) => v.toUpperCase();

describe("charte #48 — jetons de :root", () => {
  it("déclare tous les jetons de charte-spec.md §1", () => {
    const attendus = {
      "--bg": "#FAF6EE",
      "--bg-sunk": "#F3EDE1",
      "--card": "#FFFFFF",
      "--field": "#FFFDF8",
      "--border": "#EEE6D6",
      "--border-strong": "#E2D9C6",
      "--text": "#1A1A2E",
      "--text-soft": "#55566E",
      "--text-faint": "#8A8BA0",
      "--accent": "#2D4BFF",
      "--good": "#2D4BFF",
      "--accent-hover": "#1F3BE6",
      "--good-bg": "#E9EDFF",
      "--good-ink": "#1B33B8",
      "--bad": "#C81E45",
      "--bad-bg": "#F8E0E6",
      "--bad-ink": "#8E1230",
      "--neutral": "#5F6074",
      "--neutral-bg": "#F1ECE2",
      "--mauve": "#E4CBEE",
      "--mauve-ink": "#9550B4",
      "--mauve-soft": "#F4E9F8",
      "--peche": "#F9D2B4",
      "--peche-ink": "#C9611E",
      "--teal": "#0D7A70",
      "--warn-bg": "#FDF1DC",
      "--warn-ink": "#8A4B0F",
      "--warn-border": "#F2D3A0",
      "--on-accent": "#FFFFFF",
      "--focus": "rgba(45,75,255,.35)",
      "--radius": "var(--r-card)",
      "--brown": "var(--peche-ink)",
      "--valo": "var(--peche-ink)",
      "--violet": "var(--mauve-ink)",
      "--sp-1": "4px",
      "--sp-2": "8px",
      "--sp-3": "12px",
      "--sp-4": "16px",
      "--sp-5": "24px",
      "--sp-6": "32px",
      "--sp-7": "48px",
      "--sp-8": "96px",
      "--r-ctl": "10px",
      "--r-card": "16px",
      "--r-pill": "999px",
      "--shadow": "0 1px 2px rgba(26,26,46,.04), 0 8px 24px rgba(26,26,46,.04)",
    };
    for (const [cle, valeur] of Object.entries(attendus)) {
      expect(root[cle], `${cle} absent ou modifié`).toBe(valeur);
    }
    expect(root["--font-text"]).toMatch(/^"Inter", -apple-system/);
    expect(root["--font-num"]).toBe('"Oswald", "Inter", sans-serif');
    expect(root["--font-title"]).toBe('"Instrument Serif", Georgia, serif');
  });

  it("aucun hexadécimal ni rgb()/rgba() littéral hors de :root", () => {
    const horsRoot = css.replace(/:root\s*\{[\s\S]*?\n\}/g, "");
    expect(horsRoot.match(/#[0-9A-Fa-f]{3,8}\b|rgba?\(/g) ?? []).toEqual([]);
  });

  it("aucune font-size sous 12 px", () => {
    expect(css.match(/font-size:\s*(?:9|10|11)(?:\.\d+)?px/g) ?? []).toEqual([]);
  });
});

describe("charte #48 — parité config.py <-> theme.js::C <-> :root", () => {
  const roles = [
    ["bg", "COLOR_BG", "bg", "--bg"],
    ["card", "COLOR_CARD", "card", "--card"],
    ["border", "COLOR_BORDER", "border", "--border"],
    ["accent", "COLOR_ACCENT", "accent", "--accent"],
    ["good", "COLOR_GOOD", "good", "--good"],
    ["good_bg", "COLOR_GOOD_BG", "goodBg", "--good-bg"],
    ["bad", "COLOR_BAD", "bad", "--bad"],
    ["bad_bg", "COLOR_BAD_BG", "badBg", "--bad-bg"],
    ["neutral", "COLOR_NEUTRAL", "neutral", "--neutral"],
    ["text", "COLOR_TEXT", "text", "--text-soft"],
  ];

  for (const [role, pyName, jsKey, cssVar] of roles) {
    it(`${role} : même valeur dans les trois sources`, () => {
      const py = parsePyColor(pyName);
      const js = parseJsColor(jsKey);
      const cssValue = root[cssVar];
      expect(cssValue, `${cssVar} absent de :root`).toBeTruthy();
      expect(norm(js), `C.${jsKey} vs ${pyName}`).toBe(norm(py));
      expect(norm(cssValue), `${cssVar} vs C.${jsKey}`).toBe(norm(js));
    });
  }

  it("l'encre principale (--text) reste le miroir de COLOR_INK", () => {
    expect(norm(root["--text"])).toBe(norm(parsePyColor("COLOR_INK")));
  });

  it("palette catégorielle des indices (#53) : 10 teintes en parité triple", () => {
    const py = [...configSource.match(/^COLOR_SERIES\s*=\s*\(([\s\S]*?)\n\)/m)?.[1].matchAll(/#[0-9A-Fa-f]{6}/g) ?? []].map(
      (m) => norm(m[0]),
    );
    expect(py).toHaveLength(10);
    expect(themeSource).toMatch(/series:\s*\[[\s\S]*?\]/);
    const jsMatch = themeSource.match(/series:\s*\[([\s\S]*?)\]/);
    const js = [...(jsMatch?.[1].matchAll(/#[0-9A-Fa-f]{6}/g) ?? [])].map((m) => norm(m[0]));
    expect(js).toHaveLength(10);
    for (let i = 0; i < 10; i++) {
      const cssVar = `--series-${i + 1}`;
      expect(js[i], `C.series[${i}] vs COLOR_SERIES`).toBe(py[i]);
      expect(root[cssVar], `${cssVar} vs C.series[${i}]`).toBe(js[i]);
    }
  });

  it("C porte la palette et les polices de la charte", () => {
    expect(parseJsColor("ma1")).toBe("#55566E");
    expect(parseJsColor("ma2")).toBe("#1A1A2E");
    expect(parseJsColor("mauve")).toBe("#E4CBEE");
    expect(parseJsColor("mauveInk")).toBe("#9550B4");
    expect(parseJsColor("mauveSoft")).toBe("#F4E9F8");
    expect(parsePyColor("COLOR_MAUVE_SOFT")).toBe("#F4E9F8");
    expect(parseJsColor("peche")).toBe("#F9D2B4");
    expect(parseJsColor("pecheInk")).toBe("#C9611E");
    expect(parseJsColor("valo")).toBe("#C9611E");
    expect(parseJsColor("teal")).toBe("#0D7A70");
    expect(themeSource).toMatch(/fontNum:\s*"Oswald, Inter, sans-serif"/);
    expect(themeSource).toMatch(/fontText:\s*"Inter, sans-serif"/);
  });
});
