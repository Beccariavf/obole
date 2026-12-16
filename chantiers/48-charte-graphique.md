# #48 — Nouvelle charte graphique (crème, bleu électrique, mauve, pêche)

> **Statut :** fait · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟠
> **Branche proposée :** `feat/charte-graphique` · **Taille :** 7 jalons (~5-6 sessions)

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

L'application est juste mais peu engageante : gris sur gris, un seul accent, une seule police,
une densité qui hésite entre « aérée » (PRD §8.1) et « tableau de bord ». La direction visuelle a
été explorée sur un canevas de maquettes (privé, propriétaire) :
<https://claude.ai/artifact/2MYPgPczrhdcH4y9aiDYum>. Six panneaux : trois directions (A Klein,
B Papier, C Pastel tech), puis la synthèse retenue **B × A** en registre vitrine (**D**), en
registre outil (**E**) et son système (**F** : espacements, typographie, composants, tableau).

Références étudiées et mesurées dans un navigateur :

- **america.gov** — contenu centré sur ~930 px, sections de 144 px de marge, titre sérif 96 px
  (interlettrage −6 %), sous-titre 21 px à 65 % d'opacité sur ~420 px, cartes très arrondies,
  boutons en pilule.
- **realfood.gov** — fond crème `#FDFBEE`, une section ≈ un écran (marges 100 à 300 px), pastille
  d'étape en tête de section, chiffres en **blocs pleins** (valeur dedans, légende dessous).
- **hermesagent.com** — bleu Klein pur (`#0000F2`), blanc cassé `#F2F2F2`, titres condensés très
  fins (Oswald 200), navigation en capitales espacées.

État du code (faits) :

- La charte vit à **trois** endroits : `config.COLOR_*` (`src/obole/config.py:1416-1424`), l'objet
  `C` de `src/obole/web/theme.js` (charte Plotly) et les variables `:root` de
  `src/obole/web/style.css:2-49`.
- Cette centralisation est **incomplète** : `style.css` contient encore **63** couleurs
  hexadécimales littérales hors `:root` (`#BFDBFE`, `#FFFBEB`, `#991b1b`, `#92400e`…). Aucun JS
  hors `theme.js` n'en contient.
- Une seule police vendorisée : `src/obole/web/vendor/inter/` (`style.css:64`).
- Aucun jeton d'espacement : les marges sont des littéraux (`.wrap` `20px 24px 80px`,
  `style.css:71`), seul `--radius: 14px` est factorisé.
- Deux e2e figent l'ancienne charte : `web-tests/e2e/valorisation.spec.js:193,197`
  (`#2563EB`) et `web-tests/e2e/measure.spec.js:59` (`#2563EB` / `#DC2626`).
- PRD §8.2 décrit déjà la bonne sémantique des bandes (« bleu pâle sous la droite = décote, rouge
  pâle au-dessus = surcote ») : la charte la **rend visible**, elle ne la change pas.

## 2. Objectif

Une charte unique, centralisée en jetons, appliquée à toute l'application. Fond **crème**,
**bleu électrique** pour l'action et le « bien », **mauve rosé** pour la droite d'Obole, **pêche**
pour la valorisation, et deux registres de densité (vitrine et outil). On ouvre une fiche et on
lit en un coup d'œil où se situe le cours par rapport à sa droite.

## 3. Non-objectifs

- **Aucun calcul ne change** : régression, seuils, labels, potentiels, MA. Pas de nouvel
  indicateur.
- Pas de thème sombre (un seul thème clair, comme aujourd'hui).
- Pas de refonte de la navigation : la coquille de #28/#29 (rail d'espaces, onglets de section,
  espaces en pages) reste telle quelle ; seuls son habillage et ses cotes changent.
- Pas de réorganisation du contenu des sections au-delà du Résumé : les autres sections
  reçoivent la charte, pas une nouvelle architecture. Une refonte de contenu = un chantier à part.
- Pas de CDN ni de build front : les polices sont vendorisées comme Inter.
- Pas d'animation décorative.

## 4. Exigences

### Jetons

