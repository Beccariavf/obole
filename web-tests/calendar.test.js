import { describe, expect, it, vi } from "vitest";

import {
  CALENDAR_KINDS,
  buildMonthGrid,
  calendarKindLabel,
  calendarMixin,
  calendarSection,
  calendarWindowHint,
  groupEventsByDate,
  isoToday,
  monthLabel,
  shiftMonth,
} from "../src/obole/web/calendar.js";
import { applyMeta, CALENDAR } from "../src/obole/web/thresholds.js";
import { api } from "../src/obole/web/api.js";
import { metaFromConfig, readConfigSource } from "./helpers/load-app.js";

// Calendrier (#47) : les deux vues rendent les MÊMES événements (le serveur les
// trie une fois), et un clic ouvre la fiche sur la section de l'événement.

const EVENTS = [
  {
    date: "2026-06-15",
    ticker: "RI.PA",
    name: "Pernod Ricard",
    kind: "earnings",
    past: false,
    amount_per_share: null,
    amount_note: null,
    held_qty: 10,
    expected_total: null,
    currency: "EUR",
    in_lists: ["portefeuille", "watchlist"],
  },
  {
    date: "2026-06-15",
    ticker: "AI.PA",
    name: "Air Liquide",
    kind: "dividend_payment",
    past: false,
    amount_per_share: 1.5,
    amount_note: "dernier versé",
    held_qty: 4,
    expected_total: 6,
    currency: "EUR",
    in_lists: ["portefeuille"],
  },
  {
    date: "2026-06-02",
    ticker: "MC.PA",
    name: "LVMH",
    kind: "ex_dividend",
    past: true,
    amount_per_share: 7.5,
    amount_note: "dernier versé",
    held_qty: 0,
    expected_total: null,
    currency: "EUR",
    in_lists: ["watchlist"],
  },
  {
    date: "2026-07-03",
    ticker: "OR.PA",
    name: "L'Oréal",
    kind: "dividend_payment",
    past: false,
    amount_per_share: 4,
    amount_note: "dernier versé",
    held_qty: 0,
    expected_total: null,
    currency: "EUR",
    in_lists: ["indice"],
  },
];

function comp(overrides = {}) {
  return {
    ...calendarMixin,
    fmt: (v) => Number(v).toLocaleString("fr-FR", { maximumFractionDigits: 2 }),
    loadTicker: vi.fn(),
    data: null,
    _lastRef: "RI.PA",
    ...overrides,
  };
}

