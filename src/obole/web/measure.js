// Obole — règle de mesure A→B du graphe héro (chantier #35).
//
// Un CLIC DROIT MAINTENU sur le graphe pose le point A, puis le glissement
// jusqu'à B affiche une mesure mise à jour en direct. Au relâchement la mesure
// reste affichée jusqu'à Échap ou un clic gauche. Le menu contextuel natif est
// supprimé SUR CE GRAPHE UNIQUEMENT.
//
// Ce module est 100 % client : aucune route, aucun appel serveur. La mesure se
// lit sur la géométrie DÉJÀ produite par `drawChart` (`_cursorGeom.ys`, `line`,
// `sigma`, `xms`) — on ne rappelle JAMAIS `olsLog` (parité Python ↔ JS intacte).
// La série mesurée est celle qui est affichée : `ys` suit la case « Dividendes
// réinvestis », d'où la mention « brut » ou « div. réinv. » dans l'étiquette.
//
// La GÉOMÉTRIE PURE (calcul A→B, formatage de la durée, du %, du CAGR et de la
// hausse de retour) est exportée et testée unitairement
// (`web-tests/measure.test.js`) — sans DOM ni I/O.

import { C } from "./theme.js";
import {
  centerX,
  clamp,
  coarsePointer,
  fmtCursorDate,
  fmtCursorPrice,
  fmtSigma,
  nearestIndex,
} from "./cursor.js";

const SVG_NS = "http://www.w3.org/2000/svg";
const MINUS = "\u2212"; // signe moins typographique (cohérent avec cursor.js)

// Seuil d'AFFICHAGE du CAGR : sous un an de détention, un taux annualisé
// n'a pas de sens (il explose sur quelques jours). C'est une règle de l'UI,
// pas un seuil de label métier : il ne va donc PAS dans `config.py`.
export const MEASURE_CAGR_MIN_YEARS = 1;

// Interligne de l'étiquette (px) : source unique pour la pose des lignes.
const LABEL_LINE_H = 15;
const LABEL_PAD = 10;

// --- Calcul pur de la mesure --------------------------------------------

// Position σ d'un point par rapport à la droite AFFICHÉE : même formule que le
// curseur — (ln p − ln line) / sigma, sur les séries de `_cursorGeom`.
export function measureZ(g, i) {
  if (!g || g.sigma == null || !(g.sigma > 0)) return null;
  const p = g.ys?.[i];
  const l = g.line?.[i];
  if (!(p > 0) || !(l > 0)) return null;
  return Math.log(p / l) / g.sigma;
}

// Mesure STRICTEMENT A → B sur les points de la série : les index viennent du
// pixel le plus proche (`nearestIndex`), jamais d'une recherche d'extrêmes. Un
// glissement vers la gauche est normalisé : A reste le point le plus ancien.
export function measureBetween(g, iA, iB) {
  if (!g || !g.xs || !g.xms) return null;
  const n = g.xs.length;
  if (!n) return null;
  let a = iA, b = iB;
  if (a > b) [a, b] = [b, a];
  if (!(a >= 0 && b >= 0 && a < n && b < n)) return null;
  const pA = g.ys?.[a];
  const pB = g.ys?.[b];
  if (!(pA > 0) || !(pB > 0)) return null;

  const years = (g.xms[b] - g.xms[a]) / (365.25 * 864e5);
  const pct = (pB / pA - 1) * 100;
  // CAGR masqué sous le seuil strict d'un an (`>=` : un an pile l'affiche).
  const cagr = years >= MEASURE_CAGR_MIN_YEARS
    ? (Math.pow(pB / pA, 1 / years) - 1) * 100
    : null;
  const drop = pB < pA;
  return {
    a, b, pA, pB,
    dateA: g.xs[a], dateB: g.xs[b],
    years, pct, cagr,
    zA: measureZ(g, a), zB: measureZ(g, b),
    drop,
    // Hausse nécessaire pour revenir de B à A (uniquement sur une chute).
    recovery: drop ? (pA / pB - 1) * 100 : null,
    ccy: g.ccy || "",
  };
}

// --- Formatage français ---------------------------------------------------