- 4.1 **Source unique** : chaque couleur est un jeton de `:root`, miroir de `config.COLOR_*` et de
  `theme.js::C`. Plus aucun hexadécimal littéral dans `style.css` hors `:root`.
- 4.2 **Palette** (valeurs du panneau F, ajustables à l'implémentation si un contraste échoue) :

  | Rôle | Jeton | Valeur |
  |---|---|---|
  | Fond papier | `--bg` | `#FAF6EE` |
  | Fond du rail, en-têtes de tableau | `--bg-sunk` | `#F3EDE1` |
  | Carte | `--card` | `#FFFFFF` (`#FFFDF8` pour les champs) |
  | Filet | `--border` | `#EEE6D6` (`#E2D9C6` sur contrôle) |
  | Encre | `--text` | `#1A1A2E` |
  | Encre douce | `--text-soft` | `#55566E` |
  | Électrique (action, cours, « bien ») | `--accent` / `--good` | `#2D4BFF` |
  | Bien pâle | `--good-bg` | `#E9EDFF` (texte `#1B33B8`) |
  | Mal (framboise) | `--bad` | `#C81E45` |
  | Mal pâle | `--bad-bg` | `#F8E0E6` (texte `#8E1230`) |
  | Mauve · fond / trait | `--mauve` / `--mauve-ink` | `#E4CBEE` / `#9550B4` |
  | Pêche · fond / trait | `--peche` / `--peche-ink` | `#F9D2B4` / `#C9611E` |

- 4.3 **Deux tons par couleur douce** : le pastel ne sert qu'aux **fonds** (bandes, blocs,
  pastilles), le ton saturé aux **traits et au texte**. Un trait pastel sur crème est illisible.
- 4.4 **Rôles fixes** : électrique = action, cours et « bien » ; mauve = la droite d'Obole et ses
  bandes ; pêche = prix juste, valorisation, projection ; framboise = « mal » seulement. Le pêche
  n'exprime **jamais** un jugement (il ne doit pas se lire comme un rouge atténué).
- 4.5 **Espacements** : jetons `--sp-1` … `--sp-8` = 4, 8, 12, 16, 24, 32, 48, 96 px, avec leurs
  usages (panneau F). Rayons : 10 px (contrôle), 16 px (carte), 999 px (pastille).

### Typographie

- 4.6 Trois familles, toutes vendorisées en woff2 (licence OFL) :
  **Oswald** 200/300 pour les chiffres-héros et chiffres-clés, **Instrument Serif** pour les
  titres de section et de carte, **Inter** pour le texte et les données.
