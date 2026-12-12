import { expect, test } from "@playwright/test";

// Calendrier (#47) : espace du rail, vue liste (défaut) puis grille mensuelle,
// et retour à la liste. `/api/calendar` est intercepté : aucun test ne dépend
// du réseau ni de la base réelle. `/api/stock` est coupé sur le seul clic
// d'événement (on vérifie la navigation, pas la fiche).

function iso(offsetDays) {
  const day = new Date();
  day.setDate(day.getDate() + offsetDays);
  const month = String(day.getMonth() + 1).padStart(2, "0");
  const date = String(day.getDate()).padStart(2, "0");
  return `${day.getFullYear()}-${month}-${date}`;
}

function event(overrides) {
  return {
    name: "Société",
    past: false,
    amount_per_share: null,
    amount_note: null,
    held_qty: 0,
    expected_total: null,
    currency: "EUR",
    in_lists: ["watchlist"],
    ...overrides,
  };
}

const TODAY = iso(0);
const SOON = iso(10);
const PAST = iso(-5);

const PAYLOAD = {
  events: [
    event({
      date: PAST,
      ticker: "MC.PA",
      name: "LVMH",
      kind: "ex_dividend",
      past: true,
      amount_per_share: 7.5,
      amount_note: "dernier versé",
    }),
    event({
      date: TODAY,
      ticker: "RI.PA",
      name: "Pernod Ricard",
      kind: "earnings",
      in_lists: ["portefeuille", "watchlist"],
    }),
    event({
      date: TODAY,
      ticker: "AI.PA",
      name: "Air Liquide",
      kind: "dividend_payment",
      amount_per_share: 2,
      amount_note: "dernier versé",
      held_qty: 10,
      expected_total: 20,
      in_lists: ["portefeuille"],
    }),
    event({
      date: SOON,
      ticker: "OR.PA",
      name: "L'Oréal",
      kind: "ex_dividend",
      amount_per_share: 4,
      amount_note: "dernier versé",
    }),
  ],
  warnings: ["BAD.PA : Ticker introuvable"],
  window: { start: iso(-28), end: iso(180) },
};

async function routeCalendar(page) {
  const calls = [];
  await page.route(/\/api\/calendar/, (route) => {
    calls.push(route.request().url());
    return route.fulfill({ json: PAYLOAD });
  });
  return calls;
}

test("calendrier : ouverture, liste groupée, grille et retour à la liste", async ({ page }) => {
  const calls = await routeCalendar(page);
  await page.goto("/");

  await page.locator(".app-rail-btn[data-space='calendar']").click();
  const vue = page.locator(".app-view.view-calendar");
  await expect(vue).toBeVisible();
  await expect(vue.locator("h3")).toHaveText("Calendrier");
  // Un espace est une page : aucune croix de fermeture.
  await expect(vue.locator(".view-head button", { hasText: "✕" })).toHaveCount(0);
  // La fenêtre vient de config.py via /api/meta : aucun seuil dans le JS.
  await expect(vue.locator(".cal-window-hint")).toContainText("28 jours passés");
  await expect(vue.locator(".cal-window-hint")).toContainText("180 jours à venir");
  // Avertissement d'un ticker ignoré, jamais un crash.
  await expect(vue.locator(".cal-warnings")).toContainText("BAD.PA");

  // Liste (défaut) : un bloc par date, le passé marqué, le montant nommé.
  await expect(vue.locator(".cal-list")).toBeVisible();
  await expect(vue.locator(".cal-day")).toHaveCount(3);
  await expect(vue.locator(".cal-day-past .cal-past-mark")).toHaveText("passé");
  await expect(vue.locator(".cal-event", { hasText: "RI.PA" }).locator(".cal-kind")).toHaveText(
    "Résultat",
  );
  await expect(vue.locator(".cal-event", { hasText: "AI.PA" })).toContainText(
    "2 EUR / action (dernier versé) · 20 EUR attendus",
  );

  // Grille : le mois courant, mêmes événements que la liste.
  await vue.locator(".cal-view-toggle button", { hasText: "Grille" }).click();
  const grid = vue.locator(".cal-grid");
  await expect(grid).toBeVisible();
  await expect(vue.locator(".cal-list")).toBeHidden();
  await expect(vue.locator(".cal-cell-today")).toHaveCount(1);
  await expect(grid.locator(".cal-chip", { hasText: "RI.PA" })).toBeVisible();
  await expect(grid.locator(".cal-chip", { hasText: "AI.PA" })).toBeVisible();
  await expect(grid.locator(".cal-dow")).toHaveCount(7);

  // Navigation mois précédent / suivant : le libellé change puis revient.
  const label = vue.locator(".cal-grid-month");
  const current = await label.textContent();
  await vue.getByRole("button", { name: "Mois précédent" }).click();
  await expect(label).not.toHaveText(current);
  await vue.getByRole("button", { name: "Mois suivant" }).click();
  await expect(label).toHaveText(current);

  // Retour à la liste : les mêmes trois jours.
  await vue.locator(".cal-view-toggle button", { hasText: "Liste" }).click();
  await expect(vue.locator(".cal-list")).toBeVisible();
  await expect(vue.locator(".cal-day")).toHaveCount(3);

  // « Inclure mes indices » relance la requête avec le drapeau.
  await vue.locator(".cal-indices input").check();
  await expect.poll(() => calls.some((url) => url.includes("indices=1"))).toBe(true);

  // Échap revient à Analyse, comme tout espace.
  await page.keyboard.press("Escape");
  await expect(vue).toBeHidden();
  await expect(page.locator(".app-view.view-analyse")).toBeVisible();
});

