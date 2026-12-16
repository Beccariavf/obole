import { expect, test } from "@playwright/test";
import { C } from "../../src/obole/web/theme.js";

// Règle de mesure du graphe héro (#35) : ce que les helpers purs
// (`measure.test.js`) ne peuvent pas voir — le geste RÉEL (clic droit maintenu)
// sur le graph-div, la géométrie de Plotly et le cycle de vie de la couche SVG.

async function loadHero(page, ticker) {
  await page.goto(`/#${encodeURIComponent(ticker)}`);
  await expect(page.locator(".header")).toBeVisible({ timeout: 30_000 });
  const chart = page.locator("#chart");
  await expect
    .poll(async () => chart.locator(".scatterlayer .trace").count(), { timeout: 30_000 })
    .toBeGreaterThan(0);
}

async function plotGeometry(page) {
  return page.evaluate(() => {
    const gd = document.getElementById("chart");
    const fl = gd._fullLayout;
    const r = gd.getBoundingClientRect();
    return { left: r.left, top: r.top, plotLeft: fl._size.l, plotTop: fl._size.t, plotW: fl._size.w, plotH: fl._size.h };
  });
}

// Clic droit maintenu de (fx1, fy1) à (fx2, fy2) dans la zone de tracé.
async function rightDrag(page, fx1, fy1, fx2, fy2) {
  // La mise en page du héro pousse le graphe sous le pli du viewport e2e : on
  // l'amène dans la zone visible avant de viser ses coordonnées.
  await page.locator("#chart").scrollIntoViewIfNeeded();
  const geo = await plotGeometry(page);
  const at = (fx, fy) => ({
    x: geo.left + geo.plotLeft + geo.plotW * fx,
    y: geo.top + geo.plotTop + geo.plotH * fy,
  });
  const a = at(fx1, fy1);
  const b = at(fx2, fy2);
  await page.mouse.move(a.x, a.y);
  await page.mouse.down({ button: "right" });
  await page.mouse.move(b.x, b.y, { steps: 10 });
  await page.mouse.up({ button: "right" });
  await page.waitForTimeout(120);
}

const labelText = (page) => page.locator(".measure-overlay .mea-text").allTextContents();

test("clic droit glissé : mesure A→B affichée en direct et conservée au relâchement", async ({
  page,
}) => {
  await loadHero(page, "RI.PA");
  await expect(page.locator(".measure-overlay")).toBeAttached();
  await rightDrag(page, 0.25, 0.5, 0.65, 0.4);

  // Le segment et ses deux marqueurs sont tracés.
  await expect(page.locator(".measure-overlay .mea-seg")).toHaveCount(1);
  await expect(page.locator(".measure-overlay .mea-dot")).toHaveCount(2);
  // L'étiquette porte une variation et une durée.
  const rows = await labelText(page);
  expect(rows.length).toBeGreaterThanOrEqual(5);
  expect(rows[0]).toMatch(/% · /);
  // Bleu ou rouge uniquement (charte) : jamais de vert.
  const stroke = await page.locator(".measure-overlay .mea-seg").getAttribute("stroke");
  expect([C.accent, C.bad]).toContain(stroke);

  // Échap efface la mesure posée.
  await page.keyboard.press("Escape");
  await expect(page.locator(".measure-overlay .mea-seg")).toHaveCount(0);
});

test("le menu contextuel natif est supprimé sur le graphe seulement", async ({ page }) => {
  await loadHero(page, "RI.PA");
  const result = await page.evaluate(() => {
    const fire = (el) => el.dispatchEvent(
      new MouseEvent("contextmenu", { bubbles: true, cancelable: true }),
    );
    return { chart: fire(document.getElementById("chart")), body: fire(document.body) };
  });
  // `dispatchEvent` renvoie false quand le défaut a été empêché.
  expect(result.chart, "menu natif bloqué sur #chart").toBe(false);
  expect(result.body, "menu natif intact ailleurs").toBe(true);
});

test("la mention suit la case « Dividendes réinvestis »", async ({ page }) => {
  await loadHero(page, "RI.PA");
  // La case est visuellement masquée dans sa pastille-interrupteur : on coche
  // en cliquant le libellé (comportement natif d'un <label>).
  await page.locator(".toggle-switch", { hasText: "Dividendes réinvestis" }).click();
  await expect
    .poll(() => page.evaluate(() => Alpine.$data(document.querySelector("[x-data]")).withDividends))
    .toBe(false);
  // Le redraw est déclenché par `$nextTick` : laisse la nouvelle géométrie se poser.
  await page.waitForTimeout(400);
  // `uncheck()` amène la case dans la vue (défilement) : on revient au graphe.
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(200);
  await rightDrag(page, 0.3, 0.5, 0.7, 0.4);
  const rows = await labelText(page);
  expect(rows.at(-1), "série brute affichée").toBe("brut");
});

