# #35 — Règle de mesure sur le graphe de cours

> **Statut :** en cours · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/regle-mesure` · **Taille :** ~1 session

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

Le graphe héro de la fiche (`#chart`, `charts.js::drawChart`) sait déjà projeter une géométrie
complète en pixels (`cursor.js`) : séries de la droite et des bandes, cours affiché, échelle réelle
de Plotly. Il manque le geste de **lecture d'un écart** : comparer deux dates à la main oblige à
survoler deux fois et à retenir les valeurs. Aucune mesure A→B n'existe aujourd'hui, et le clic
droit y ouvre encore le menu contextuel natif du navigateur.

## 2. Objectif

Un **clic droit maintenu** sur un point A puis un glissement jusqu'à B affiche une mesure mise à
jour en direct (variation, CAGR, dates et durée, prix, positions σ) ; au relâchement elle reste
affichée jusqu'à Échap ou un clic gauche. 100 % client, sur le seul graphe héro.

## 3. Non-objectifs

- Aucune route, aucun appel serveur, aucun changement Python.
- **Aucune nouvelle formule de régression** : on relit `_cursorGeom` (`line`, `sigma`, `ys`,
  `xms`) ; `olsLog` n'est jamais rappelé, la fixture de parité n'est pas régénérée.
- Pas de mesure sur les mini-charts, le graphe de valorisation ou le graphe de risque.
- Pas de nouvel état persisté, aucun hash d'URL, aucun réglage dans `config.py`.
- Rien n'est activé sur pointeur grossier (tactile) : desktop uniquement.

## 4. Exigences

- 4.1 Clic droit maintenu sur `#chart` : A posé au point le plus proche (`nearestIndex`), mesure
  mise à jour à chaque mouvement ; menu contextuel natif supprimé **sur ce graphe seulement**.
- 4.2 Relâchement : la mesure reste. Échap ou clic gauche l'efface. Une seule mesure à la fois.
- 4.3 Calcul **strictement A → B** sur les points de la série : pas de pire chute intermédiaire,
  pas d'aimantation aux extrêmes ; un glissement vers la gauche est normalisé (A = plus ancien).
- 4.4 Série mesurée = série affichée (`_cursorGeom.ys`, suit « Dividendes réinvestis »), avec la
  mention « brut » ou « div. réinv. ».
- 4.5 Étiquette : % (A→B) ; **CAGR** `(pB/pA)^(1/années) − 1` **masqué sous 1 an** (seuil strict,
  constante nommée `MEASURE_CAGR_MIN_YEARS` dans `measure.js` — règle d'UI, pas un seuil métier) ;
  dates et durée (« 1 an 7 mois ») ; prix en A et B (devise) ; position σ en A et B
  (`(ln p − ln line[i]) / sigma`, mêmes séries que le curseur) ; **sur une chute uniquement**, la
  hausse nécessaire pour revenir à A (`pA/pB − 1`).
- 4.6 Visuel : segment A–B, deux marqueurs, étiquette lisible maintenue dans le cadre
  (`clamp`/`centerX`). **Bleu = hausse, rouge = chute** (couleurs de `theme.js::C`, jamais de vert).
- 4.7 La mesure est **effacée** à chaque redessin (période, toggle — dividendes, synchro, log,
  fenêtre fixe —, ticker) et sur tout changement d'échelle (zoom, redimensionnement) : elle
  n'est jamais reprojetée.
- 4.8 Le curseur existant continue de fonctionner normalement (couche distincte au-dessus).

## 5. Critères d'acceptation

- [x] Clic droit glissé sur `#chart` : la mesure apparaît et suit le pointeur.
- [x] Menu contextuel natif supprimé sur ce graphe uniquement.
- [x] Relâchement : mesure conservée ; Échap ou clic gauche l'efface ; une seule mesure.
- [x] Mesure strictement A → B, normalisée de gauche à droite.
- [x] Mention « brut » / « div. réinv. » cohérente avec la case Dividendes.
- [x] CAGR masqué à 364 jours, affiché à partir d'un an.
- [x] Hausse de retour affichée sur une chute seule.
- [x] Bleu = hausse, rouge = chute ; étiquette bornée au cadre.
- [x] Mesure effacée au redessin (période, toggle, ticker), jamais reprojetée.
- [x] Curseur inchangé ; aucune activation sur pointeur grossier.
- [x] Tests unitaires `web-tests/measure.test.js` verts ; portes backend et front vertes.

## 6. Invariants préservés

- La calibration Pernod (`z = −3.81`, ±0.15) reste verte : impact 🟢, aucun calcul de régression
  touché, `olsLog` n'est jamais rappelé par la mesure.
- Parité Python ↔ JS intacte : `tests/fixtures/regression_parity.json` non régénérée.
- La règle des couleurs sémantiques (bleu = bien, rouge = mal, jamais vert) est respectée.
- Le curseur du graphe héro garde son comportement et son overlay.

## 7. Jalons

- **J1** — Module pur `measure.js` (mesure A→B, formatage durée/%/CAGR/retour, étiquette) +
  tests unitaires.
- **J2** — Branchement dans `charts.js` (`_cursorGeom.raw`, `_setupMeasure`), mixin dans `app.js`,
  règles CSS scopées, e2e court.
- **J3** — Documentation (fiche, index, `design.md`, `codebase-map.md`) et portes vertes.

## 8. Note de reprise

J1–J3 exécutés sur la branche `feat/regle-mesure` : module, tests unitaires, e2e, style scopé et
documentation en place. Revue indépendante passée sans constat bloquant (projection après
redimensionnement couverte, menu contextuel et mention brute assertés). Reste à promouvoir la PR
brouillon après relecture humaine.
