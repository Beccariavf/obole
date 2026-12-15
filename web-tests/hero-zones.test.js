import { describe, expect, it } from "vitest";

import { zoneIndex, zoneFill } from "../src/obole/web/hero-zones.js";
import { applyMeta, classify, scored, LABELS } from "../src/obole/web/thresholds.js";
import { C } from "../src/obole/web/theme.js";
import { metaFromConfig, readConfigSource } from "./helpers/load-app.js";

// Zones σ du graphe héro (#48 §4.12-4.13, conservées pour le tracé) : les
// bornes/libellés viennent uniquement de config.py → /api/meta. Pour un z de
// CHAQUE zone serveur, `zoneIndex` désigne la même zone que `classify()` et la
// bande allumée est bien celle de cette zone.
applyMeta(metaFromConfig(readConfigSource()));

const labels = LABELS.distance;

// Bornes d'une zone serveur dans l'ordre croissant de `labels`.
function zoneBounds(i) {
  return { lower: i === 0 ? null : labels[i - 1][0], upper: labels[i][0] };
}

function sampleZ(i) {
  const { lower, upper } = zoneBounds(i);
  if (lower == null) return upper - 1;
  if (upper == null) return lower + 1;
  return (lower + upper) / 2;
}

describe("zones σ du graphe héro (tracé, source unique /api/meta)", () => {
  it("déclare une zone par seuil serveur, de la plus chère à la plus décotée", () => {
    for (let i = 0; i < labels.length; i++) {
      const z = sampleZ(i);
      // `labels` est trié croissant : la zone d'index ascendant i est affichée
      // à l'index n-1-i (la plus chère en haut).
      expect(zoneIndex(z, labels), `z=${z}`).toBe(labels.length - 1 - i);
      expect(classify(z, labels), `z=${z}`).toBe(labels[i][1]);
    }
  });

  it("marque la zone serveur pour un z dans chaque zone", () => {
    labels.forEach(([, label], i) => {
      const z = sampleZ(i);
      const index = zoneIndex(z, labels);
      const bounds = zoneBounds(i);
      const probe = bounds.lower != null ? bounds.lower : bounds.upper;
      expect(classify(z, labels), `z=${z}`).toBe(label);
      // Polarité de la zone = polarité serveur lue via `scored`.
      expect(scored(z, "distance", 2).good).toBe(scored(probe, "distance", 2).good);
    });
  });

  it("respecte les bornes inclusives/exclusives de classify()", () => {
    for (const [upper] of labels) {
      if (upper == null) continue;
      // À la borne, `classify` passe à la zone supérieure (`value < upper`).
      const at = zoneIndex(upper, labels);
      const below = zoneIndex(upper - 0.0001, labels);
      expect(at).toBeGreaterThanOrEqual(0);
      expect(classify(upper, labels)).toBe(labels[labels.length - 1 - at][1]);
      expect(classify(upper - 0.0001, labels)).toBe(labels[labels.length - 1 - below][1]);
      expect(below).toBe(at + 1);
    }
  });

  it("allume la bande de la zone courante avec son voile de polarité", () => {
    for (let i = 0; i < labels.length; i++) {
      const z = sampleZ(i);
      const active = zoneIndex(z, labels);
      const good = scored(z, "distance", 2).good;
      const activeFill = zoneFill(good, active === labels.length - 1 - i, C);
      const calmFill = zoneFill(good, false, C);
      if (good == null) {
        expect(activeFill).toBeNull();
        expect(calmFill).toBeNull();
        continue;
      }
      expect(activeFill).not.toBe(calmFill);
      expect(activeFill).toBe(good === true ? C.zoneGoodLit : C.zoneBadLit);
      expect(calmFill).toBe(good === true ? C.zoneGood : C.zoneBad);
    }
  });

  it("reste défensif sans seuils ou sans valeur", () => {
    expect(zoneIndex(0, [])).toBe(-1);
    expect(zoneIndex(null, labels)).toBe(-1);
    expect(zoneIndex(NaN, labels)).toBe(-1);
  });
});
