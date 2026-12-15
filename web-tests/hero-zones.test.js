import { describe, expect, it } from "vitest";

import { heroZones, zoneIndex, zoneFill } from "../src/obole/web/hero-zones.js";
import { applyMeta, classify, scored, LABELS } from "../src/obole/web/thresholds.js";
import { C } from "../src/obole/web/theme.js";
import { metaFromConfig, readConfigSource } from "./helpers/load-app.js";

// Règle des zones du graphe héro (#48 §4.13) : les bornes/libellés viennent
// uniquement de config.py → /api/meta. Pour un z de CHAQUE zone serveur, la
// zone désignée par `zoneIndex` porte le même libellé que `classify()` et la
// bande allumée est bien celle de cette zone.
applyMeta(metaFromConfig(readConfigSource()));

const labels = LABELS.distance;

function sampleZ(zone) {
  if (zone.lower == null) return zone.upper - 1;
  if (zone.upper == null) return zone.lower + 1;
  return (zone.lower + zone.upper) / 2;
}

describe("zones σ du graphe héro (source unique /api/meta)", () => {
  it("déclare une zone par seuil serveur, de la plus chère à la plus décotée", () => {
    const zones = heroZones(labels);
    expect(zones.length).toBe(labels.length);
    expect(zones[0].label).toBe(labels[labels.length - 1][1]);
    expect(zones[zones.length - 1].label).toBe(labels[0][1]);
    expect(zones[0].lower).toBe(labels[labels.length - 2][0]);
    expect(zones[0].upper).toBe(null);
  });

  it("marque la zone serveur pour un z dans chaque zone", () => {
    const zones = heroZones(labels);
    zones.forEach((zone, displayIndex) => {
      const z = sampleZ(zone);
      const index = zoneIndex(z, labels);
      expect(index, `z=${z}`).toBe(displayIndex);
      expect(zones[index].label, `z=${z}`).toBe(classify(z, labels));
      // Polarité de la zone = polarité serveur lue via `scored`.
      expect(scored(z, "distance", 2).good).toBe(scored(zone.probe, "distance", 2).good);
    });
  });

  it("respecte les bornes inclusives/exclusives de classify()", () => {
    for (const [upper] of labels) {
      if (upper == null) continue;
      // À la borne, `classify` passe à la zone supérieure (`value < upper`).
      const index = zoneIndex(upper, labels);
      expect(heroZones(labels)[index].label).toBe(classify(upper, labels));
      const belowIndex = zoneIndex(upper - 0.0001, labels);
      expect(heroZones(labels)[belowIndex].label).toBe(classify(upper - 0.0001, labels));
    }
  });

  it("allume la bande de la zone courante avec son voile de polarité", () => {
    const zones = heroZones(labels);
    zones.forEach((zone, i) => {
      const z = sampleZ(zone);
      const active = zoneIndex(z, labels);
      const good = scored(z, "distance", 2).good;
      const activeFill = zoneFill(good, active === i, C);
      const calmFill = zoneFill(good, false, C);
      if (good == null) {
        expect(activeFill).toBeNull();
        expect(calmFill).toBeNull();
        return;
      }
      expect(activeFill).not.toBe(calmFill);
      expect(activeFill).toBe(good === true ? C.zoneGoodLit : C.zoneBadLit);
      expect(calmFill).toBe(good === true ? C.zoneGood : C.zoneBad);
    });
  });

  it("reste défensif sans seuils ou sans valeur", () => {
    expect(zoneIndex(0, [])).toBe(-1);
    expect(zoneIndex(null, labels)).toBe(-1);
    expect(zoneIndex(NaN, labels)).toBe(-1);
    expect(heroZones([])).toEqual([]);
  });
});
