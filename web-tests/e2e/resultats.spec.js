import { expect, test } from "@playwright/test";

// Partie « Résultats » (#46) dans Thèse & Société : la bande Suivi y est
// déplacée, les sources de la société se saisissent, la consigne se copie et
// l'historique déplie le markdown. Le test SÈME sa fiche via la route REST de
// semis (la CI part d'un checkout neuf, sans `cache.sqlite`) et restaure l'état.

// Période volontairement improbable : le test sème et supprime SA fiche, sans
// jamais toucher une publication réelle de l'utilisateur.
const PERIODE = "Q4 2098";

const SOURCES = [
  {
    type: "communique",
    title: "Communiqué annuel 2025",
    url: "https://exemple.fr/communique-2025",
    date: "2025-08-28",
  },
  {
    type: "presentation",
    title: "Présentation FY25",
    url: "https://exemple.fr/presentation-fy25",
    date: "2025-08-28",
  },
];

const CONTENU = [
  "## Ce qui a changé",
  "",
  "La marge opérationnelle progresse de 40 points de base.",
  "",
  "## Moteurs par segment",
  "",
  "Les spiritueux stratégiques portent la croissance.",
].join("\n");

test("Résultats : Suivi dans le bloc, sources, consigne copiée et historique (#46)", async ({
  page,
  request,
}) => {
  // --- semis / sauvegarde de l'état ---------------------------------------
  const avantSources = await request.get("/api/earnings/RI.PA/sources");
  const sourcesPrecedentes = avantSources.ok() ? await avantSources.json() : null;
  // La liste est la SEULE lecture par période : on y retrouve notre période
  // avant de la remplacer, pour la restaurer à l'identique en sortie.
  const avantFiches = await request.get("/api/earnings/RI.PA");
  const fiches = avantFiches.ok() ? await avantFiches.json() : [];
  const fichePrecedente = fiches.find((f) => f.period === PERIODE) || null;

  await request.put("/api/earnings/RI.PA/sources", {
    data: {
      ir_url: "https://exemple.fr/investisseurs",
      isin: "FR0000120693",
      lei: "52990012345678901234",
    },
  });
  await request.put(`/api/earnings/RI.PA/${encodeURIComponent(PERIODE)}`, {
    data: { published_on: "2098-11-05", content: CONTENU, sources: SOURCES },
  });

  try {
    await page.goto("/#RI.PA/resultats");
    await expect(page.locator(".header")).toBeVisible();

    // L'onglet « Résultats » est actif et porte la bande Suivi (une seule copie),
    // qui a quitté Thèse & Société.
    await expect(page.locator(".section-tab.active")).toHaveAttribute("data-section", "resultats");
    const bloc = page.locator("#resultats-section");
    await expect(bloc).toBeVisible();
    await expect(bloc.locator(".suivi-card")).toBeVisible();
    await expect(page.locator(".suivi-card")).toHaveCount(1);
    await expect(page.locator("#these-section .suivi-card")).toHaveCount(0);

    // Sources de la société : les valeurs enregistrées sont chargées.
    const sources = bloc.locator(".earnings-sources");
    await expect(sources).toBeVisible();
    await expect(sources.locator('input[aria-label="Site relations investisseurs"]')).toHaveValue(
      "https://exemple.fr/investisseurs",
    );
    await expect(sources.locator('input[aria-label="ISIN"]')).toHaveValue("FR0000120693");
    await expect(sources.locator('input[aria-label="LEI"]')).toHaveValue(
      "52990012345678901234",
    );

    // La consigne : on remplace la réponse réseau (aucune dépendance à yfinance)
    // et on capture le presse-papiers pour prouver que le texte copié est bien
    // celui de la route.
    await page.route("**/api/earnings/RI.PA/prompt", (route) =>
      route.fulfill({ json: { prompt: "CONSIGNE DE TEST #46" } }),
    );
    await page.evaluate(() => {
      window.__copie = null;
      Object.defineProperty(navigator, "clipboard", {
        configurable: true,
        value: {
          writeText: async (text) => {
            window.__copie = text;
          },
        },
      });
    });
    await bloc.locator("button", { hasText: "Copier la consigne" }).click();
    await expect(bloc.locator("button", { hasText: "Consigne copiée" })).toBeVisible();
    await expect
      .poll(() => page.evaluate(() => window.__copie))
      .toBe("CONSIGNE DE TEST #46");

    // Historique : période, date, sources en liens, dépliage du markdown.
    const historique = bloc.locator(".earnings-history");
    await expect(historique).toBeVisible();
    const ligne = historique.locator(".earnings-item", { hasText: PERIODE });
    await expect(ligne).toBeVisible();
    await expect(ligne.locator(".earnings-date")).toHaveText("2098-11-05");
    await expect(ligne.locator(".earnings-source")).toHaveCount(2);
    await expect(ligne.locator(".earnings-source").first()).toHaveAttribute(
      "href",
      SOURCES[0].url,
    );
    // Le corps n'est pas rendu avant le dépliage.
    await expect(ligne.locator(".earnings-body")).toHaveCount(0);
    await ligne.locator(".earnings-toggle").click();
    await expect(ligne.locator(".earnings-body")).toBeVisible();
    await expect(ligne.locator(".earnings-body h2").first()).toHaveText("Ce qui a changé");

    // Suppression : confirmation acceptée, la ligne disparaît.
    page.on("dialog", (dialog) => dialog.accept());
    await ligne.locator(".earn-remove").click();
    await expect(historique.locator(".earnings-item", { hasText: PERIODE })).toHaveCount(0);
    // Le `<p>` vide reste dans le DOM (x-show) : on vérifie le nombre réel de
    // lignes, pas la présence du texte masqué.
    await expect(historique.locator(".earnings-item")).toHaveCount(0);
    await expect(historique.locator(".earnings-steps")).toBeVisible();
  } finally {
    await page.unroute("**/api/earnings/RI.PA/prompt").catch(() => {});
    // Restauration du CONTENU, de la date et des sources de la fiche remplacée
    // (la ligne réinsérée reçoit un nouvel id, sans importance pour l'utilisateur).
    if (fichePrecedente) {
      await request.put(`/api/earnings/RI.PA/${encodeURIComponent(PERIODE)}`, {
        data: {
          published_on: fichePrecedente.published_on,
          content: fichePrecedente.content,
          sources: fichePrecedente.sources,
        },
      });
    } else {
      await request.delete(`/api/earnings/RI.PA/${encodeURIComponent(PERIODE)}`);
    }
    // Ne pas créer une ligne `company_sources` vide quand il n'y en avait pas :
    // on ne réécrit que si au moins une valeur existait.
    if (
      sourcesPrecedentes &&
      (sourcesPrecedentes.ir_url || sourcesPrecedentes.isin || sourcesPrecedentes.lei)
    ) {
      await request.put("/api/earnings/RI.PA/sources", {
        data: {
          ir_url: sourcesPrecedentes.ir_url,
          isin: sourcesPrecedentes.isin,
          lei: sourcesPrecedentes.lei,
        },
      });
    }
  }
});