test("après un redimensionnement, la mesure se projette sur la nouvelle géométrie", async ({
  page,
}) => {
  await loadHero(page, "RI.PA");
  // Le resize peut REMPLACER `_fullLayout` : sans rafraîchissement, le
  // glissement suivant snapperait sur la projection d'avant (dates fausses).
  const before = await page.evaluate(() => document.getElementById("chart")._fullLayout._size.w);
  await page.setViewportSize({ width: 980, height: 760 });
  await expect
    .poll(() => page.evaluate(() => document.getElementById("chart")._fullLayout._size.w))
    .not.toBe(before);
  await rightDrag(page, 0.3, 0.5, 0.8, 0.4);
  const check = await page.evaluate(() => {
    const d = Alpine.$data(document.querySelector("[x-data]"));
    const g = d._cursorGeom;
    const fl = document.getElementById("chart")._fullLayout;
    const expected = [0.3, 0.8].map((fx) => fl.xaxis.p2c(fl._size.w * fx));
    return {
      a: g.xms[d._measureA],
      b: g.xms[d._measureB],
      expected,
      step: g.xms[1] - g.xms[0],
    };
  });
  // Tolérance : un pas de série (le point le plus proche du pixel).
  expect(Math.abs(check.a - check.expected[0])).toBeLessThanOrEqual(check.step * 1.5);
  expect(Math.abs(check.b - check.expected[1])).toBeLessThanOrEqual(check.step * 1.5);
});

test("pointeur grossier : rien n'est activé (desktop uniquement)", async ({ page }) => {
  // Force la requête média tactile avant le chargement de l'app : le garde-fou
  // `coarsePointer` de cursor.js doit empêcher toute couche de mesure.
  await page.addInitScript(() => {
    const original = window.matchMedia.bind(window);
    window.matchMedia = (query) => (query === "(pointer: coarse)"
      ? { matches: true, media: query, onchange: null, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent() { return false; } }
      : original(query));
  });
  await loadHero(page, "RI.PA");
  await expect(page.locator(".measure-overlay")).toHaveCount(0);
  await rightDrag(page, 0.3, 0.5, 0.7, 0.4);
  await expect(page.locator(".measure-overlay")).toHaveCount(0);
});

test("après un zoom, la mesure se projette sur l'échelle VISIBLE", async ({ page }) => {
  await loadHero(page, "RI.PA");
  // Zoom pur (relayout) : la moitié gauche de la plage visible. La projection
  // pixel→date doit être rafraîchie, sinon le geste snapping retomberait sur
  // des dates d'avant zoom.
  const zoom = await page.evaluate(async () => {
    const gd = document.getElementById("chart");
    const ax = gd._fullLayout.xaxis;
    const [lo, hi] = ax.range.map((v) => (typeof v === "number" ? v : Date.parse(v)));
    const mid = lo + (hi - lo) / 2;
    await Plotly.relayout(gd, { "xaxis.range": [lo, mid] });
    return { lo, hi: mid };
  });
  await page.waitForTimeout(300);
  await rightDrag(page, 0.1, 0.5, 0.9, 0.5);
  const points = await page.evaluate(() => {
    const d = Alpine.$data(document.querySelector("[x-data]"));
    const g = d._cursorGeom;
    return { a: g.xms[d._measureA], b: g.xms[d._measureB] };
  });
  expect(points.a).toBeGreaterThanOrEqual(zoom.lo - 1);
  expect(points.b).toBeLessThanOrEqual(zoom.hi + 1);
});

test("un redessin efface la mesure ; un clic gauche aussi", async ({ page }) => {  await loadHero(page, "RI.PA");
  await rightDrag(page, 0.2, 0.5, 0.6, 0.5);
  await expect(page.locator(".measure-overlay .mea-seg")).toHaveCount(1);

  // Redessin (toggle « Dividendes réinvestis ») : la mesure est effacée, pas
  // reprojetée sur la nouvelle géométrie.
  await page.evaluate(() => {
    const d = Alpine.$data(document.querySelector("[x-data]"));
    d.withDividends = !d.withDividends;
    d.drawChart();
  });
  await expect(page.locator(".measure-overlay .mea-seg")).toHaveCount(0);

  // Deuxième mesure, puis clic gauche sur le graphe : effacée.
  await rightDrag(page, 0.3, 0.5, 0.7, 0.5);
  await expect(page.locator(".measure-overlay .mea-seg")).toHaveCount(1);
  const geo = await plotGeometry(page);
  await page.mouse.click(
    geo.left + geo.plotLeft + geo.plotW * 0.5,
    geo.top + geo.plotTop + geo.plotH * 0.5,
  );
  await expect(page.locator(".measure-overlay .mea-seg")).toHaveCount(0);
});
