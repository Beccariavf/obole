// Obole — calendrier (#47) : résultats et dividendes à venir de mes valeurs.
//
// Le serveur fait tout le tri et le calcul (`GET /api/calendar`) : ce module ne
// que met en forme. Deux vues, les MÊMES événements :
//   - liste (défaut) : groupée par date, événements passés atténués ;
//   - grille : mois courant, navigation mois précédent / suivant.
// Un clic ouvre la fiche sur la section qui parle de l'événement : « Résultat »
// -> Thèse & Société, dividende -> Dividende.
//
// Aucune couleur de jugement : les badges par type d'événement viennent de la
// palette catégorielle (`design.md`), pas du bleu/rouge sémantique.
import { api } from "./api.js";
import { CALENDAR } from "./thresholds.js";

// --- Helpers purs (testés sans Alpine) --------------------------------------

const MONTHS = [
  "janvier",
  "février",
  "mars",
  "avril",
  "mai",
  "juin",
  "juillet",
  "août",
  "septembre",
  "octobre",
  "novembre",
  "décembre",
];
const WEEKDAYS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"];

export const CALENDAR_KINDS = {
  earnings: { label: "Résultat", short: "Rés." },
  ex_dividend: { label: "Détachement", short: "Dét." },
  dividend_payment: { label: "Paiement", short: "Paie" },
};

// Section de la fiche ouverte par un événement : un résultat se lit dans
// « Thèse & Société », un dividende dans « Dividende ».
export function calendarSection(kind) {
  return kind === "earnings" ? "resultats" : "dividende";
}

export function calendarKindLabel(kind) {
  return CALENDAR_KINDS[kind]?.label || "Événement";
}

export function calendarKindShort(kind) {
  return CALENDAR_KINDS[kind]?.short || "Év.";
}

