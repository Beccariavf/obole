// Obole — curseur du graphe héro (inspiration Baggr / design B-2).
//
// Au survol de la droite de régression, un overlay SVG « pointer-events: none »
// est superposé au graphe Plotly et affiche :
//   - une fine ligne verticale pointillée + une guide horizontale au cours ;
//   - un point de cours (8 px électrique, anneau blanc) au x du curseur ;
//   - une colonne de libellés de bornes à DROITE, hors du cadre du tracé
//     (μ, +1σ, +2σ, −1σ, −2σ), en texte seul ;
//   - une pastille prix · niveau-σ (étiquette principale, contour de polarité
//     Obole) en haut et une pastille date en dessous.
//
// Les maths de régression ne sont JAMAIS recalculées ici : on relit les séries
// déjà produites par `drawChart` (line/up1/lo1/up2/lo2/ys). σ et a,b restent
// la propriété de `olsLog` (parité intacte, cf. CLAUDE.md).
//
// La projection valeur→pixel passe par les échelles RÉELLES de Plotly
// (`xaxis.d2p` / `yaxis.d2p` de `_fullLayout`) : exact en log comme en linéaire,
// et resynchronisée après zoom/pan via `plotly_relayout`. La GÉOMÉTRIE PURE
// (bornage, pixel→index, formatage) est exportée et testée unitairement
// (`web-tests/cursor.test.js`) — sans DOM ni I/O.

import { C } from "./theme.js";

const SVG_NS = "http://www.w3.org/2000/svg";
const MINUS = "\u2212"; // signe moins typographique (cohérent avec les libellés)

// Largeur de la gouttière droite du graphe héro : place pour la colonne de
// valeurs du curseur (design B-2). Source unique, consommée par `drawChart`.
export const CURSOR_MARGIN_R = 72;

// --- Géométrie & formatage purs (aucune dépendance) ----------------------

export function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

// Pointeur sans survol (tactile / stylet) : on garde alors le readout prix·σ
// affiché une fois posé, au lieu de l'effacer au « leave » (qui n'existe pas
// sans hover). `mq` = `window.matchMedia` (injectable pour le test, sans DOM).
export function coarsePointer(mq) {
  if (typeof mq !== "function") return false;
  try {
    return mq("(pointer: coarse)").matches || mq("(hover: none)").matches;
  } catch {
    return false;
  }
}

// Bord gauche d'un bloc de largeur `w` centré sur `x`, maintenu dans
// [left, right] (jamais inversé si le bloc déborde de la plage).
export function centerX(x, w, left, right) {
  const lo = left;
  const hi = Math.max(left, right - w);
  return clamp(x - w / 2, lo, hi);
}

// Index du point le plus proche dans une série croissante (dichotomie).
export function nearestIndex(xms, x) {
  const n = xms.length;
  if (!n) return -1;
  if (x <= xms[0]) return 0;
  if (x >= xms[n - 1]) return n - 1;
  let lo = 0, hi = n - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (xms[mid] === x) return mid;
    if (xms[mid] < x) lo = mid;
    else hi = mid;
  }
  return (x - xms[lo]) <= (xms[hi] - x) ? lo : hi;
}

export function sigmaLabel(k) {
  if (k === 0) return "μ";
  return (k > 0 ? "+" : MINUS) + Math.abs(k) + "σ";
}

// Niveau d'écart-type signé, virgule française (« −2,9σ », « +1,4σ »).
export function fmtSigma(z) {
  if (z == null || Number.isNaN(z)) return "";
  const s = Math.abs(z).toFixed(1).replace(".", ",");
  const sign = z > 0 ? "+" : z < 0 ? MINUS : "";
  return sign + s + "σ";
}

// Niveau σ de la pastille du curseur : deux décimales, virgule française,
// signe moins typographique et espace avant σ (« −2,83 σ »).
export function fmtBadgeSigma(z) {
  if (z == null || Number.isNaN(z)) return "";
  const s = Math.abs(z).toFixed(2).replace(".", ",");
  const sign = z > 0 ? "+" : z < 0 ? MINUS : "";
  return sign + s + " σ";
}

