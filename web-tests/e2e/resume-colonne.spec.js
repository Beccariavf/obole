import { expect, test } from "@playwright/test";

// Colonne de lecture du Résumé (suite #48) : chiffres principaux à côté du
// graphe, « i » explicatifs repliés, colonne compacte calée sur la hauteur du
// graphe et recalcul live de l'écart-type au changement de période.

async function waitResume(page) {
  await expect(page.locator(".header")).toBeVisible({ timeout: 30_000 });
  await expect
    .poll(async () => page.locator("#chart .scatterlayer .trace").count(), { timeout: 30_000 })
    .toBeGreaterThan(0);
}

async function loadResume(page) {
  await page.goto("/#RI.PA/resume");
  await waitResume(page);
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

const measureColumn = () => {
  const a = document.querySelector(".hero-read").getBoundingClientRect();
  const c = document.querySelector(".hero-chart-row").getBoundingClientRect();
  const chart = document.getElementById("chart").getBoundingClientRect();
  const period = document.querySelector(".hero-period-row").getBoundingClientRect();
  const rows = [...document.querySelectorAll(".hero-list-row")];
  const cards = [...document.querySelectorAll(".hero-read-card")];
  const overlaps = [...document.querySelectorAll(".hero-read-value-row")].filter((row) => {
    const chip = row.querySelector(".hero-read-chip").getBoundingClientRect();
    const values = [...row.querySelectorAll(".hero-read-value, .hero-read-unit")];
    return values.some((el) => {
      const r = el.getBoundingClientRect();
      return Math.min(r.right, chip.right) - Math.max(r.left, chip.left) > 1
        && Math.min(r.bottom, chip.bottom) - Math.max(r.top, chip.top) > 1;
    });
  }).length;
  return {
    topA: a.top,
    bottomA: a.bottom,
    topC: c.top,
    bottomC: c.bottom,
    chartRowHeight: c.height,
    chartHeight: chart.height,
    periodHeight: period.height,
    periodGap: period.top - chart.bottom,
    collapsed: document.documentElement.classList.contains("rail-collapsed"),
    rowOverflow: rows.filter((r) => r.scrollHeight > r.clientHeight + 1).length,
    cardOverflow: cards.filter(
      (e) => e.scrollHeight > e.clientHeight + 1 || e.scrollWidth > e.clientWidth + 1,
    ).length,
    valueOverlaps: overlaps,
    docOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
  };
};

test("colonne de lecture : compacte et calée sur la hauteur du graphe, rail ouvert ou replié", async ({
  page,
}) => {
  const sizes = [
    { width: 1280, height: 800 },
    { width: 1440, height: 900 },
    { width: 1680, height: 1050 },
  ];
  for (let i = 0; i < sizes.length; i++) {
    await page.setViewportSize(sizes[i]);
    if (i === 0) await loadResume(page);
    else {
      await page.reload();
      await waitResume(page);
    }
    await page.evaluate(() => window.scrollTo(0, 20));
    await expect(page.locator(".hero-read")).toHaveClass(/is-revealed/);
    // Une seule disposition : plus aucun bouton de bascule.
    await expect(page.locator("[data-kpi-layout]")).toHaveCount(0);

    const measure = () => page.evaluate(measureColumn);

    for (const collapsed of [false, true]) {
      if (collapsed) {
        await page.getByRole("button", { name: "Masquer le menu" }).click();
        await expect.poll(async () => (await measure()).collapsed).toBe(true);
      }
      await expect
        .poll(async () => {
          const m = await measure();
          return Math.max(
            Math.abs(m.topA - m.topC),
            Math.abs(m.bottomA - m.bottomC),
          );
        })
        .toBeLessThanOrEqual(1);
      const m = await measure();
      const label = `${sizes[i].width}×${sizes[i].height} rail ${collapsed ? "replié" : "ouvert"}`;
      expect(Math.abs(m.topA - m.topC), label).toBeLessThanOrEqual(1);
      expect(m.bottomA, label).toBeLessThanOrEqual(m.bottomC + 1);
      expect(m.bottomA, label).toBeGreaterThanOrEqual(m.bottomC - 1);
      // Le bloc graphe n'est pas étiré : le curseur reste collé au tracé.
      expect(m.chartRowHeight, label).toBeLessThanOrEqual(
        m.chartHeight + m.periodHeight + 9,
      );
      expect(m.periodGap, label).toBeLessThanOrEqual(9);
      expect(m.periodGap, label).toBeGreaterThanOrEqual(7);
      // Aucun débordement interne ni chevauchement valeur/pastille.
      expect(m.rowOverflow, label).toBe(0);
      expect(m.cardOverflow, label).toBe(0);
      expect(m.valueOverlaps, label).toBe(0);
      expect(m.docOverflow, label).toBe(false);
    }

    // Un « i » ouvert peut faire dépasser la colonne, jamais étirer le graphe.
    const before = await measure();
    await page.locator(".hero-read-card[data-card='perf'] .hero-info-btn").click();
    await expect(page.locator(".hero-read-card[data-card='perf'] .hero-read-info")).toBeVisible();
    const open = await measure();
    expect(Math.abs(open.chartRowHeight - before.chartRowHeight)).toBeLessThanOrEqual(1);
    expect(Math.abs(open.periodGap - before.periodGap)).toBeLessThanOrEqual(1);
    await page.keyboard.press("Escape");
    await expect(page.locator(".hero-read-card[data-card='perf'] .hero-read-info")).toBeHidden();

    await page.getByRole("button", { name: "Afficher le menu" }).click();
    await expect.poll(async () => (await measure()).collapsed).toBe(false);
  }
});

test("colonne de lecture : un ratio tient dans la hauteur du graphe, sans débordement de liste", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  const search = page.locator(".searchbar .search-wrap input.search-input");
  await search.fill("CW8.PA / SPY");
  await search.press("Enter");
  await waitResume(page);
  await expect(page.locator(".hero-read-list .hero-list-row").first()).toBeVisible();
  await expect(page.locator(".hero-list-row", { hasText: "Corrélation" })).toHaveAttribute(
    "title",
    /Corrélation \(A ~ B\) — /,
  );
  await page.evaluate(() => window.scrollTo(0, 20));
  await expect(page.locator(".hero-read")).toHaveClass(/is-revealed/);
  await expect
    .poll(async () => {
      const m = await page.evaluate(measureColumn);
      return Math.max(Math.abs(m.topA - m.topC), Math.abs(m.bottomA - m.bottomC));
    })
    .toBeLessThanOrEqual(1);
  const m = await page.evaluate(measureColumn);
  expect(m.periodGap).toBeLessThanOrEqual(9);
  expect(m.rowOverflow).toBe(0);
  expect(m.cardOverflow).toBe(0);
  expect(m.valueOverlaps).toBe(0);
});

test("colonne de lecture : repli responsive sans chevauchement de la pastille", async ({ page }) => {
  const widths = [600, 320];
  for (let i = 0; i < widths.length; i++) {
    const width = widths[i];
    await page.setViewportSize({ width, height: 800 });
    if (i === 0) await loadResume(page);
    else {
      await page.reload();
      await waitResume(page);
    }
    await page.evaluate(() => window.scrollTo(0, 20));
    await expect(page.locator(".hero-read")).toHaveClass(/is-revealed/);
    // Cas le plus long prévu par la configuration (libellé et valeur).
    await page.evaluate(() => {
      const dist = document.querySelector(".hero-read-card[data-card='distance']");
      dist.querySelector(".hero-read-value").textContent = "\u221212,34";
      dist.querySelector(".hero-read-chip span:last-child").textContent = "Légèrement sous-cotée";
    });
    const m = await page.evaluate(measureColumn);
    const label = `${width} px`;
    expect(m.rowOverflow, label).toBe(0);
    expect(m.cardOverflow, label).toBe(0);
    expect(m.valueOverlaps, label).toBe(0);
    expect(m.docOverflow, label).toBe(false);
  }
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
