import { expect, test } from "@playwright/test";

// Graphe héro (suite #48) : les interrupteurs d'affichage vivent en tête de
// carte sur une seule ligne, le curseur de période est encadré de deux
// pastilles de dates et des réglages de régression, et le rail gauche se replie.

async function loadResume(page) {
  await page.goto("/#RI.PA/resume");
  await expect(page.locator(".header")).toBeVisible({ timeout: 30_000 });
  await expect
    .poll(async () => page.locator("#chart .scatterlayer .trace").count(), { timeout: 30_000 })
    .toBeGreaterThan(0);
}

test("les cinq interrupteurs d'affichage partagent le même haut et rien ne déborde", async ({
  page,
}) => {
  const labels = [
    "Dividendes réinvestis",
    "Moyennes mobiles",
    "Échelle log",
    "Événements",
    "Transactions",
  ];
  for (const w of [1440, 1366, 1280]) {
    await page.setViewportSize({ width: w, height: 900 });
    await loadResume(page);

    const boxes = [];
    for (const text of labels) {
      const box = await page.locator(".hero-toggles .toggle-switch", { hasText: text }).boundingBox();
      expect(box, `${w} px : interrupteur « ${text} » mesurable`).not.toBeNull();
      boxes.push(Math.round(box.y));
    }
    expect(new Set(boxes).size, `${w} px : hauts mesurés ${boxes.join("/")}`).toBe(1);
    await expect(page.locator(".hero-toggles .toggle-switch")).toHaveCount(5);
    await expect
      .poll(
        () => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1),
        { message: `${w} px : débordement horizontal` },
      )
      .toBe(true);
  }

  // À 1440 px, les outils tiennent sur la même ligne que les interrupteurs, y
  // compris avec les mois les plus longs.
  await page.setViewportSize({ width: 1440, height: 900 });
  await loadResume(page);
  const headToggles = await page.locator(".hero-toggles").boundingBox();
  const headTools = await page.locator(".hero-head-tools").boundingBox();
  expect(Math.abs(headTools.y - headToggles.y)).toBeLessThanOrEqual(1);
  expect(headTools.x).toBeGreaterThanOrEqual(headToggles.x + headToggles.width - 1);
  const headHeight = await page.locator(".hero-head").evaluate((e) => Math.round(e.getBoundingClientRect().height));
  await page.locator(".hero-period-range").evaluate((e) => {
    e.textContent = "21 sept. 2006 – 16 sept. 2026";
  });
  expect(
    await page.locator(".hero-head").evaluate((e) => Math.round(e.getBoundingClientRect().height)),
    "un libellé de dates long ne doit pas faire passer les outils à la ligne",
  ).toBe(headHeight);

  // Les deux boutons-icônes font 32 × 32 ; le nom accessible des événements
  // suit le compteur. La bascule de disposition de la colonne a disparu.
  await expect(page.locator("[data-kpi-layout]")).toHaveCount(0);
  for (const label of ["Exporter en CSV", "Événements"]) {
    const box = await page.getByRole("button", { name: label, exact: true }).boundingBox();
    expect(box, `bouton « ${label} » mesurable`).not.toBeNull();
    expect(Math.round(box.width)).toBe(32);
    expect(Math.round(box.height)).toBe(32);
  }
  await expect(page.locator(".hero-events-btn")).toHaveAttribute("aria-label", /^Événements/);
});

