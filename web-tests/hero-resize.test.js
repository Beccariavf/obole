import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { chartsMixin } from "../src/obole/web/charts.js";

// Graphe héro — largeur provisoire au premier tracé. À l'ouverture d'une fiche,
// le conteneur peut être mesuré avant que la mise en page ne soit posée : sa
// largeur change ensuite SANS `window.resize`, que `responsive: true` seul
// n'écoute pas. On verrouille l'observateur (un seul, rebranché) et le fait
// qu'un changement de largeur redimensionne le tracé PUIS reprojette le curseur.

function fakeNode(width) {
  return { clientWidth: width };
}

describe("héro — redimensionnement sur changement de largeur du conteneur", () => {
  let observers;
  let origRO;
  let origRAF;
  let origPlotly;

  beforeEach(() => {
    observers = [];
    origRO = globalThis.ResizeObserver;
    origRAF = globalThis.requestAnimationFrame;
    origPlotly = globalThis.Plotly;
    globalThis.ResizeObserver = class {
      constructor(fn) {
        this.fn = fn;
        this.disconnected = 0;
        observers.push(this);
      }
      observe() {}
      disconnect() {
        this.disconnected += 1;
      }
    };
    // rAF synchrone : le callback de l'observateur s'exécute immédiatement.
    globalThis.requestAnimationFrame = (fn) => {
      fn();
      return 1;
    };
    globalThis.Plotly = { Plots: { resize: vi.fn(() => Promise.resolve()) } };
  });

  afterEach(() => {
    globalThis.ResizeObserver = origRO;
    globalThis.requestAnimationFrame = origRAF;
    globalThis.Plotly = origPlotly;
  });

  function app() {
    return { ...chartsMixin, _setupCursor: vi.fn() };
  }

  it("ne pose qu'un seul observateur, même sur des tracés répétés", () => {
    const c = app();
    const node = fakeNode(700);
    c._heroObserve(node);
    c._heroObserve(node);
    c._heroObserve(node);
    expect(observers).toHaveLength(1);
  });

  it("rebranche l'observateur quand #chart est recréé (x-if)", () => {
    const c = app();
    c._heroObserve(fakeNode(700));
    c._heroObserve(fakeNode(700));
    expect(observers).toHaveLength(2);
    expect(observers[0].disconnected).toBe(1);
  });

  it("redimensionne le tracé puis reprojette le curseur au changement de largeur", async () => {
    const c = app();
    const node = fakeNode(700);
    c._heroObserve(node);
    node.clientWidth = 812;
    observers[0].fn([{ target: node }]);
    await Promise.resolve();
    await Promise.resolve();
    expect(globalThis.Plotly.Plots.resize).toHaveBeenCalledWith(node);
    expect(c._setupCursor).toHaveBeenCalledTimes(1);
    expect(globalThis.Plotly.Plots.resize.mock.invocationCallOrder[0])
      .toBeLessThan(c._setupCursor.mock.invocationCallOrder[0]);
    // Rejeu à la même largeur : plus rien (anti-boucle).
    observers[0].fn([{ target: node }]);
    await Promise.resolve();
    await Promise.resolve();
    expect(globalThis.Plotly.Plots.resize).toHaveBeenCalledTimes(1);
    expect(c._setupCursor).toHaveBeenCalledTimes(1);
  });

  it("ne touche à rien tant que la largeur ne change pas", async () => {
    const c = app();
    const node = fakeNode(700);
    c._heroObserve(node);
    observers[0].fn([{ target: node }]);
    await Promise.resolve();
    await Promise.resolve();
    expect(globalThis.Plotly.Plots.resize).not.toHaveBeenCalled();
    expect(c._setupCursor).not.toHaveBeenCalled();
  });

  it("ne lève pas si ResizeObserver est absent (jsdom)", () => {
    delete globalThis.ResizeObserver;
    const c = app();
    expect(() => c._heroObserve(fakeNode(700))).not.toThrow();
    expect(observers).toHaveLength(0);
  });
});