// Variation en %, virgule décimale et signe moins typographique.
export function fmtMeasurePct(v) {
  if (v == null || Number.isNaN(v)) return "—";
  // Le signe suit la valeur ARRONDIE : jamais « −0,0 % » ni « +0,0 % ».
  const rounded = Math.round(v * 10) / 10;
  const s = Math.abs(rounded).toFixed(1).replace(".", ",");
  const sign = rounded > 0 ? "+" : rounded < 0 ? MINUS : "";
  return `${sign}${s} %`;
}

// CAGR affiché en « %/an » (jamais autrement : la durée est dans l'étiquette).
export function fmtMeasureCagr(v) {
  if (v == null || Number.isNaN(v)) return "—";
  return `${fmtMeasurePct(v)}/an`;
}

// Durée en années décimales -> « 1 an 7 mois », « 11 mois », « 2 ans ».
// Arrondi au mois le plus proche ; jamais de durée négative (A est le plus ancien).
export function fmtMeasureDuration(years) {
  if (years == null || Number.isNaN(years) || years < 0) return "—";
  let months = Math.round(years * 12);
  // Cohérence avec le seuil du CAGR : sous un an, l'arrondi ne doit pas écrire
  // « 1 an » (11,5 à 12 mois) alors que le CAGR reste masqué.
  if (months >= 12 && years < MEASURE_CAGR_MIN_YEARS) months = 11;
  if (months < 1) return "moins d'un mois";
  const y = Math.floor(months / 12);
  const m = months % 12;
  const label = (n, one, many) => `${n} ${n > 1 ? many : one}`;
  if (y === 0) return label(m, "mois", "mois");
  const head = label(y, "an", "ans");
  return m === 0 ? head : `${head} ${label(m, "mois", "mois")}`;
}

// Mention de la série mesurée : celle qui est AFFICHÉE (brut ou dividendes
// réinvestis). `adjusted` vrai = série ajustée (dividendes réinvestis).
export function fmtMeasureSeries(adjusted) {
  return adjusted ? "div. réinv." : "brut";
}

// Lignes de l'étiquette, dans l'ordre de lecture. Fonction pure : les tests
// vérifient le contenu sans DOM.
export function measureLabelRows(m, adjusted) {
  if (!m) return [];
  const rows = [`${fmtMeasurePct(m.pct)} · ${fmtMeasureDuration(m.years)}`];
  if (m.cagr != null) rows.push(`CAGR ${fmtMeasureCagr(m.cagr)}`);
  rows.push(`${fmtCursorDate(m.dateA)} → ${fmtCursorDate(m.dateB)}`);
  rows.push(`${fmtCursorPrice(m.pA, m.ccy)} → ${fmtCursorPrice(m.pB, m.ccy)}`);
  rows.push(`${fmtSigma(m.zA)} → ${fmtSigma(m.zB)}`);
  if (m.recovery != null) rows.push(`retour à A : ${fmtMeasurePct(m.recovery)}`);
  rows.push(fmtMeasureSeries(adjusted));
  return rows;
}

// --- Mixin Alpine : couche SVG + gestes (clic droit glissé) ---------------

