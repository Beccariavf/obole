// Obole — zones σ du graphe héro (charte #48, fiche 4.12-4.13).
//
// Module de PRÉSENTATION pure : aucune formule, aucun seuil littéral. Les
// bornes et libellés viennent exclusivement de `DISTANCE_SIGMA_LABELS`
// (source unique config.py → /api/meta → thresholds.js::LABELS.distance).

// Découpe les seuils serveur `[[borne_sup, label], ...]` (tri croissant, dernier
// null = +∞) en zones nommées, renvoyées de la plus chère (haut) à la plus
// décotée (bas) — l'ordre de lecture de la règle des zones.
export function heroZones(labels) {
  if (!Array.isArray(labels) || !labels.length) return [];
  const out = [];
  for (let i = labels.length - 1; i >= 0; i--) {
    const [upper, label] = labels[i];
    const lower = i === 0 ? null : labels[i - 1][0];
    out.push({
      label,
      lower,
      upper,
      ascendingIndex: i,
      // Valeur témoin de la zone (borne basse, sinon borne haute) : sert à
      // interroger la polarité serveur sans recalculer un seuil.
      probe: lower != null ? lower : upper,
    });
  }
  return out;
}

// Index (dans la liste affichée haut→bas) de la zone qui contient `z`.
// Même frontière que `classify()` de thresholds.js (borne supérieure exclue).
// Renvoie -1 pour une valeur absente/NaN ou sans seuils chargés.
export function zoneIndex(z, labels) {
  if (z == null || Number.isNaN(Number(z))) return -1;
  if (!Array.isArray(labels) || !labels.length) return -1;
  const v = Number(z);
  const n = labels.length;
  for (let i = 0; i < n; i++) {
    const upper = labels[i][0];
    if (upper == null || v < upper) return n - 1 - i;
  }
  return 0;
}

// Remplissage d'une bande σ : teinte de polarité serveur (`good`), densifiée
// quand la bande est celle du dernier cours. `C` est injecté pour garder ce
// module testable sans DOM.
export function zoneFill(good, active, C) {
  const key = good === true ? "good" : good === false ? "bad" : "neutral";
  if (active) {
    return key === "good" ? C.goodBandFill : key === "bad" ? C.badBandFill : C.neutralBandFill;
  }
  return key === "good" ? C.goodFill : key === "bad" ? C.badFill : C.neutralFill;
}