test("calendrier : un clic ouvre la fiche, le retour rouvre le calendrier", async ({ page }) => {
  await routeCalendar(page);
  // Pas de réseau pour ce clic : on vérifie la navigation, pas la fiche. La
  // réponse est retenue derrière une porte pour lire la section demandée AVANT
  // que l'échec ne l'efface.
  const gates = new Map();
  await page.route(/\/api\/stock\/(RI|AI)\.PA$/, async (route) => {
    const ticker = decodeURIComponent(route.request().url().split("/").pop());
    await new Promise((resolve) => gates.set(ticker, resolve));
    return route.fulfill({ status: 500, json: { detail: "stub e2e" } });
  });
  const pendingSection = () =>
    page.evaluate(() => window.Alpine.$data(document.querySelector(".wrap"))._pendingSection);

  await page.goto("/");
  await page.locator(".app-rail-btn[data-space='calendar']").click();
  const vue = page.locator(".app-view.view-calendar");
  await expect(vue.locator(".cal-day")).toHaveCount(3);

  // On quitte en grille : le retour doit retrouver cet état, et un événement de
  // la grille s'ouvre comme celui de la liste.
  await vue.locator(".cal-view-toggle button", { hasText: "Grille" }).click();
  await expect(vue.locator(".cal-grid")).toBeVisible();

  // Résultat : la fiche est demandée sur l'onglet « Résultats ». On prouve la
  // section DEMANDÉE (le rendu de section est couvert par sections.test.js) et
  // l'effacement de la demande après l'échec, pour qu'une recherche suivante
  // ne l'applique pas.
  await vue.locator(".cal-chip", { hasText: "RI.PA" }).click();
  await expect(vue).toBeHidden();
  await expect(page.locator(".app-view.view-analyse")).toBeVisible();
  await expect.poll(pendingSection).toBe("resultats");
  await expect(page.locator(".searchbar input.search-input")).toHaveValue("RI.PA");
  await expect(
    page.locator(".searchbar .btn.ghost", { hasText: "Retour à « Calendrier »" }),
  ).toBeVisible();
  await expect.poll(() => gates.has("RI.PA")).toBe(true);
  gates.get("RI.PA")();
  await expect.poll(pendingSection).toBeNull();

  // Retour : le calendrier retrouve la grille, où un dividende demande
  // « Dividende » et non « Thèse & Société ».
  await page.locator(".searchbar .btn.ghost", { hasText: "Retour à « Calendrier »" }).click();
  await expect(vue).toBeVisible();
  await expect(vue.locator(".cal-grid")).toBeVisible();
  await vue.locator(".cal-chip", { hasText: "AI.PA" }).click();
  await expect(vue).toBeHidden();
  await expect.poll(pendingSection).toBe("dividende");
  await expect.poll(() => gates.has("AI.PA")).toBe(true);
  gates.get("AI.PA")();
  await expect.poll(pendingSection).toBeNull();
});
