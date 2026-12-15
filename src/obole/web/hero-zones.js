// Obole — zones σ du graphe héro (charte #48, fiche 4.12-4.13).
//
// Module de PRÉSENTATION pure : aucune formule, aucun seuil littéral. Les
// bornes et libellés viennent exclusivement de `DISTANCE_SIGMA_LABELS`
// (source unique config.py → /api/meta → thresholds.js::LABELS.distance).
// `zoneIndex` et `zoneFill` servent au tracé des bandes σ (zone du dernier
// cours allumée) ; la règle des zones sous le graphe a été retirée (#48 suite,
// colonne de lecture du Résumé).

// Index d'affichage (haut→bas, de la plus chère à la plus décotée) de la zone
// qui contient `z`. Même frontière que `classify()` de thresholds.js (borne
// supérieure exclue). Renvoie -1 pour une valeur absente/NaN ou sans seuils.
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

// Remplissage d'une bande σ : voile léger selon la polarité serveur (`good`),
// densifié quand c'est la zone du dernier cours (`active`) ; neutre = aucun
// voile. `C` est injecté pour garder ce module testable sans DOM.
export function zoneFill(good, active, C) {
  if (good === true) return active ? C.zoneGoodLit : C.zoneGood;
  if (good === false) return active ? C.zoneBadLit : C.zoneBad;
  return null;
}