- 4.7 Échelle : verdict 72 px (vitrine jusqu'à 152 px), chiffre-clé 32-36 px, titre de carte
  20-24 px, titre de vue 28 px (vitrine 40-56 px), texte 14 px, données 13 px, libellé 12 px
  **minimum**.
- 4.8 Tout chiffre affiché utilise `font-variant-numeric: tabular-nums`.

### Densité

- 4.9 **Registre outil** (fiche, screener, portefeuille, watchlist) : 12 px entre cartes, 16 px
  entre rangées, rangées de tableau de 40 px. Sur une fenêtre de 1280 × 800, le Résumé montre
  **sans défiler** le verdict, les chiffres-clés et le graphe héro.
- 4.10 **Registre vitrine** (accueil, en-tête d'un espace, états vides) : 64 à 96 px entre bandes,
  une idée par bande, pastille d'étape en tête de bande.
- 4.11 **Au plus trois blocs pleins par écran** (valeur dedans, légende dessous) ; le reste en
  cartes blanches.

### Lecture de la valorisation

- 4.12 Le graphe héro teinte ses bandes σ **selon leur polarité** (au-dessus de la droite :
  framboise pâle ; autour : neutre ; en dessous : électrique pâle) et **allume** la bande où se
  trouve le dernier cours ; une étiquette donne la valeur σ au bout de la courbe.
- 4.13 Une **règle des zones** à côté du graphe nomme les zones et marque celle du cours
  (`aria-current`). Ses libellés, bornes et polarités viennent de
  `DISTANCE_SIGMA_LABELS` / `LABEL_POLARITY` via `/api/meta` : **aucun seuil littéral**.
- 4.14 Les pastilles σ (screener, watchlist, en-tête) reprennent les mêmes teintes.

### Accessibilité

- 4.15 Contraste AA : texte ≥ 4.5:1, gros chiffres et traits ≥ 3:1, sur chaque fond où ils
  apparaissent (crème, blanc, blocs pleins).
- 4.16 Les couleurs à distinguer diffèrent aussi en clarté (bleu/framboise ne reposent pas sur la
  seule teinte).

## 5. Critères d'acceptation

- [ ] `grep -cE "#[0-9A-Fa-f]{3,6}\b"` sur `style.css` hors bloc `:root` renvoie 0.
- [ ] `config.COLOR_*`, `theme.js::C` et `:root` portent les mêmes valeurs (test de parité ajouté
      à `web-tests/`).
- [ ] Oswald et Instrument Serif sont servis depuis `src/obole/web/vendor/` ; aucune requête
      réseau externe au chargement (vérifié en e2e).
- [ ] Les e2e `valorisation.spec.js` et `measure.spec.js` lisent la couleur depuis `theme.js`
      au lieu d'un hexadécimal figé, et passent.
- [ ] À 1280 × 800, le Résumé de `RI.PA` montre verdict, chiffres-clés et graphe sans défiler
      (capture e2e).
- [ ] Le graphe héro allume la bande σ du dernier cours et la règle des zones marque la même
      zone que le label serveur (test Vitest sur un z de chaque zone).
- [ ] Aucun seuil σ littéral ajouté au JS (le test de parité `labels-parity.test.js` reste vert).
- [ ] Contrastes vérifiés et consignés dans `design.md` (tableau rôle → paire → ratio).
- [ ] `design.md` §System/§Tokens et PRD §8.1-8.2 décrivent la nouvelle charte ; CLAUDE.md
      §Conventions renvoie à `design.md`.
- [ ] `pytest -m network` vert (calibration Pernod).

## 6. Invariants préservés

- La calibration Pernod (`z = −3.81`, ±0.15) reste verte : `drawChart`, `computeLive` et
  `olsLog` ne changent que leurs **couleurs et tracés**, jamais leurs calculs.
- **Bleu = bien, rouge = mal, jamais vert/rouge** ; les rachats restent bleus.
- Les seuils restent à source unique (`config.py` → `/api/meta`).
- La coquille de navigation (#28/#29) : rail d'espaces vs onglets de section, espaces en pages,
  Échap, `--head-top` / `--head-h` pour tout élément collant.
- `.charts-grid` reste en `flex-wrap` (plancher 380 px), jamais en `grid`.
- Règles de graphiques de `design.md` (≤ 6 points en ligne + marqueurs, area fill 6-8 %).

## 7. Jalons

- **J0 — Jetons et polices.** Vendoriser Oswald et Instrument Serif ; poser les jetons de couleur,
  d'espacement et de rayon dans `:root` ; aligner `config.COLOR_*` et `theme.js::C` ; test de
  parité. Valeurs **inchangées** à ce stade : aucun rendu ne bouge.
- **J1 — Purge des littéraux.** Remplacer les 63 hexadécimaux de `style.css` par des jetons
  (rendu inchangé, vérifié par captures avant/après).
- **J2 — Bascule de palette.** Nouvelles valeurs de jetons ; e2e des couleurs branchés sur
  `theme.js` ; contrastes vérifiés.
- **J3 — Typographie et densité.** Échelle typographique, registre outil sur la fiche (en-tête,
  onglets, cartes, tableaux), rail.
- **J4 — Résumé et graphe héro.** Verdict + trois blocs pleins, bandes σ teintées, bande du cours
  allumée, étiquette σ, règle des zones. Jalon 🟠 : `pytest -m network` obligatoire.
- **J5 — Sections et espaces.** Charte appliquée aux autres sections de la fiche, puis aux
  espaces (screener, portefeuille, watchlist, calendrier, indices, paramètres) ; registre vitrine
  pour l'accueil et les en-têtes d'espace.
- **J6 — Documentation.** `design.md`, PRD §8, CLAUDE.md §Conventions ; captures de référence.

## 8. Note de reprise

**Jalons J0 à J6 réalisés** sur la branche `feat/charte-graphique` (non fusionnée) ; repère de
retour : tag `avant-charte-48` sur `main`. Exécution orchestrée : lot 1 (jetons, polices,
purge des littéraux, palette), lot 2 en six équipes parallèles (coquille et accueil ; Résumé
et graphe héro ; sections à graphes ; Valorisation, Thèse, Résultats ; Screener, Indices,
Calendrier, Paramètres ; Portefeuille et Watchlist), lot 3 (seconde passe du graphe héro,
corrections), lot 4 (finitions transverses), puis documentation.

Points tranchés en cours de route :

- **Dividende** : teal conservé (catégoriel), assombri à `#0D7A70` pour l'AA.
- **Moyennes mobiles** : MM courte encre douce pleine, MM longue encre pointillée.
- **Logo** : mot « Obole » en Instrument Serif.
- **Contrastes** : `--peche-ink` / `--mauve-ink` échouent en texte sur leur pastel ; jetons
  `--peche-text` / `--mauve-text` ajoutés (tableau des ratios dans `design.md`).
- **Densité** : l'utilisateur a jugé la maquette « outil » (panneau E) trop dense pour la
  fiche Pernod ; le Résumé livré est plus aéré. Le critère « graphe entier sans défiler à
  1280 × 800 » est relâché en « haut du graphe visible » (verdict et blocs d'abord).
- **Règle des zones** : rangée **sous** le graphe (et non colonne à droite), pour ne pas
  doubler les libellés de bornes.

Vérifié sur la branche intégrée : lint, format, mypy, pytest hors réseau, `pytest -m network`
(Pernod), Vitest, e2e complet ; inventaire des liaisons d'`index.html` (aucune métrique
perdue : seules la jauge, remplacée par la règle des zones, et des libellés reformulés ont
changé).

**Fusionné dans `main`** après revue de l'utilisateur ; le tag `avant-charte-48` reste le
point de retour à l'état antérieur.

Constat hors périmètre (préexistant, non corrigé) : un changement de hash interne vers
`#<ticker>/these` sans clic d'onglet ne déclenche pas le chargement de la thèse (l'onglet,
lui, fonctionne).

- **Suite : colonne de lecture** — le Résumé remplace bande verdict, règle des zones et
  section « Indicateurs » par la colonne de lecture à droite du graphe (plan
  `plan-5-resume-colonne.md`).
- **Suite : réglages intégrés au graphe et rail repliable** — titre de carte supprimé,
  cinq interrupteurs d'affichage sur une ligne en tête (style interrupteur), ligne unique
  sous le tracé (pastilles de dates encadrant le curseur, filet, Synchro et Fenêtre fixe à
  droite), boutons-icônes Export CSV / Événements / bascule de colonne, et rail gauche
  repliable mémorisé en `obole.rail.collapsed` (exception documentée dans `design.md`
  §Navigation).
- **Suite : colonne de lecture compacte** — la bascule « dessous » et la préférence
  `obole.resume.kpiLayout` sont supprimées (une seule disposition à côté du graphe, repli
  responsive conservé sous 1100 px en grille de deux cartes, puis une colonne à 560 px et
  moins) ;
  cartes compactes 12 × 16 px, valeur Oswald 32 px et pastille de jugement sur la même ligne
  (repli sous la valeur si la largeur de carte manque), lignes de liste 32 px sur une seule
  ligne (troncature avec info-bulle) ; la colonne est étirée sur la hauteur du bloc graphe
  (`align-items: stretch`) et son bas coïncide avec `.hero-chart-row` à 1280, 1440 et
  1680 px, rail ouvert ou replié ; la hauteur du tracé reste inchangée et un « i » ouvert ne
  l'étire pas (seule la colonne dépasse temporairement).