export function fmtCursorPrice(v, ccy) {
  if (v == null || Number.isNaN(v)) return "—";
  const s = Number(v).toLocaleString("fr-FR", {
    minimumFractionDigits: 2, maximumFractionDigits: 2,
  });
  return ccy ? s + " " + ccy : s;
}

// Prix de la pastille du curseur : symbole € pour l'euro, devise telle quelle
// sinon (même format français à deux décimales).
export function fmtCursorBadgePrice(v, ccy) {
  if (v == null || Number.isNaN(v)) return "—";
  const symbol = ccy === "EUR" ? "€" : ccy;
  return fmtCursorPrice(v, symbol);
}

// Date ISO -> « 24 juin 2025 ». Parsing local (jamais UTC) pour éviter le
// décalage d'un jour sur les fuseaux négatifs.
export function fmtCursorDate(iso) {
  if (!iso) return "";
  const [y, m, d] = String(iso).slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return "";
  return new Date(y, m - 1, d).toLocaleDateString("fr-FR", {
    day: "numeric", month: "short", year: "numeric",
  });
}

// Valeur de la droite (k=0) ou de la bande ±kσ à l'index i.
function sigmaValue(g, i, k) {
  if (k === 2) return g.up2[i];
  if (k === 1) return g.up1[i];
  if (k === 0) return g.line[i];
  if (k === -1) return g.lo1[i];
  return g.lo2[i];
}

// --- Mixin Alpine : état + rendu de l'overlay -----------------------------