// Date locale au format ISO (jamais UTC : un fuseau négatif décalerait le jour).
export function isoToday(now = new Date()) {
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

// Événements déjà triés par le serveur : on regroupe sans réordonner.
export function groupEventsByDate(events) {
  const groups = [];
  const index = new Map();
  for (const event of events || []) {
    const key = String(event.date || "");
    if (!index.has(key)) {
      const group = { date: key, past: false, events: [] };
      index.set(key, group);
      groups.push(group);
    }
    const group = index.get(key);
    group.events.push(event);
    if (event.past) group.past = true;
  }
  return groups;
}

export function monthLabel(cursor) {
  return `${MONTHS[cursor.month]} ${cursor.year}`;
}

export function shiftMonth(cursor, delta) {
  const total = cursor.year * 12 + cursor.month + delta;
  return { year: Math.floor(total / 12), month: ((total % 12) + 12) % 12 };
}

function isoDate(year, month, day) {
  const m = String(month + 1).padStart(2, "0");
  const d = String(day).padStart(2, "0");
  return `${year}-${m}-${d}`;
}

// Grille du mois (semaines commençant le lundi) : les cases hors mois restent
// présentes pour que la grille garde ses sept colonnes.
export function buildMonthGrid(cursor, events, today = isoToday()) {
  const byDate = new Map();
  for (const event of events || []) {
    const list = byDate.get(event.date);
    if (list) list.push(event);
    else byDate.set(event.date, [event]);
  }
  const first = new Date(cursor.year, cursor.month, 1);
  const offset = (first.getDay() + 6) % 7; // lundi = 0
  const daysInMonth = new Date(cursor.year, cursor.month + 1, 0).getDate();
  const weeks = [];
  let week = [];
  for (let i = 0; i < offset; i += 1) {
    week.push({ date: "", day: "", inMonth: false, past: false, today: false, events: [] });
  }
  for (let day = 1; day <= daysInMonth; day += 1) {
    const date = isoDate(cursor.year, cursor.month, day);
    week.push({
      date,
      day,
      inMonth: true,
      past: date < today,
      today: date === today,
      events: byDate.get(date) || [],
    });
    if (week.length === 7) {
      weeks.push(week);
      week = [];
    }
  }
  if (week.length) {
    while (week.length < 7) {
      week.push({ date: "", day: "", inMonth: false, past: false, today: false, events: [] });
    }
    weeks.push(week);
  }
  return { weeks, weekdays: WEEKDAYS };
}

export function calendarWindowHint() {
  if (!CALENDAR || !CALENDAR.past_days) return "";
  return `Fenêtre : ${CALENDAR.past_days} jours passés, ${CALENDAR.future_days} jours à venir.`;
}

export const calendarMixin = {
  // --- État -----------------------------------------------------------------
  calendarOpen: false,
  calendarEvents: [],
  calendarWarnings: [],
  calendarError: "",
  calendarLoading: false,
  calendarLoaded: false,
  calendarIncludeIndices: false,
  calendarView: "list", // "list" | "grid"
  calendarMonth: null, // {year, month} ; null = mois courant
  _calendarReload: false, // une case cochée pendant un chargement relance la requête

  // --- Ouverture / chargement ----------------------------------------------
  async openCalendar() {
    this.calendarOpen = true;
    // La fenêtre affichée vient de /api/meta : on attend sa promesse plutôt que
    // d'afficher un texte sans bornes.
    if (!this.metaReady && this._metaPromise) {
      try {
        await this._metaPromise;
      } catch {
        /* seuils indisponibles : la vue reste utilisable */
      }
    }
    this.calendarError = "";
    this.calendarView = "list";
    this.calendarMonth = null;
    await this.loadCalendar();
  },

  closeCalendar() {
    this.calendarOpen = false;
  },

  async loadCalendar() {
    // Une requête est en vol : on mémorise la demande au lieu de la perdre (une
    // case cochée pendant l'ouverture laissait sinon la vue sur les données
    // d'avant, case pourtant cochée).
    if (this.calendarLoading) {
      this._calendarReload = true;
      return;
    }
    this.calendarLoading = true;
    this.calendarError = "";
    try {
      const payload = await api.calendar(this.calendarIncludeIndices);
      this.calendarEvents = payload.events || [];
      this.calendarWarnings = payload.warnings || [];
      this.calendarLoaded = true;
    } catch (e) {
      this.calendarError = e.message || "Calendrier indisponible (réseau).";
    } finally {
      this.calendarLoading = false;
      if (this._calendarReload) {
        this._calendarReload = false;
        this.loadCalendar();
      }
    }
  },

  // --- Liste ----------------------------------------------------------------
  calendarGroups() {
    return groupEventsByDate(this.calendarEvents);
  },

  calendarKindLabel(kind) {
    return calendarKindLabel(kind);
  },

  calendarKindShort(kind) {
    return calendarKindShort(kind);
  },

  calendarWindowHint() {
    // `metaReady` est lu pour que le `x-text` se réévalue quand /api/meta arrive :
    // `CALENDAR` est un binding de module, pas une propriété réactive d'Alpine.
    return this.metaReady ? calendarWindowHint() : "";
  },

  calendarDateLabel(iso) {
    if (!iso) return "";
    const parsed = new Date(`${iso}T00:00:00`);
    if (Number.isNaN(parsed.getTime())) return iso;
    return parsed.toLocaleDateString("fr-FR", {
      weekday: "long",
      day: "numeric",
      month: "long",
    });
  },

  calendarListsLabel(event) {
    const labels = { portefeuille: "Portefeuille", watchlist: "Watchlist", indice: "Indice" };
    return (event.in_lists || []).map((key) => labels[key] || key).join(" · ");
  },

  calendarAmountLabel(event) {
    if (event.amount_per_share == null) return "";
    const unit = event.currency ? ` ${event.currency}` : "";
    let text = `${this.fmt(event.amount_per_share)}${unit} / action`;
    if (event.amount_note) text += ` (${event.amount_note})`;
    if (event.expected_total != null) {
      text += ` · ${this.fmt(event.expected_total)}${unit} attendus`;
    }
    return text;
  },

  calendarEventTitle(event) {
    const parts = [`${calendarKindLabel(event.kind)} — ${event.ticker} ${event.name || ""}`.trim()];
    const amount = this.calendarAmountLabel(event);
    if (amount) parts.push(amount);
    if (event.past) parts.push("passé");
    const lists = this.calendarListsLabel(event);
    if (lists) parts.push(lists);
    parts.push("ouvrir la fiche");
    return parts.join(" — ");
  },

  // --- Grille ---------------------------------------------------------------
  calendarCursor() {
    if (this.calendarMonth) return this.calendarMonth;
    const now = new Date();
    return { year: now.getFullYear(), month: now.getMonth() };
  },

  calendarMonthLabel() {
    return monthLabel(this.calendarCursor());
  },

  shiftCalendarMonth(delta) {
    this.calendarMonth = shiftMonth(this.calendarCursor(), delta);
  },

  calendarGrid() {
    return buildMonthGrid(this.calendarCursor(), this.calendarEvents);
  },

  // Cases à plat (les semaines sont rendues par la grille CSS en 7 colonnes).
  calendarCells() {
    return this.calendarGrid().weeks.flat();
  },

  // --- Navigation fiche -----------------------------------------------------
  openCalendarEvent(event) {
    if (!event || !event.ticker) return;
    this.backTo = { source: "calendar", name: "Calendrier" };
    this.calendarOpen = false;
    // La section demandée n'est appliquée qu'après le chargement ; `_lastRef`
    // remis à null force son application même si la fiche était déjà ouverte.
    if ("_lastRef" in this) this._lastRef = null;
    this._pendingSection = calendarSection(event.kind);
    this.loadTicker(event.ticker);
  },
};
