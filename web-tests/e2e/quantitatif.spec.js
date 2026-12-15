import { expect, test } from "@playwright/test";

// Chantier Quantitatif : la section est pilotée par la taxonomie config.QUANT_GROUPS.
// On vérifie le rendu RÉEL (pas seulement les titres) : pastilles de dernière
// valeur, échelle temporelle honnête, et comparateur multi-métriques.

test("section Quantitatif : dernière valeur en tête des graphes", async ({ page }) => {
  await page.goto("/#RI.PA/quantitatif");
  await expect(page.locator(".header")).toBeVisible();

  // Une valeur de tête par métrique tracée : le chiffre Oswald 300 et son
  // unité en encre douce, avec la polarité portée par le point de 6 px.
  const leads = page.locator(".card-lead .lead-item");
  await expect(leads.first()).toBeVisible();
  expect(await leads.count()).toBeGreaterThan(5);
  // Métriques de BILAN seulement : Yahoo ne fournit pas toujours le compte de
  // résultat d'un titre (RI.PA, décembre 2026 : CA, marges et EBITDA absents
  // par intermittence). Le test vérifie le rendu, pas la disponibilité de la source.
  await expect(leads.filter({ hasText: "ROE" }).first()).toBeVisible();
  await expect(leads.filter({ hasText: "ROIC" }).first()).toBeVisible();

  // La puce de couverture dit la vérité sur l'axe (une série courte = peu d'années).
  await expect(page.locator(".card-span").filter({ hasText: "ans" }).first()).toBeVisible();
});

test("section Quantitatif : comparateur multi-métriques en base 100", async ({ page }) => {
  await page.goto("/#RI.PA/quantitatif");
  await expect(page.locator(".header")).toBeVisible();

  // Le sélecteur de métriques est présent (le graphe n'apparaît qu'à la sélection).
  await expect(page.locator(".compare-picker")).toBeVisible();
  await expect(page.locator(".compare-chip").first()).toBeVisible();

  // Sélection de 2 métriques -> le graphe est tracé (légende + traces). On prend
  // les deux premières puces proposées plutôt que des noms figés : la liste suit
  // ce que Yahoo fournit (le compte de résultat de RI.PA manque par moments).
  const cmp = page.locator("#compare-chart");
  const chips = page.locator(".compare-chip");
  expect(await chips.count()).toBeGreaterThanOrEqual(2);
  await chips.nth(0).click();
  await chips.nth(1).click();
  await expect(cmp).toBeVisible();
  await expect
    .poll(async () => cmp.locator(".legend .legendtext").count(), { timeout: 20_000 })
    .toBe(2);
  await expect
    .poll(async () => cmp.locator(".scatterlayer .trace").count(), { timeout: 20_000 })
    .toBeGreaterThan(0);
});