export const measureMixin = {
  _measureSvg: null,
  _measureMap: null,
  _measureGd: null,
  _measureA: null,
  _measureB: null,
  _measureDrag: false,
  _measureMove: null,
  _measureUp: null,
  _measureWindowWired: false,

  // Prépare la couche de mesure et câble les gestes sur le graphe héro.
  // Appelé par `drawChart` juste après `_setupCursor()` : chaque REDESSIN
  // (période, toggle, ticker) efface donc la mesure — elle n'est jamais
  // reprojetée sur une géométrie qui a changé.
  _setupMeasure() {
    const gd = document.getElementById("chart");
    const g = this._cursorGeom;
    if (!gd || !g || !(g.xs && g.xs.length > 1)) return;
    // Desktop uniquement : rien n'est activé sur pointeur grossier.
    if (coarsePointer(window.matchMedia)) return;
    const fl = gd._fullLayout;
    if (!fl || !fl._size || !fl.xaxis || !fl.yaxis || !(fl.width > 0)) return;
    const size = fl._size;
    if (!(size.w > 0) || !(size.h > 0)) return;

    const stack = gd.parentElement || gd;
    let svg = stack.querySelector(".measure-overlay");
    if (!svg) {
      svg = document.createElementNS(SVG_NS, "svg");
      svg.setAttribute("class", "measure-overlay");
      stack.appendChild(svg);
    }
    svg.setAttribute("viewBox", `0 0 ${fl.width} ${fl.height}`);
    svg.setAttribute("width", fl.width);
    svg.setAttribute("height", fl.height);

    this._measureSvg = svg;
    // Même convention que le curseur : `d2p`/`p2c` sont relatives à la zone de
    // tracé, le SVG couvre tout le graph-div (on ajoute les marges).
    this._measureMap = {
      plotLeft: size.l, plotTop: size.t,
      plotRight: size.l + size.w, plotBottom: size.t + size.h,
      xPix: (ms) => size.l + fl.xaxis.d2p(ms),
      yPix: (v) => size.t + fl.yaxis.d2p(v),
      xVal: (pxDiv) => fl.xaxis.p2c(pxDiv - size.l),
    };

    // Redessin : la mesure est effacée, pas reprojetée.
    this._clearMeasure();

    // Le graph-div est recréé à chaque nouvelle fiche (`x-if`) : on re-câble
    // dès qu'il change, sinon le nouveau nœud resterait sans listeners.
    if (gd !== this._measureGd) {
      this._wireMeasure(gd);
      this._measureGd = gd;
    }
  },

  _wireMeasure(gd) {
    // Menu contextuel natif supprimé SUR CE GRAPHE uniquement.
    gd.addEventListener("contextmenu", (ev) => ev.preventDefault());

    gd.addEventListener("pointerdown", (ev) => {
      // Clic gauche : la mesure posée s'efface (le curseur garde son survol).
      if (ev.button === 0) {
        if (this._measureA != null) this._clearMeasure();
        return;
      }
      if (ev.button !== 2) return;
      ev.preventDefault();
      const i = this._measureIndexAt(ev);
      if (i == null) return;
      this._measureA = i;
      this._measureB = i;
      this._measureDrag = true;
      this._renderMeasure();
      this._measureBindDrag();
    });

    // Zoom / pan / redimensionnement : Plotly peut remplacer `_fullLayout` sans
    // repasser par `drawChart`. On rafraîchit la projection (et on efface la
    // mesure posée, plutôt que de la reprojeter sur une géométrie qui a bougé).
    gd.on("plotly_relayout", () => this._setupMeasure());

    // Échap efface la mesure, où que soit le focus (une seule écoute globale).
    if (!this._measureWindowWired) {
      window.addEventListener("keydown", (ev) => {
        if (ev.key !== "Escape") return;
        if (this._measureA == null && this._measureB == null) return;
        this._clearMeasure();
      });
      this._measureWindowWired = true;
    }
  },

  // Pendant le glissement, on écoute la FENÊTRE : le pointeur peut sortir du
  // cadre du tracé sans interrompre la mesure.
  _measureBindDrag() {
    if (this._measureMove) return;
    this._measureMove = (ev) => {
      if (!this._measureDrag) return;
      // Filet de sécurité : un `pointerup` manqué (relâchement hors fenêtre)
      // termine la mesure au premier mouvement sans bouton droit enfoncé.
      if ((ev.buttons & 2) === 0) { this._measureUp(); return; }
      const i = this._measureIndexAt(ev);
      if (i == null) return;
      this._measureB = i;
      this._renderMeasure();
    };
    this._measureUp = () => {
      this._measureDrag = false;
      // Au relâchement la mesure RESTE affichée (Échap ou clic gauche l'efface).
      this._measureUnbindDrag();
    };
    window.addEventListener("pointermove", this._measureMove);
    window.addEventListener("pointerup", this._measureUp);
    window.addEventListener("pointercancel", this._measureUp);
  },

  _measureUnbindDrag() {
    if (!this._measureMove) return;
    window.removeEventListener("pointermove", this._measureMove);
    window.removeEventListener("pointerup", this._measureUp);
    window.removeEventListener("pointercancel", this._measureUp);
    this._measureMove = null;
    this._measureUp = null;
  },

  _clearMeasure() {
    this._measureDrag = false;
    this._measureUnbindDrag();
    this._measureA = null;
    this._measureB = null;
    if (this._measureSvg) this._measureSvg.innerHTML = "";
  },

  // Pixel écran → index le plus proche de la série, via l'échelle RÉELLE de
  // Plotly (juste après zoom/pan : la plage visible ≠ la plage complète).
  _measureIndexAt(ev) {
    const g = this._cursorGeom, map = this._measureMap, svg = this._measureSvg;
    if (!g || !map || !svg) return null;
    const rect = svg.getBoundingClientRect();
    const px = ev.clientX - rect.left;
    const val = map.xVal(px);
    if (!Number.isFinite(val)) return null;
    const i = nearestIndex(g.xms, val);
    return i < 0 ? null : i;
  },

  _renderMeasure() {
    const g = this._cursorGeom, svg = this._measureSvg, map = this._measureMap;
    if (!g || !svg || !map) return;
    const a = this._measureA, b = this._measureB;
    if (a == null || b == null) { svg.innerHTML = ""; return; }
    const m = measureBetween(g, a, b);
    if (!m) { svg.innerHTML = ""; return; }

    const xa = map.xPix(g.xms[m.a]), ya = map.yPix(m.pA);
    const xb = map.xPix(g.xms[m.b]), yb = map.yPix(m.pB);
    // Bleu = hausse, rouge = chute (couleurs de `theme.js::C`, jamais de vert).
    const color = m.drop ? C.bad : C.accent;
    const adjusted = g.raw !== true;
    const rows = measureLabelRows(m, adjusted);

    const parts = [];
    parts.push(
      `<line class="mea-seg" x1="${xa.toFixed(1)}" y1="${ya.toFixed(1)}" `
      + `x2="${xb.toFixed(1)}" y2="${yb.toFixed(1)}" stroke="${color}"/>`,
    );
    for (const [x, y] of [[xa, ya], [xb, yb]]) {
      parts.push(
        `<circle class="mea-dot" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" `
        + `r="4.5" stroke="${color}"/>`,
      );
    }
    // Étiquette : le rect est dimensionné après coup sur le texte réel mesuré
    // (`_fitMeasureLabel`), jamais sur une largeur magique qui rognerait.
    const texts = rows.map(
      (row, k) => `<text class="mea-text${k === 0 ? " mea-strong" : ""}" x="${LABEL_PAD}" `
        + `y="${LABEL_PAD + LABEL_LINE_H * k + 11}">${row}</text>`,
    ).join("");
    parts.push(`<g class="mea-label-g"><rect class="mea-bg" rx="6"/>${texts}</g>`);

    svg.innerHTML = parts.join("");
    this._fitMeasureLabel(svg, xa, ya, xb, yb, map);
  },

  // Centre l'étiquette au-dessus du segment et la maintient DANS le cadre
  // (`clamp`/`centerX`, comme le curseur) : bascule dessous si le haut manque.
  _fitMeasureLabel(svg, xa, ya, xb, yb, map) {
    const group = svg.querySelector(".mea-label-g");
    if (!group) return;
    const texts = Array.from(group.querySelectorAll("text"));
    if (!texts.length) return;
    const measure = (t) => {
      if (typeof t.getComputedTextLength !== "function") return t.textContent.length * 6.2;
      const w = t.getComputedTextLength();
      return w > 0 ? w : t.textContent.length * 6.2;
    };
    const textW = Math.max(...texts.map(measure));
    const boxW = textW + LABEL_PAD * 2;
    const boxH = texts.length * LABEL_LINE_H + LABEL_PAD * 2 - 6;
    const rect = group.querySelector("rect");
    if (rect) {
      rect.setAttribute("width", boxW.toFixed(1));
      rect.setAttribute("height", boxH.toFixed(1));
    }
    const midX = (xa + xb) / 2;
    const above = Math.min(ya, yb) - boxH - 12;
    let gy = above >= map.plotTop + 4 ? above : Math.max(ya, yb) + 12;
    gy = clamp(gy, map.plotTop + 4, Math.max(map.plotTop + 4, map.plotBottom - boxH - 4));
    const gx = centerX(midX, boxW, map.plotLeft + 4, map.plotRight - 4);
    group.setAttribute("transform", `translate(${gx.toFixed(1)},${gy.toFixed(1)})`);
  },
};
