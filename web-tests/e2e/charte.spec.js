import { expect, test } from "@playwright/test";

// Charte #48 : les polices vendorisées (Oswald, Instrument Serif) sont servies
// localement, aucune requête ne sort de 127.0.0.1 et Oswald est bien chargée.
test("charte : polices locales et aucune requête hors 127.0.0.1", async ({ page }) => {
  const requetesExternes = [];
  page.on("request", (req) => {
    const url = new URL(req.url());
    if (["http:", "https:"].includes(url.protocol) && url.hostname !== "127.0.0.1") {
      requetesExternes.push(req.url());
    }
  });

  await page.goto("/#RI.PA");
  await expect(page.locator(".header")).toBeVisible({ timeout: 30_000 });

  // Attend que les fontes déclarées soient effectivement chargées.
  const polices = await page.evaluate(async () => {
    await document.fonts.ready;
    const cs = getComputedStyle(document.querySelector(".hero-read-card.is-perf .hero-read-value"));
    return {
      oswald: document.fonts.check("300 32px Oswald"),
      fontFamily: cs.fontFamily,
      fontWeight: cs.fontWeight,
      fontSize: cs.fontSize,
    };
  });
  expect(polices.oswald, "Oswald 300 doit être chargée").toBe(true);
  expect(polices.fontFamily).toContain("Oswald");
  expect(polices.fontWeight).toBe("300");
  // Colonne de lecture compacte du Résumé : chiffre-clé Oswald 300 32 px (charte #48 §1).
  expect(polices.fontSize).toBe("32px");
  expect(requetesExternes, "aucune requête ne doit sortir de 127.0.0.1").toEqual([]);
});