describe("calendrier — helpers purs", () => {
  it("regroupe par date sans réordonner, et marque un jour passé", () => {
    const groups = groupEventsByDate(EVENTS);
    expect(groups.map((g) => g.date)).toEqual([
      "2026-06-15",
      "2026-06-02",
      "2026-07-03",
    ]);
    expect(groups[0].events.map((e) => e.ticker)).toEqual(["RI.PA", "AI.PA"]);
    expect(groups[1].past).toBe(true);
    expect(groups[0].past).toBe(false);
  });

  it("la grille de juin 2026 place le 1er un lundi et garde sept colonnes", () => {
    const grid = buildMonthGrid({ year: 2026, month: 5 }, EVENTS, "2026-06-15");
    expect(grid.weekdays).toEqual(["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]);
    for (const week of grid.weeks) expect(week).toHaveLength(7);
    const cells = grid.weeks.flat();
    expect(cells[0]).toMatchObject({ date: "2026-06-01", day: 1, inMonth: true });
    expect(cells[29]).toMatchObject({ date: "2026-06-30", inMonth: true });
    expect(cells.every((c) => c.inMonth || c.date === "")).toBe(true);
    // Le 15 (résultat RI.PA + paiement AI.PA) porte bien les deux événements.
    const fifteenth = cells.find((c) => c.date === "2026-06-15");
    expect(fifteenth.today).toBe(true);
    expect(fifteenth.events.map((e) => e.ticker)).toEqual(["RI.PA", "AI.PA"]);
    // Le 2 juin est passé.
    expect(cells.find((c) => c.date === "2026-06-02").past).toBe(true);
  });

  it("la liste et la grille rendent le même nombre d'événements du mois", () => {
    // La grille ne montre que le mois courant ; la liste groupée du même mois
    // doit en compter exactement autant.
    const grid = buildMonthGrid({ year: 2026, month: 5 }, EVENTS, "2026-06-15");
    const inGrid = grid.weeks.flat().reduce((n, cell) => n + cell.events.length, 0);
    const inList = groupEventsByDate(EVENTS)
      .filter((g) => g.date.startsWith("2026-06"))
      .reduce((n, g) => n + g.events.length, 0);
    expect(inGrid).toBe(inList);
    expect(inGrid).toBe(3);
    // Le mois suivant porte le quatrième.
    const july = buildMonthGrid({ year: 2026, month: 6 }, EVENTS, "2026-06-15");
    expect(july.weeks.flat().reduce((n, cell) => n + cell.events.length, 0)).toBe(1);
  });

  it("chaque type ouvre la bonne section de la fiche", () => {
    expect(calendarSection("earnings")).toBe("resultats");
    expect(calendarSection("ex_dividend")).toBe("dividende");
    expect(calendarSection("dividend_payment")).toBe("dividende");
    expect(calendarKindLabel("earnings")).toBe("Résultat");
    expect(calendarKindLabel("inconnu")).toBe("Événement");
    expect(Object.keys(CALENDAR_KINDS).sort()).toEqual([
      "dividend_payment",
      "earnings",
      "ex_dividend",
    ]);
  });

  it("change de mois en traversant l'année, et nomme le mois en français", () => {
    expect(shiftMonth({ year: 2026, month: 0 }, -1)).toEqual({ year: 2025, month: 11 });
    expect(shiftMonth({ year: 2026, month: 11 }, 1)).toEqual({ year: 2027, month: 0 });
    expect(monthLabel({ year: 2026, month: 5 })).toBe("juin 2026");
  });

  it("la date du jour est locale, au format ISO", () => {
    expect(isoToday(new Date(2026, 0, 5))).toBe("2026-01-05");
    expect(isoToday(new Date(2026, 11, 31))).toBe("2026-12-31");
  });

  it("la fenêtre affichée vient de config.py via /api/meta", () => {
    applyMeta(metaFromConfig(readConfigSource()));
    expect(CALENDAR.past_days).toBe(28);
    expect(CALENDAR.future_days).toBe(180);
    expect(calendarWindowHint()).toBe("Fenêtre : 28 jours passés, 180 jours à venir.");
  });
});

describe("calendrier — mixin", () => {
  it("formate le montant, le total attendu et la provenance", () => {
    const c = comp();
    const payment = EVENTS[1];
    expect(c.calendarAmountLabel(payment)).toBe(
      "1,5 EUR / action (dernier versé) · 6 EUR attendus",
    );
    expect(c.calendarListsLabel(payment)).toBe("Portefeuille");
    expect(c.calendarListsLabel(EVENTS[0])).toBe("Portefeuille · Watchlist");
    expect(c.calendarListsLabel(EVENTS[3])).toBe("Indice");
    expect(c.calendarAmountLabel(EVENTS[0])).toBe(""); // un résultat n'a pas de montant
  });

  it("un clic ferme le calendrier et ouvre la fiche sur la bonne section", () => {
    for (const [kind, section] of [
      ["earnings", "resultats"],
      ["dividend_payment", "dividende"],
      ["ex_dividend", "dividende"],
    ]) {
      const c = comp();
      c.calendarOpen = true;
      c.openCalendarEvent({ ticker: "RI.PA", kind });
      expect(c.calendarOpen).toBe(false);
      expect(c.backTo).toEqual({ source: "calendar", name: "Calendrier" });
      expect(c._pendingSection).toBe(section);
      // Même ticker déjà ouvert : la section demandée doit quand même s'appliquer.
      expect(c._lastRef).toBeNull();
      expect(c.loadTicker).toHaveBeenCalledWith("RI.PA");
    }
  });

  it("une case cochée pendant le chargement relance la requête", async () => {
    // Sans file d'attente, `loadCalendar` rendait la main et la nouvelle valeur
    // de la case n'était jamais demandée : la vue restait sur l'ancien périmètre.
    const calls = [];
    let release;
    const gate = new Promise((resolve) => {
      release = resolve;
    });
    const spy = vi.spyOn(api, "calendar").mockImplementation((includeIndices) => {
      calls.push(includeIndices);
      return calls.length === 1 ? gate : Promise.resolve({ events: [], warnings: [] });
    });

    const c = comp({ metaReady: true });
    const first = c.loadCalendar();
    c.calendarIncludeIndices = true;
    await c.loadCalendar(); // en vol : la demande est mémorisée
    release({ events: [], warnings: [] });
    await first;

    await vi.waitFor(() => expect(calls).toEqual([false, true]));
    spy.mockRestore();
  });

  it("un événement sans ticker ne navigue pas", () => {
    const c = comp();
    c.calendarOpen = true;
    c.openCalendarEvent({});
    expect(c.loadTicker).not.toHaveBeenCalled();
    expect(c.calendarOpen).toBe(true);
  });
});
