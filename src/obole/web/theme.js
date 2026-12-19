// Obole — charte couleur et constantes visuelles (charte #48 : bleu = bien /
// rouge = mal ; palette crème, électrique, mauve, pêche). Miroir de
// `config.COLOR_*` et des jetons `:root` de `style.css` (parité testée).
export const C = {
  // Rôles communs serveur / CSS / Plotly.
  bg: "#FAF6EE", card: "#FFFFFF", border: "#EEE6D6",
  accent: "#2D4BFF", good: "#2D4BFF", bad: "#C81E45", neutral: "#5F6074",
  goodBg: "#E9EDFF", badBg: "#F8E0E6",
  goodFill: "rgba(45,75,255,.10)", badFill: "rgba(200,30,69,.08)",
  grid: "#F1ECE2", text: "#55566E", ma1: "#55566E", ma2: "#1A1A2E",
  // Palette catégorielle et pastels de la charte : mauve = droite d'Obole /
  // bandes σ / badge « Paiement », pêche = valorisation / prix juste.
  mauve: "#E4CBEE", mauveInk: "#9550B4", mauveSoft: "#F4E9F8",
  peche: "#F9D2B4", pecheInk: "#C9611E",
  // Teinte « terre de sienne » : indice de consensus de la calculatrice de
  // prix juste (`.val-forecast`), désormais peint en pêche.
  brown: "#C9611E",
  // 2e couleur de la palette catégorielle unifiée (cf. conventions projet) :
  // sert les séries secondaires (rachats, 2e ligne de ratios, dividende) sans
  // rouge ni vert.
  teal: "#0D7A70",
  // Palette catégorielle des indices (#53) : une teinte par indice dans l'ordre
  // de la catégorie (jamais son rang), reboucle au-delà de 10. Miroir de
  // `config.COLOR_SERIES` et de `--series-1…10` (parité testée).
  series: [
    "#2D4BFF",
    "#0D7A70",
    "#9550B4",
    "#C9611E",
    "#1B33B8",
    "#6B2E86",
    "#7A3509",
    "#4FB3A9",
    "#8FA0FF",
    "#E39A5C",
  ],
  // Bleu clair : anneau de la diagonale de la matrice de corrélation (#17.3).
  // Contraste sur la cellule la plus saturée (corrélation 100 %) où l'accent
  // serait noyé.
  accentLight: "#C7D0FF",
  // Surlignage de la bande σ contenant le cours (graphe héro + curseur) :
  // deux fois plus dense que goodFill/badFill pour que la zone du cours
  // ressorte sans changer de teinte (charte #48 §4.12). `neutralBandFill` est
  // l'équivalent neutre de la bande allumée.
  goodBandFill: "rgba(45,75,255,.20)",
  badBandFill: "rgba(200,30,69,.16)",
  // Aire neutre de la section Risque & dynamique (#33) : la chute n'est ni
  // « bonne » ni « mauvaise », elle se lit en gris/ardoise.
  neutralFill: "rgba(107,108,128,.08)",
  neutralBandFill: "rgba(95,96,116,.16)",
  // lot 3 · équipe B2 — graphe héro allégé : voiles des zones σ bornés à
  // l'enveloppe ±2σ, la zone du dernier cours étant seule allumée.
  zoneGood: "rgba(45,75,255,.06)",
  zoneBad: "rgba(200,30,69,.05)",
  zoneGoodLit: "rgba(45,75,255,.14)",
  zoneBadLit: "rgba(200,30,69,.12)",
  // Graphe « Prix et valorisation » (#34) : trois familles de couleurs
  // seulement. Bleu = cours et prix juste (C.accent), pêche = valorisation,
  // projection et éventail, teal = dividende (C.teal).
  valo: "#C9611E",
  // Aire de l'éventail (couche Scénarios) : même pêche, très dilué.
  valoFill: "rgba(201,97,30,.08)",
  // Zone « future » du graphe (après aujourd'hui) et filet des repères : des
  // tons de papier, pas des couleurs de série.
  valoZone: "#FBF8F2",
  axis: "#E2D9C6",
  // Pastilles de l'éventail (bornes pessimiste/optimiste).
  mutedPill: "#8A8BA0",
  // Fond blanc du tracé (le graphe est posé sur une carte blanche).
  surface: "#FFFFFF",
  // Familles de polices (vendorisées dans `web/vendor/`).
  fontNum: "Oswald, Inter, sans-serif",
  fontText: "Inter, sans-serif",
  // lot 2 · équipe C : barres, remplissages et seuils des mini-graphes.
  bar: "rgba(45,75,255,.85)",
  barDim: "rgba(45,75,255,.55)",
  barTeal: "rgba(13,122,112,.85)",
  barTealDim: "rgba(13,122,112,.55)",
  lineFill: "rgba(45,75,255,.07)",
  goodHalf: "rgba(45,75,255,.5)",
  badHalf: "rgba(200,30,69,.5)",
  neutralHalf: "rgba(95,96,116,.5)",
  // lot 3 · CF : courbe benchmark du TWR (trait plein 1.25 px, encre à 55 %).
  benchmarkLine: "rgba(85,86,110,.55)",
};

// Échelle SÉQUENTIELLE monochrome de la matrice de corrélation (section Risque
// #17.3) : blanc (corrélation faible) → bleu de l'interface (corrélation forte,
// 100 %). `C.accent` (le bleu des boutons) est le PÔLE HAUT de l'échelle : la
// corrélation = 1 se lit dans le bleu de référence du produit, et le dégradé en
// part. Demande utilisateur : une seule teinte, cohérente avec l'UI.
// Consommée par `drawCorrelationHeatmap` (Plotly). Avec `zmin: 0, zmax: 1`, la
// borne 0.0 = blanc et la borne 1.0 = `C.accent` ; les valeurs négatives sont
// bornées au blanc.
C.corrScale = [
  [0.0, "#FFFFFF"], [0.25, "#EEF1FF"], [0.5, "#C9D2FF"], [0.75, "#7F93FF"], [1.0, C.accent],
];