export const cursorMixin = {
  _cursorRaf: 0,
  _cursorEvent: null,
  _cursorTouch: false,
  _cursorGd: null,
  _cursorResizeWired: false,

  // Prépare l'overlay (dimensions, projection) et câble les événements. Volontairement
  // LÉGER : `plotly_relayout` (zoom/pan continu) se contente de rafraîchir la
  // projection pixel, sans rejouer la géométrie → zéro jank.
  // `this._cursorGeom` doit être posé par `drawChart`.
  _setupCursor() {
    const gd = document.getElementById("chart");
    const g = this._cursorGeom;
    if (!gd || !g || !(g.xs && g.xs.length > 1)) return;
    const fl = gd._fullLayout;
    if (!fl || !fl._size || !fl.xaxis || !fl.yaxis || !(fl.width > 0)) return;
    const size = fl._size;
    if (!(size.w > 0) || !(size.h > 0)) return;

    const stack = gd.parentElement || gd;
    let svg = stack.querySelector(".cursor-overlay");
    if (!svg) {
      svg = document.createElementNS(SVG_NS, "svg");
      svg.setAttribute("class", "cursor-overlay");
      stack.appendChild(svg);
    }
    svg.setAttribute("viewBox", `0 0 ${fl.width} ${fl.height}`);
    svg.setAttribute("width", fl.width);
    svg.setAttribute("height", fl.height);

    this._cursorSvg = svg;
    // `d2p`/`p2c` sont RELATIFS À LA ZONE DE TRACÉ (0 = bord gauche/haut du
    // plot), alors que le SVG couvre tout le graph-div (0 = coin du div). On
    // ajoute donc les marges `size.l`/`size.t` pour aligner l'overlay.
    this._cursorMap = {
      plotLeft: size.l, plotTop: size.t,
      plotRight: size.l + size.w, plotBottom: size.t + size.h,
      xPix: (ms) => size.l + fl.xaxis.d2p(ms),
      yPix: (v) => size.t + fl.yaxis.d2p(v),
      // Pixel écran (relatif au div) → valeur d'axe, via l'échelle RÉELLE de
      // Plotly : reste juste après zoom/pan (plage visible ≠ plage complète).
      xVal: (pxDiv) => fl.xaxis.p2c(pxDiv - size.l),
    };
    // Le graphe héro vit sous `<template x-if>` : Alpine détruit/recrée `#chart`
    // à chaque nouvelle fiche. On re-câble donc dès que le graph-div change
    // (sinon le nouveau nœud resterait sans listeners → curseur inerte).
    if (gd !== this._cursorGd) {
      this._wireCursor(gd);
      this._cursorGd = gd;
    }
    // Réaffiche le curseur s'il est sous la souris (ex. après zoom).
    this._scheduleCursor();
  },

  _wireCursor(gd) {
    // Pointeur sans survol (tactile) : on garde le readout affiché au lieu de
    // l'effacer (aucun « leave » fiable au doigt) → fallback persistant.
    this._cursorTouch = coarsePointer(window.matchMedia);
    const onMove = (ev) => { this._cursorEvent = ev; this._scheduleCursor(); };
    gd.addEventListener("pointermove", onMove);
    gd.addEventListener("pointerdown", onMove);
    const clear = () => {
      if (this._cursorTouch) return; // au doigt, on garde la dernière position
      this._cursorEvent = null;
      this._scheduleCursor();
    };
    gd.addEventListener("pointerleave", clear);
    gd.addEventListener("pointercancel", clear);
    // Zoom / pan : les échelles changent → on rafraîchit la projection pixel.
    gd.on("plotly_relayout", () => this._setupCursor());
    // `resize` est global : on ne le câble qu'une fois, même si le graph-div est
    // recréé à chaque fiche (sinon les listeners s'empileraient).
    if (!this._cursorResizeWired) {
      let rsz = 0;
      window.addEventListener("resize", () => {
        if (rsz) return;
        rsz = requestAnimationFrame(() => { rsz = 0; this._setupCursor(); });
      });
      this._cursorResizeWired = true;
    }
  },

  // Un seul rAF en vol : mousemove/relayout ne déclenchent jamais deux rendus.
  _scheduleCursor() {
    if (this._cursorRaf) return;
    this._cursorRaf = requestAnimationFrame(() => {
      this._cursorRaf = 0;
      this._cursorTick();
    });
  },

  _cursorTick() {
    const svg = this._cursorSvg, map = this._cursorMap, g = this._cursorGeom;
    if (!svg || !map || !g) return;
    const ev = this._cursorEvent;
    if (!ev) {
      // Repos (aucun survol, ou sortie du graphe) : readout posé sur le dernier
      // point de la plage VISIBLE, comme si on le survolait. Toujours affiché
      // (desktop inclus), pas seulement au doigt — le dernier cours reste lisible
      // d'un coup d'œil sans geste.
      //
      // Après un zoom/pan pur (relayout, sans redraw), `g.xms` couvre encore la
      // plage d'avant : on relit le bord droit via l'échelle RÉELLE de Plotly
      // (`xVal(plotRight)`) pour viser le dernier point effectivement visible.
      const edge = map.xVal(map.plotRight);
      const idx = Number.isFinite(edge) ? nearestIndex(g.xms, edge) : g.xs.length - 1;
      this._renderCursor(idx < 0 ? g.xs.length - 1 : idx);
      return;
    }
    const rect = svg.getBoundingClientRect();
    const px = ev.clientX - rect.left;
    // Pixel écran → valeur d'axe via l'échelle RÉELLE de Plotly (juste après
    // zoom/pan), puis index le plus proche dans la série.
    const idx = nearestIndex(g.xms, map.xVal(px));
    if (idx < 0) return;
    this._renderCursor(idx);
  },

  _renderCursor(idx) {
    const g = this._cursorGeom, svg = this._cursorSvg, map = this._cursorMap;
    if (!g || !svg || !map) return;
    const i = clamp(idx, 0, g.xs.length - 1);
    const xi = map.xPix(g.xms[i]);
    const lineV = g.line[i];
    const price = g.ys[i] ?? lineV;
    const z = (g.sigma > 0 && price > 0 && lineV > 0)
      ? Math.log(price / lineV) / g.sigma : null;
    const color = z == null ? C.neutral : (z < 0 ? C.accent : C.bad);
    const yp = map.yPix(price);

    const parts = [];

    // Ligne verticale discrète (remplace la spikeline native) + guide
    // HORIZONTALE au cours, de la gauche du tracé au bord droit.
    parts.push(`<line class="cur-line" x1="${xi.toFixed(1)}" x2="${xi.toFixed(1)}" y1="${map.plotTop}" y2="${map.plotBottom}"/>`);
    parts.push(`<line class="cur-hline" x1="${map.plotLeft}" x2="${map.plotRight}" y1="${yp.toFixed(1)}" y2="${yp.toFixed(1)}" stroke="${color}"/>`);
    parts.push(`<path d="M${map.plotRight},${yp.toFixed(1)} l9,-6 v12z" fill="${color}"/>`);

    // Colonne de droite unique : libellés de bornes en texte seul, alignés à
    // gauche juste après la fin du tracé (plus de pastilles ni de cercles) ;
    // « μ … » est souligné par sa teinte mauve et sa graisse.
    const ccy = g.ccy || "";
    for (const k of [-2, -1, 0, 1, 2]) {
      const v = sigmaValue(g, i, k);
      if (v == null || !Number.isFinite(v)) continue;
      const yk = map.yPix(v);
      const label = `${sigmaLabel(k)} ${Math.round(v).toLocaleString("fr-FR")}`;
      const cls = k === 0 ? "cur-pt cur-mu" : "cur-pt";
      parts.push(
        `<text class="${cls}" x="${(map.plotRight + 12).toFixed(1)}" y="${(yk + 4).toFixed(1)}" text-anchor="start">${label}</text>`,
      );
    }

    // Point du cours : 8 px électrique, anneau blanc 2 px.
    parts.push(`<circle class="cur-dot" cx="${xi.toFixed(1)}" cy="${yp.toFixed(1)}" r="4"/>`);

    // Pastille prix · niveau-σ (étiquette principale) et badge date :
    // redimensionnés et repositionnés par `_fitLabels` d'après la largeur
    // réelle du texte.
    const badgeTxt = `${fmtCursorBadgePrice(price, ccy)}${z != null ? " · " + fmtBadgeSigma(z) : ""}`;
    parts.push(
      `<g class="cur-badge-g" data-x="${xi.toFixed(1)}">`
      + `<rect class="cur-badge-bg" height="28" rx="14" stroke="${color}"/>`
      + `<text class="cur-badge" y="18" text-anchor="middle">${badgeTxt}</text></g>`,
    );
    parts.push(
      `<g class="cur-date-g" data-x="${xi.toFixed(1)}">`
      + `<rect class="cur-date-bg" height="22" rx="11"/>`
      + `<text class="cur-date" y="15" text-anchor="middle">${fmtCursorDate(g.xs[i])}</text></g>`,
    );

    svg.innerHTML = parts.join("");
    this._fitLabels(svg, xi, map);
  },

  // Redimensionne les pastilles/badges d'après la largeur RÉELLE du texte
  // (`getComputedTextLength`) et les recentre, bornés au cadre du tracé.
  _fitLabels(svg, xi, map) {
    const measure = (t) => {
      if (typeof t.getComputedTextLength !== "function") return t.textContent.length * 6.2;
      const w = t.getComputedTextLength();
      return w > 0 ? w : t.textContent.length * 6.2;
    };
    const sizeGroup = (g, w, h) => {
      const rect = g.querySelector("rect");
      const text = g.querySelector("text");
      if (rect) { rect.setAttribute("width", w); rect.setAttribute("x", 0); }
      if (text) { text.setAttribute("x", w / 2); text.setAttribute("y", h / 2 + 4); }
    };
    for (const g of svg.querySelectorAll(".cur-badge-g")) {
      const w = measure(g.querySelector("text")) + 32;
      sizeGroup(g, w, 28);
      const gx = centerX(xi, w, map.plotLeft, map.plotRight);
      const gy = Math.max(2, map.plotTop - 32);
      g.setAttribute("transform", `translate(${gx.toFixed(1)},${gy.toFixed(1)})`);
    }
    for (const g of svg.querySelectorAll(".cur-date-g")) {
      const w = measure(g.querySelector("text")) + 22;
      sizeGroup(g, w, 22);
      const gx = centerX(xi, w, map.plotLeft, map.plotRight);
      // Sous les années de l'axe X (elles occupent les premiers pixels de la
      // marge basse), dans l'air libre avant la règle des zones.
      g.setAttribute("transform", `translate(${gx.toFixed(1)},${(map.plotBottom + 17).toFixed(1)})`);
    }
  },
};