test("« Synchroniser la droite avec la période » est à droite du curseur, sur sa ligne", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loadResume(page);

  const period = await page.locator(".hero-period-row .period").boundingBox();
  const sync = await page
    .locator(".hero-reg-toggles .toggle-switch", { hasText: "Synchroniser la droite avec la période" })
    .boundingBox();
  expect(period).not.toBeNull();
  expect(sync).not.toBeNull();
  expect(sync.x).toBeGreaterThanOrEqual(period.x + period.width - 1);
  expect(Math.abs(sync.y - period.y)).toBeLessThanOrEqual(1);

  // Les deux pastilles de dates encadrent le curseur, au format français court.
  const chips = page.locator(".hero-date-chip");
  await expect(chips).toHaveCount(2);
  await expect(chips.first()).toHaveText(/^\d{2} \p{L}+\.? \d{4}$/u);
  await expect(chips.last()).toHaveText(/^\d{2} \p{L}+\.? \d{4}$/u);
  const debut = await chips.first().boundingBox();
  const fin = await chips.last().boundingBox();
  expect(debut.x + debut.width).toBeLessThanOrEqual(period.x + 1);
  expect(fin.x).toBeGreaterThanOrEqual(period.x + period.width - 1);

  // Le filet vertical sépare le curseur des interrupteurs de régression.
  const sep = await page.locator(".hero-period-sep").boundingBox();
  expect(sep.width).toBeGreaterThanOrEqual(1);
  expect(sep.x).toBeGreaterThanOrEqual(fin.x + fin.width - 1);
  // Le bloc historique des réglages séparés a disparu.
  await expect(page.locator(".hero-controls")).toHaveCount(0);
  await expect(page.locator(".hero-title")).toHaveCount(0);

  // À toutes les largeurs où la ligne se replie, le filet reste solidaire des
  // réglages (jamais orphelin en bout de la ligne des dates).
  const syncToggle = page.locator(".hero-reg-toggles .toggle-switch", {
    hasText: "Synchroniser la droite avec la période",
  });
  for (const [w, filetVisible] of [[760, true], [700, false], [600, false], [561, false], [390, false]]) {
    await page.setViewportSize({ width: w, height: 900 });
    if (filetVisible) {
      await expect
        .poll(async () => {
          const s = await page.locator(".hero-period-sep").boundingBox();
          const b = await syncToggle.boundingBox();
          return Math.abs((s.y + s.height / 2) - (b.y + b.height / 2));
        }, { message: `${w} px : filet solidaire des réglages` })
        .toBeLessThanOrEqual(1);
    } else {
      await expect(page.locator(".hero-period-sep")).toBeHidden();
    }
    await expect
      .poll(
        () => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1),
        { message: `${w} px : débordement horizontal` },
      )
      .toBe(true);
  }
});

test("le rail replié élargit le graphe, persiste au rechargement et se rouvre", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loadResume(page);

  const chartWidth = () =>
    page.evaluate(() => Math.round(document.querySelector("#chart").getBoundingClientRect().width));
  const plotWidth = () =>
    page.evaluate(() => {
      const gd = document.getElementById("chart");
      return Math.round(gd?._fullLayout?.width || gd?.querySelector(".main-svg")?.getBoundingClientRect().width || 0);
    });

  const avant = await chartWidth();
  const plotAvant = await plotWidth();
  const replier = page.getByRole("button", { name: "Masquer le menu" });
  await expect(replier).toBeVisible();
  await expect(replier).toHaveAttribute("aria-expanded", "true");
  await replier.click();

  await expect(page.locator(".app-rail")).toBeHidden();
  await expect.poll(chartWidth).toBeGreaterThan(avant + 40);
  await expect.poll(plotWidth).toBeGreaterThan(plotAvant + 40);
  expect(await page.evaluate(() => localStorage.getItem("obole.rail.collapsed"))).toBe("1");

  // Le bouton de réouverture reste en haut à gauche, sous --head-top, sans
  // recouvrir le champ de recherche.
  const rouvrir = page.getByRole("button", { name: "Afficher le menu" });
  await expect(rouvrir).toBeVisible();
  const m = await page.evaluate(() => {
    const box = (s) => document.querySelector(s).getBoundingClientRect();
    const cs = getComputedStyle(document.documentElement);
    return {
      headTop: parseFloat(cs.getPropertyValue("--head-top")),
      bouton: box(".rail-reopen"),
      champ: box(".search-input"),
      w: box(".rail-reopen").width,
      h: box(".rail-reopen").height,
    };
  });
  expect(m.bouton.top).toBeGreaterThanOrEqual(m.headTop - 1);
  expect(m.w).toBe(32);
  expect(m.h).toBe(32);
  expect(m.bouton.right).toBeLessThanOrEqual(m.champ.left + 1);

  await page.reload();
  await expect(page.locator(".header")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".app-rail")).toBeHidden();
  await expect.poll(chartWidth).toBeGreaterThan(avant + 40);

  await page.getByRole("button", { name: "Afficher le menu" }).click();
  await expect(page.locator(".app-rail")).toBeVisible();
  await expect(page.locator(".rail-reopen")).toBeHidden();
  await expect.poll(chartWidth).toBe(avant);
  expect(await page.evaluate(() => localStorage.getItem("obole.rail.collapsed"))).toBe("0");
});

test("basculer « Dividendes réinvestis » change la performance passée affichée", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loadResume(page);
  await page.evaluate(() => window.scrollTo(0, 20));

  const perf = page.locator(".hero-read-card[data-card='perf'] .hero-read-value");
  const avant = (await perf.innerText()).trim();
  expect(avant).toMatch(/%/);

  const sw = page.locator(".hero-toggles .toggle-switch", { hasText: "Dividendes réinvestis" });
  const box = sw.locator("input");
  await expect(box).toBeChecked();
  await sw.click();
  await expect(box).not.toBeChecked();
  await expect.poll(async () => (await perf.innerText()).trim()).not.toBe(avant);

  await sw.click();
  await expect(box).toBeChecked();
  await expect.poll(async () => (await perf.innerText()).trim()).toBe(avant);
});
