import { expect, test } from "@playwright/test";

// Colonne de lecture du Résumé (suite #48) : chiffres principaux à côté du
// graphe, « i » explicatifs repliés, bascule de place persistée et recalcul
// live de l'écart-type au changement de période.

async function loadResume(page) {
  await page.goto("/#RI.PA/resume");
  await expect(page.locator(".header")).toBeVisible({ timeout: 30_000 });
  await expect
    .poll(async () => page.locator("#chart .scatterlayer .trace").count(), { timeout: 30_000 })
    .toBeGreaterThan(0);
}

test("colonne de lecture : les quatre chiffres et la liste sont affichés", async ({ page }) => {
  await loadResume(page);
  const aside = page.locator(".hero-read");
  await expect(aside).toBeVisible();
  await expect(aside.locator(".hero-read-card[data-card='perf']")).toContainText("Performance passée");
  await expect(aside.locator(".hero-read-card[data-card='ecart']")).toContainText("Écart-type");
  await expect(aside.locator(".hero-read-card[data-card='distance']")).toContainText("Distance à la droite");
  await expect(aside.locator(".hero-read-card[data-card='potential']")).toContainText(
    "Potentiel / an · 5 ans",
  );
  for (const id of ["perf", "ecart", "distance", "potential"]) {
    await expect(aside.locator(`.hero-read-card[data-card='${id}'] .hero-read-value`)).not.toHaveText("—");
  }
  // Le Potentiel 10 ans vit sous le Potentiel 5 ans (toujours).
  await expect(aside.locator(".hero-read-card[data-card='potential']")).toContainText("10 ans :");
  // Plus de bande verdict séparée, plus de règle des zones, plus de section Indicateurs.
  await expect(page.locator(".verdict-band")).toHaveCount(0);
  await expect(page.locator(".hero-zones")).toHaveCount(0);
  await expect(page.locator(".section > h2", { hasText: "Indicateurs" })).toHaveCount(0);
  // Le défilement révèle la colonne (les valeurs restent dans le DOM).
  await page.evaluate(() => window.scrollTo(0, 20));
  await expect(aside).toHaveClass(/is-revealed/);
});

test("colonne de lecture : le « i » ouvre puis referme son texte, un seul à la fois", async ({ page }) => {
  await loadResume(page);
  await page.evaluate(() => window.scrollTo(0, 20));
  const ecart = page.locator(".hero-read-card[data-card='ecart']");
  const btn = ecart.locator(".hero-info-btn");
  await expect(btn).toHaveAttribute("aria-label", "Qu'est-ce que c'est ?");
  await expect(btn).toHaveAttribute("aria-expanded", "false");
  await btn.click();
  await expect(btn).toHaveAttribute("aria-expanded", "true");
  await expect(ecart.locator(".hero-read-info")).toBeVisible();
  await expect(ecart.locator(".hero-read-info")).toContainText("bande ±1σ");
  await btn.click();
  await expect(btn).toHaveAttribute("aria-expanded", "false");
  await expect(ecart.locator(".hero-read-info")).toBeHidden();

  const dist = page.locator(".hero-read-card[data-card='distance']");
  await dist.locator(".hero-info-btn").click();
  await expect(dist.locator(".hero-read-info")).toBeVisible();
  await expect(dist.locator(".hero-read-info")).toContainText("tendance de fond");

  const perf = page.locator(".hero-read-card[data-card='perf']");
  await perf.locator(".hero-info-btn").click();
  await expect(dist.locator(".hero-read-info")).toBeHidden();
  await expect(perf.locator(".hero-read-info")).toBeVisible();
  await expect(perf.locator(".hero-read-info")).toContainText("dividendes réinvestis");

  await page.keyboard.press("Escape");
  await expect(perf.locator(".hero-read-info")).toBeHidden();
  await expect(perf.locator(".hero-info-btn")).toHaveAttribute("aria-expanded", "false");
});

test("colonne de lecture : la bascule « dessous » place la colonne sous le graphe et persiste", async ({
  page,
}) => {
  await loadResume(page);
  const aside = page.locator(".hero-read");
  const chart = page.locator(".hero-chart-row");
  await expect(page.locator("[data-kpi-layout='side']")).toHaveAttribute("aria-pressed", "true");
  const sideAside = await aside.boundingBox();
  const sideChart = await chart.boundingBox();
  expect(sideAside.x).toBeGreaterThan(sideChart.x + sideChart.width - 1);
  const plotWidth = () => page.evaluate(() => {
    const gd = document.getElementById("chart");
    return gd?._fullLayout?.width || gd?.querySelector(".main-svg")?.getBoundingClientRect().width || 0;
  });
  const sidePlotWidth = await plotWidth();

  await page.locator("[data-kpi-layout='below']").click();
  await expect(page.locator("[data-kpi-layout='below']")).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("[data-kpi-layout='side']")).toHaveAttribute("aria-pressed", "false");
  const belowAside = await aside.boundingBox();
  const belowChart = await chart.boundingBox();
  expect(belowAside.y).toBeGreaterThan(belowChart.y + belowChart.height - 1);
  // Le graphe est redimensionné sur la largeur pleine de la carte, et Plotly a
  // réellement reflowé (pas seulement le conteneur CSS).
  await expect.poll(async () => (await chart.boundingBox()).width).toBeGreaterThan(sideChart.width + 10);
  await expect.poll(plotWidth).toBeGreaterThan(sidePlotWidth + 10);
  // La liste occupe la largeur de la rangée sous les quatre cartes.
  const list = await page.locator(".hero-read-list").boundingBox();
  expect(list.width).toBeGreaterThan(belowAside.width - 2);

  await page.reload();
  await expect(page.locator(".header")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("[data-kpi-layout='below']")).toHaveAttribute("aria-pressed", "true");
  await expect
    .poll(async () => {
      const a = await page.locator(".hero-read").boundingBox();
      const c = await page.locator(".hero-chart-row").boundingBox();
      return c && a ? a.y > c.y + c.height - 1 : false;
    })
    .toBe(true);
  expect(await page.evaluate(() => localStorage.getItem("obole.resume.kpiLayout"))).toBe("below");
});

test("colonne de lecture : changer de période met à jour l'écart-type affiché", async ({ page }) => {
  await loadResume(page);
  await page.evaluate(() => window.scrollTo(0, 20));
  const val = page.locator(".hero-read-card[data-card='ecart'] .hero-read-value");
  await expect(val).not.toHaveText("—");
  const before = (await val.innerText()).trim();
  await page.locator(".hero-chart-row .period .ds-min").evaluate((el) => {
    el.value = "0";
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await expect.poll(async () => (await val.innerText()).trim()).not.toBe(before);
  // Le changement de période ne rejoue pas l'arrivée au défilement.
  await expect(page.locator(".hero-read")).toHaveClass(/is-revealed/);
});
