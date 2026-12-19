# Design

Le langage visuel : charte, jetons et conventions de graphiques.

## System

- Pas de design system externe ni de build : CSS écrit à la main, Alpine.js pour
  l'interactivité, Plotly pour les graphes. Bibliothèques vendorisées, aucune dépendance
  CDN.
- Un seul thème clair ; la charte (#48) vit en **jetons** dans `:root` de `style.css`,
  miroir de `config.COLOR_*` (serveur) et de `C` (`src/obole/web/theme.js`) : la parité est
  testée (`web-tests/charte-parity.test.js`), et **aucune couleur littérale** n'est admise
  hors `:root` (garde en grep).
- **Trois familles de police**, vendorisées (OFL) : **Oswald** 200/300 pour les chiffres
  (verdict 72 px, chiffre-héros 56 px, chiffre-clé 28-36 px), **Instrument Serif** pour les
  titres (vue 32 px, carte 20-22 px, jamais sous 20 px), **Inter** pour le texte (14 px) et
  les données (13 px). **Aucun texte sous 12 px.**
- **Deux registres de densité.** *Outil* (fiche, tableaux) : 16 px entre cartes, 24 px de
  rembourrage, rangées de tableau 40 px. *Vitrine* (accueil, accueil du screener, états
  vides) : bandes de 64-96 px, titre serif 40-56 px, une idée par bande. L'utilisateur a
  jugé la maquette « outil » trop dense : **dans le doute, plus d'air**.
- **Au plus trois blocs pleins par écran** (valeur dedans, légende dessous) ; le reste en
  cartes blanches.

## Tokens

| Rôle | Jeton | Valeur |
| --- | --- | --- |
| Fond papier / enfoncé (rail, en-têtes de tableau) | `--bg` / `--bg-sunk` | `#FAF6EE` / `#F3EDE1` |
| Carte / champ | `--card` / `--field` | `#FFFFFF` / `#FFFDF8` |
| Filet / filet de contrôle | `--border` / `--border-strong` | `#EEE6D6` / `#E2D9C6` |
| Encre / encre douce | `--text` / `--text-soft` | `#1A1A2E` / `#55566E` |
| Électrique : action, cours, « bien » | `--accent` = `--good` | `#2D4BFF` |
| Bien pâle (fond / texte) | `--good-bg` / `--good-ink` | `#E9EDFF` / `#1B33B8` |
| Framboise : « mal » seulement | `--bad` ; `--bad-bg` / `--bad-ink` | `#C81E45` ; `#F8E0E6` / `#8E1230` |
| Neutre | `--neutral` / `--neutral-bg` | `#5F6074` / `#F1ECE2` |
| Mauve : droite d'Obole (fond / trait / texte sur fond) | `--mauve` / `--mauve-ink` / `--mauve-text` | `#E4CBEE` / `#9550B4` / `#6B2E86` |
| Mauve clair (Écart-type du Résumé) | `--mauve-soft` | `#F4E9F8` |
| Pêche : prix juste, valorisation (fond / trait / texte sur fond) | `--peche` / `--peche-ink` / `--peche-text` | `#F9D2B4` / `#C9611E` / `#7A3509` |
| Dividende (catégoriel, jamais un jugement) | `--teal` / `--teal-bg` | `#0D7A70` / `#DCF3F0` |

- **Deux tons par couleur douce** : le pastel ne sert qu'aux **fonds**, le ton saturé
  (`-ink`) aux **traits**, le ton profond (`-text`) au **texte posé sur le pastel**.
- **Sémantique** : bleu = bien, rouge = mal — **jamais vert/rouge**. Le champ `good` d'un
  `ScoredValue` pilote la couleur (True = bleu, False = rouge, None = neutre). Le pêche
  n'exprime **jamais** un jugement. Dans les listes denses (synthèse, mini-graphes), le
  jugement passe par une **pastille point de 6 px** devant la valeur, pas par la couleur du
  texte entier ; une valeur sans jugement n'a pas de point.
- Les rachats d'actions sont **toujours en bleu** : un retour à l'actionnaire n'est pas un
  signal négatif.
- Palette catégorielle : électrique, teal, mauve-ink, pêche-ink, encre douce — pas de rouge
  ni de vert. Moyennes mobiles : MM courte encre douce pleine, MM longue encre pointillée.
- Espacements `--sp-1…8` = 4, 8, 12, 16, 24, 32, 48, 96 px ; rayons 10 (contrôle), 16
  (carte), 999 (pastille) ; une seule ombre.
- **Contrastes mesurés (AA)** :

  | Paire | Ratio |
  | --- | --- |
  | encre douce / fond papier | 6.62 |
  | électrique / blanc (texte, boutons) | 5.90 |
  | framboise / blanc | 5.63 |
  | bien-ink / bien pâle | 8.15 |
  | mal-ink / mal pâle | 7.37 |
  | mauve-text / mauve | 5.96 |
  | mauve-text / mauve-soft | 7.57 |
  | pêche-text / pêche | 6.37 |
  | teal / blanc | 5.20 |
  | neutre / neutre pâle | 5.23 |

  `--peche-ink` sur pêche (2.9) et `--mauve-ink` sur mauve (3.5) **échouent** pour du texte :
  d'où les jetons `-text`.

## Components

- **Graphe héro (#48)** : seul l'intervalle −2σ…+2σ est voilé, chaque zone serveur
  (`DISTANCE_SIGMA_LABELS` / `LABEL_POLARITY` via `/api/meta`) selon sa polarité, la zone du
  dernier cours **allumée** et sa borne en plein. Droite d'Obole mauve 2 px, bornes ±1σ/±2σ
  en pointillés mauve légers, cours électrique 2 px, grille horizontale seule. Une seule
  étiquette de lecture (pastille du curseur « cours · z σ »). `hero-zones.js::zoneIndex` et
  `zoneFill` pilotent le tracé (testés contre le label serveur) ; la règle des zones sous le
  graphe a disparu.
- **Colonne de lecture du Résumé (suite #48)** : plus de bande verdict séparée ni de section
  « Indicateurs » — chaque chiffre n'apparaît qu'une fois dans le Résumé. Le graphe héro tient
  la colonne de gauche ; à droite, une **seule disposition** : la colonne de 320 px
  (`aside.hero-read`) **à côté** du graphe, sans bascule utilisateur ni préférence
  `localStorage`. Seul le **repli responsive** subsiste : sous 1100 px de fenêtre, elle passe
  sous le graphe en grille de deux cartes par rangée, puis en colonne unique à 560 px et
  moins (adaptation à l'écran, pas un choix). Elle porte quatre **cartes compactes** — Performance
  passée (mauve), Écart-type (mauve clair `--mauve-soft`), Distance à la droite (blanche),
  Potentiel / an · 5 ans avec le 10 ans en sous-ligne 12 px (bleu) — puis une liste blanche
  compacte (Prix juste + note en `title`, tendance ou corrélation/bêta pour un ratio, lignes
  de 32 px sur une seule ligne, libellé long tronqué avec le texte complet en `title`). Carte
  compacte : rembourrage 12 × 16 px ; ligne 1 = titre 13 px/600 + bouton « i » à droite ;
  ligne 2 = valeur Oswald 32 px + unité à sa suite, et **pastille de jugement alignée à droite
  sur la même ligne** (plus de pastille sur sa propre ligne ; si la largeur de carte manque,
  la pastille passe à la ligne suivante, alignée à droite, plutôt que de recouvrir la valeur).
  Le champ `good` pilote le point de 6 px (bleu/rouge, jamais vert) et
  le bouton « i » (24 px, zone cliquable 32 px) déplie une seule explication à la fois (Échap
  ou second clic referme) ; le « i » de la distance porte `verdictPhrase()`. **Règle de
  hauteur** : la grille du héro est en `align-items: stretch` et la colonne en `flex` /
  `gap: 8px` (`flex: 1 1 auto` sur les cartes) : à 1280 × 800, 1440 × 900 et 1680 × 1050,
  rail ouvert ou replié, le haut est aligné et `bas(.hero-read) = bas(.hero-chart-row)`
  (±1 px, le bloc graphe + curseur) — ni vide sous la colonne, ni débordement. Seul le texte
  du « i » ouvert peut dépasser temporairement. Les cartes montent une par une (0,5 s,
  décalage 120 ms) au premier défilement ≥ 16 px ou au plus tard 1,2 s après le rendu du
  graphe, une fois par fiche chargée ; `prefers-reduced-motion` les affiche immédiatement. En
  tête de carte, plus de titre « Cours et droite d'Obole » : cinq interrupteurs d'affichage
  (Dividendes réinvestis, Moyennes mobiles, Échelle log, Événements, Transactions)
  partagent une seule ligne au-dessus du tracé (la ligne des outils se replie à droite sous
  les interrupteurs quand la largeur ne suffit pas, sous environ 1440 px), puis la plage de
  dates, la puce de fenêtre de confiance et deux boutons-icônes 32 px (Export CSV, Événements
  avec compteur). Sous le tracé, une ligne unique encadre le curseur de période de deux
  pastilles de dates françaises courtes (début et fin visibles), sépare d'un filet vertical
  puis place à droite les deux interrupteurs « Synchroniser la droite avec la période » et
  « Fenêtre fixe » (avec son sélecteur de taille quand elle est active) ; le bloc
  `.hero-controls` et ses groupes Régression / Affichage ont disparu, chaque liaison native
  (`x-model`, `:disabled`, `@change`, `:title`) étant conservée. Les interrupteurs reprennent
  le style de la maquette (libellé + piste 30 × 18 px, bouton blanc) : affichage allumé en
  `--mauve-ink`, régression allumée en `--accent`, éteint en `--border-strong`.
- **Format français à l'affichage** : virgule décimale, signe moins typographique, montants
  d'axe en k / M / Md (`separators: ", "`), sans toucher aux valeurs.

- **Graphiques ≤ 6 points** : ligne + marqueurs, jamais de barres (aspect histogramme
  vide). Concerne les rachats, la génération de cash, les mono-montants courts.
- **Area fill** : sous les courbes simples (mono, combo, rachats), opacité 6-8 %. Pas de
  fill sur les multi-séries (superposition illisible).
- **Cartes wide** : dividend-kpi, dividend-hist, buyback-hist, versements — les échelles
  temporelles différentes (dividendes 20-40 ans vs rachats 4-5 ans) sont séparées
  visuellement.
- **Mini-charts** : 220 px de haut (CSS `.mini-chart`), cohérent avec le layout Plotly.
- **Watchlist** (#25) : espace plein écran (même gabarit que Screener/Portefeuille), barre
  de tiers avec compteurs, tableau dense à première colonne gelée. La **source du prix
  juste** est un badge neutre (`calc` / `droite`) — jamais une couleur de jugement ; la
  marge et l'écart suivent la polarité bleu/rouge. L'**étoile** du header est l'action
  d'appartenance (popover des 3 tiers), le **chip de référence** de la barre de période
  porte la fenêtre de confiance (prix bruts) et ses stats (`z`, σ). Son popover est en
  **items bloc** (libellé + date sur deux lignes), pas la grille des tiers : une grille
  16 px/1fr sans colonne de coche cassait les libellés en un mot par ligne. Une fiche qui a
  une référence s'ouvre en **prix bruts** (vue référence), dividendes décochés.
  La watchlist est en **total-return** (dividendes réinvestis) : σ/écart/Pot. 5A sont lus
  sur la droite ajustée ; le prix juste d'une ligne sans valorisation enregistrée est le
  prix d'entrée à 12 %/an jusqu'à la droite à 5 ans. La légende du tableau le dit
  explicitement, et rappelle que la fiche garde la droite brute de valorisation.
  La vue par défaut est un **tableau de bord de trois colonnes de tier** (#26) : cadran de
  marge moyenne par tier (SVG 180°, bleu/rouge), cartes avec cadran de marge, z, Pot. 5A et
  sa source, prix juste et sa source, sélecteur de tier, ouverture. Bascule Tableau pour le
  tri dense.
  Depuis #26.1, la carte est compacte (118 px, tête de tier 41 px) : mini-cadran 44 px
  **décoratif**, valeur de marge en texte HTML (un `<text>` SVG serait illisible à cette
  taille), métriques en 2 colonnes (Prix juste pleine largeur), pied 24 px. Le titre n'est
  plus un bouton : « Voir » est la seule ouverture ; le ✕ est nommé ; les sections ont un
  `h4`/`aria-labelledby`. À 390 px, les métriques passent à 1 colonne et l'en-tête de modale
  se replie. Les règles sont scopées sous `.wl-card`/`.wl-tier-head` (le duel garde ses
  cadrans). Le **jeu de convictions** est un duel plein écran (deux cartes, VS, progression,
  12 minimum) puis un résultat (rang, « Tier actuel → suggéré », **indice absolu 0-100**
  avec le nombre de duels sous le cadran, Δ, compteurs par tier). Depuis #27, le résultat
  rappelle la **ligne des seuils** (« Tier 1 ≥ 57 · Tier 2 ≥ 43 · indice 0-100, 50 = neutre »),
  affiche un tier vide avec **zéro** au lieu de le combler, et pose deux badges :
  **« conservé »** (moins de 2 duels, tier actuel gardé) et **« limite »** (indice à 2 points
  ou moins d'un seuil — bleu clair, informatif, la règle ne change pas). Le message « Aucun
  changement » remplace l'action quand les tiers sont confirmés ; « Appliquer les tiers »
  reste alors désactivé. La modale Paramètres a une section **Conviction** (deux seuils
  0-100, aperçu « valeur / 100 ») et **une seule paire** Enregistrer / Rétablir pour tous
  les groupes (`.settings-actions`). À 390 px, la colonne Rang et le nom long s'effacent
  pour que le tableau tienne dans la largeur.
- **Calendrier** (#47) : espace plein écran, deux vues des **mêmes** événements, la
  **liste par défaut** (groupée par date, jour passé atténué avec mention « passé »)
  et une **grille mensuelle** (sept colonnes, lundi premier, navigation mois
  précédent / suivant). Une case « Inclure mes indices » étend le périmètre. Trois
  badges **catégoriels** par type — Résultat (bleu), Détachement (teal), Paiement
  (violet) : aucune couleur de jugement. Le montant affiché est le **dernier
  dividende versé** ; une ligne détenue ajoute le total attendu (quantité ×
  montant). Un clic ouvre la fiche : onglet **Résultats** pour un résultat,
  **Dividende** pour un dividende.
- **Monde de Markovitz** (#33) : table de six mesures (σ de bande, z, pente, MM
  court/long, confiance `1 − R²`) en bas de la section **Valorisation**, dans une
  carte `wide`. Fenêtres `Réf.`, `1A`, `5A`, `10A`, `20A`, `MAX` (source
  `/api/meta`) et bascule brut/ajusté ; recalcul client, comme le graphe héro.
- **Valorisation — graphe à couches** (#34) : carte « Prix et valorisation » de la vue
  Graphique. **Trois familles de couleurs seulement** : bleu (`C.accent`) pour le cours et
  le prix juste, **pêche** (`C.valo` = `C.pecheInk`) pour la valorisation, la projection et
  l'éventail, **vert (`C.teal`) pour le dividende — couleur de catégorie, jamais un
  jugement** ; le bleu/rouge ne sert qu'au verdict (couloir, statut, pied). Fenêtre de
  10 ans + horizon 5 ans (zone future teintée, trait « aujourd'hui »). La valorisation est
  un **escalier sans remplissage**, le **prix juste un rond creux posé sur « aujourd'hui »**
  (plus de ligne dans le passé), le scénario central une pointillée pêche reliée au cours.
  L'éventail (couche Scénarios, **éteinte par défaut**) ouvre croissance −3 pts et
  multiple −4 ; une valeur hors cadre garde sa pastille « ↑ ». Les pastilles-interrupteurs
  (couloir, scénarios **quand l'éventail est réellement traçable**, dividende) sont des
  `<button aria-pressed>` HTML, pas une légende Plotly : un clic redessine sans requête. Le
  dividende vit dans un étage bas (≈ 20 %), l'année civile en cours est un bâton **creux**,
  l'axe X est ancré sous cet étage. Le pied remplace la légende CAGR : **trois lignes
  toujours** (cours sur la fenêtre, métrique depuis son premier exercice, dividende sur ses
  années **complètes**), « — » quand un CAGR n'est pas calculable. Fenêtre, éventail,
  plafond d'échelle et seuil de statut viennent de `config.py` via `/api/meta`.
- **Règle de mesure** (#35) : sur le seul graphe héro, un **clic droit glissé** A→B mesure
  l'écart entre deux points de la série affichée (variation, CAGR masqué sous un an, dates et
  durée, prix, positions σ, et sur une chute la hausse de retour). La mesure reste au
  relâchement et s'efface par Échap ou clic gauche ; tout redessin (période, toggle, ticker)
  ou changement d'échelle (zoom, redimensionnement) l'efface au lieu de la reprojeter.
  **Bleu = hausse, rouge = chute**, étiquette tenue dans le cadre (`clamp`/`centerX`). Le
  curseur vit dans une couche distincte et n'est pas modifié.
- **Résultats d'entreprise** (#46) : un **onglet de section à part** (`#<ticker>/resultats`,
  entre Thèse & Société et Valorisation), pas un bloc dans la thèse. Trois cartes au
  **même gabarit** (`.res-card`, rembourrage 18 × 22 px), chacune sous un `h2` de
  section comme « Profil société » : **Suivi** (échéance + points de contrôle),
  **Fiches de résultats** (en-tête : compteur à gauche, **« Copier la consigne »** en
  bouton primaire à droite ; état vide en trois étapes numérotées ; historique
  dépliable, sources en badges neutres, suppression confirmée), puis **Sources de la
  société** (site IR, ISIN, LEI). Le formulaire est une grille à largeurs mesurées
  (site IR fluide, ISIN 170 px, LEI 250 px, bouton aligné sur les champs), repliée en
  deux colonnes sous 900 px et une sous 520 px. Aucune couleur de jugement : les
  types de source et le compteur restent neutres.
- **Résumé financier et carte Métier** (#49) : pour une financière, les lignes sans
  objet disparaissent (jamais « -- ») — Marges, ROCE/ROIC, Dette nette/EBITDA,
  couverture des intérêts, P/FCF, P/OCF, P/S, croissance du CA. La carte **Métier**
  affiche les KPI du profil : banque = coefficient d'exploitation et coût du risque
  (pb) ; assureur = croissance de la CSM 1A. Santé porte le ratio CET1 (banque) ou le
  ratio Solvabilité II (assureur). Dans la calculatrice, le **P/TBV justifié** est un
  multiple suggéré cliquable, stylé en **pêche** (`--peche` / `--peche-text`, tonalité
  valorisation) — jamais bleu/rouge, réservés au jugement `good`.
- **Quantitatif des financières (#51)** : les cartes ne sont plus figées en JS ; la
  taxonomie `config.FINANCIAL_QUANT_GROUPS` est servie par `/api/meta`
  (`financial_quant_groups`) et le front choisit le jeu selon `identity.financial_profile`
  (`bank`, `insurer`, `other`, repli `other`), en ne gardant que les métriques présentes.
  Une banque lit ROTE · ROE · ROA, coefficient d'exploitation, coût du risque (pb),
  encours de crédits, CET1, actif net tangible par action et bilan ; un assureur lit
  ROE · ROA, ratio combiné dommages, CSM, capitaux propres + CSM nette (et par action)
  — l'actif net tangible par action reste **secondaire**, derrière la CSM, car sous IFRS 17
  l'actif net comptable sous-estime l'assureur — puis Solvabilité II et bilan. Le ratio
  combiné suit le seuil `RATIO_THRESHOLDS` (bleu sous 100 %, rouge au-dessus). Dans la
  calculatrice, un assureur propose PER, P/(CP+CSM) (base `csm_book`, sélectionnée par
  défaut) puis P/TBV ; banque et autre gardent PER puis P/TBV.
- **Comptes officiels ESEF** (#50) : dans la section Finance, la carte « Données
  complémentaires » signale les exercices issus des comptes officiels par des pastilles
  sobres **année + badge « ESEF »** (fond `--bg-sunk`, filet `--border-strong`, texte
  `--text` / `--text-soft`, 13 px pour l'année et 12 px pour le badge, sans couleur de
  jugement), avec le libellé accessible `Comptes officiels ESEF` sur le groupe et le
  badge. Les années sont triées de la plus récente à la plus ancienne ; le bloc est
  masqué quand `fundamentals.esef_years` est vide.
- **Dividende « en vigueur »** (#52) : sous le graphe **Dividend Yield**, l'info-bulle ⓘ
  explique la règle en une phrase (les k derniers versements en vigueur, acompte
  conservé jusqu'au solde, exceptionnels exclus). La carte **Versements** (wide, groupe « Détail des versements » en **bas** de la section : un réglage ponctuel) liste
  les 12 derniers versements (date FR, montant, sélecteur Ordinaire / Acompte /
  Exceptionnel construit depuis `config.DIVIDEND_MARK_KINDS`). Changer le sélecteur
  écrit la marque via l'API puis recharge la fiche. Quand `rhythm_alerts` est non vide,
  un bandeau sobre au-dessus de la liste dit « Rythme de versement à vérifier : le
  versement du JJ/MM/AAAA arrive N mois après le précédent. Acompte ? Marquez-le pour
  stabiliser le rendement. » et la ligne concernée est mise en évidence. Couleurs
  **neutres** (`--neutral-bg` / `--neutral`) ou pêche, jamais bleu/rouge : ce n'est pas
  un jugement ; aucun texte sous 12 px ; la grille des lignes se replie à 390 px
  (sélecteur pleine largeur sous la date et le montant).
- **Performance comparée des indices (#53)** : sous le tableau de chaque
  catégorie de « Mes indices », un bloc repliable **fermé par défaut** (données
  chargées à la première ouverture seulement). Graphe multi-lignes en base 100
  au début commun : chaque indice a sa teinte de la palette catégorielle
  `--series-1…10` (miroir `C.series` / `COLOR_SERIES`, reboucle au-delà de 10,
  jamais selon le rang) en trait de 1,6 px opacité 1, CAC 40 pointillé en encre
  (`--text`) ; ligne horizontale discrète à 100, grille horizontale seule,
  aucune légende Plotly. À droite du tracé, une colonne d'**étiquettes en bout
  de ligne** (`<button aria-pressed>`) porte pastille ronde, nom tronqué
  (`title` complet) et valeur base 100 entière en français, empilées sans
  chevauchement à la hauteur du dernier point visible (recalculées sur période,
  mise en avant, redimensionnement) : **seules les étiquettes** mettent une
  ligne en avant (survol/focus = aperçu, clic = fixation ; ligne 2,8 px, autres
  à opacité ~0,12) ; le survol du graphe affiche trait vertical pointillé,
  points à bord blanc et **info-bulle HTML** (date française, une ligne par
  série pastillée, CAC 40 inclus, triée décroissante), à droite du curseur ou à
  gauche dans la moitié droite du tracé. Puces 1A/3A/5A/10A/MAX et champs date
  début/fin bornés à l'historique commun (défaut 5A), rognage signalé.
  Tableau Indice / 1A / 3A / 5A / Période : pastille de la couleur de l'indice
  devant chaque nom (CAC 40 en encre), couleur bleu/rouge des cellules par écart
  à la médiane de la catégorie, trois intensités en `color-mix()` sur les
  jetons de `:root` (jamais de vert), CAC 40 neutre et exclu de la médiane,
  « — » si l'horizon n'est pas couvert ; une catégorie d'un seul indice reste
  sans couleur. Constantes dans `config.py` via `/api/meta` (`index_perf`).
- **Risque & dynamique** (#33) : deux étages à axe X partagé — chute
  depuis le plus haut (aire neutre gris/ardoise) et volatilité `RISK_VOL_WINDOW`
  (ligne d'accent). Le seuil d'anomalie est une pointillée neutre ; **seuls** les
  passages de volatilité au-dessus et le percentile en anomalie sont rouges.
  Plage propre (`riskStart`/`riskEnd`), puces `1A`/`5A`/`10A`/`20A`/`MAX`,
  **10 ans par défaut** : elle est indépendante de la plage du héro. Trois lignes
  factuelles (chute depuis le plus haut, volatilité et percentile face au CAC 40,
  12-1 hors dividendes) vivent dans l'info-bulle ⓘ de la barre de période.
  **Aucun verdict, aucune flèche d'achat ou de vente, aucun vert.**

## Navigation (coquille)

- **Deux rangs, deux sens.** Le **rail gauche** sort de la fiche : Analyse, Mes indices,
  Screener, Portefeuille, Watchlist, Calendrier, puis **Paramètres en pied** (séparé
  par un filet — ce n'est pas un espace de consultation). Les **onglets horizontaux** au-dessus du contenu
  changent de section DANS la fiche : Résumé, Quantitatif, Dividende, Finance,
  Thèse & Société, Résultats, Valorisation, Risque & dynamique.
- **Un espace est une PAGE, pas une couche.** Les six espaces sont des vues **sœurs** de
  l'analyse dans `.app-main` (`.app-view.view-<espace>`), sur lesquelles `x-show` bascule :
  le rail reste donc visible ET cliquable en permanence (sauf replié, voir l'exception
  ci-dessous), et passer d'un espace à l'autre est un clic. Avant, chaque espace était une modale plein écran (98vw) posée sur la
  fiche : elle recouvrait le rail, donc il fallait fermer pour changer d'espace. Les
  **couches secondaires** restent des overlays (zoom de graphe, export, événements, import
  CSV, jeu de conviction, détails du portefeuille) : ce sont des gestes ponctuels, ils
  doivent recouvrir et rendre la main en se fermant.
- **Pas de croix dans une vue** : on ne ferme pas une page. On en change (rail) ou on
  revient à Analyse ; Échap referme l'espace ouvert (`closeAnySpace`), après la couche du
  dessus s'il y en a une. **Pas de hash d'URL** pour un espace : `parseHash` départage la
  fiche et la section, et le bouton retour du navigateur ne quitte pas une vue.
- **Une vue n'impose ni hauteur ni défilement interne** (plus de `96vh`, plus de barre
  dans la barre) : c'est le DOCUMENT qui défile, comme pour la fiche. Un seul élément
  collant par vue s'accroche à `--head-top` — le bandeau du portefeuille, l'en-tête du
  tableau du screener. Le titre de la vue (`.view-head`) est un titre de page ordinaire :
  il défile. Corollaire mesuré : `.screen-table-wrap` ne doit créer AUCUN conteneur de
  défilement (`auto` comme `clip` rattachent le `sticky` de l'en-tête à une boîte qui ne
  défile jamais, l'en-tête partait alors à −763 px) ; la colonne « Entreprise » reste
  gelée par son propre `sticky left`. **Trade-off assumé** : sans conteneur, un tableau
  plus large que la fenêtre fait déborder le DOCUMENT en largeur, donc le défilement
  horizontal emporte aussi le contenu du rail — d'où son `left: 0` (accroche dans les deux
  axes), mesuré en e2e : `railX` ne bouge plus d'un pixel pendant un défilement X.
- **Une vue neuve se lit depuis son titre** : `openSpaceEntry` remet le document en haut
  (`scrollToTop`) à chaque changement d'espace — `x-show` ne touche pas au défilement, et
  sans ça on arrivait au milieu de la page suivante (titre à y = −568).
- **Re-cliquer l'entrée déjà active ne fait rien** (sinon : résultats du screener vidés,
  onglet du portefeuille retombé sur Résumé, et des requêtes inutiles) ; une vue montée
  **redimensionne ses tracés** (`resizeViewPlots`), car `responsive: true` n'écoute que
  `window.resize` — mesuré : hôte 378 px, SVG resté à 710 px.
- **Le retour dans une vue retrace la fiche** : masquée (`display: none`), elle donne une
  largeur nulle à Plotly ; `openSpaceEntry("analyse")` appelle donc `scheduleRedraw()`.
- Le rail est **étiqueté (176 px) à partir de 1280 px** de fenêtre ; en dessous il passe en
  **icônes seules (68 px)** jusqu'à 900 px, puis en **bandeau horizontal**. Le seuil est
  calculé : à 1280 px le contenu garde assez de largeur pour deux colonnes de graphes,
  en dessous un rail étiqueté coûterait plus qu'il n'apporte.
- Le contenu est **fluide, plafonné à 1560 px** (au lieu de 1100 px figés) : la largeur
  gagnée fait tenir une colonne de plus, elle n'étire pas les tuiles (plancher 380 px).
- **Exception voulue : rail gauche repliable (suite #48).** Un bouton en pied du rail
  (`aria-label="Masquer le menu"`, `aria-expanded`) replie complètement le rail : la
  grille `.app-shell` passe à une seule colonne de contenu (plafond 1560 px conservé) et
  l'état vit dans `localStorage` `obole.rail.collapsed`. Replié, un bouton fixe 32 × 32
  (`aria-label="Afficher le menu"`, `--card` + ombre de la charte, à `--head-top`) reste en
  haut à gauche dans une gouttière réservée pour ne jamais recouvrir la recherche ; il
  rouvre le rail. La préférence est appliquée dès le chargement du module `app.js` (pas de
  flash), et chaque bascule redimensionne les tracés Plotly visibles (`resizeViewPlots`).
  Sous 900 px (rail en bandeau horizontal), le bouton de repli est masqué et le rail reste
  affiché. Échap, la marque et les espaces gardent leur comportement.
- **La recherche est le rang 1 d'un en-tête collant à deux rangs** (recherche, puis
  onglets de section collés dessous), dans la colonne Analyse — ni dans le rail (le rail
  porte les *espaces*, pas l'entrée d'une espace), ni en bandeau global (une vue occupant
  la colonne, une barre globale n'aurait pas de place à elle). C'est ce rang qui
  **remplit** ce que la recherche laissait de vide à droite : le champ garde 420 px
  (au-delà, le regard perd le curseur) et les actions (Analyser, ↻, Retour) occupent la
  droite. Le bouton de retour est **en tête du groupe calé à droite** : il grandit vers la
  gauche et ne décale jamais « Analyser ». À l'accueil, le rang ne colle pas et devient un
  **héros centré** (un seul axe avec l'invite). Sous 900 px, plus rien ne colle et le rang
  passe sur deux lignes.
- L'entrée active du rail suit l'espace affiché ; au repos c'est **Analyse**. La marque
  ramène à l'accueil (aucune fiche, aucun espace, champ de recherche vidé).
- **Un seul espace affiché à la fois** : `openSpaceEntry` referme les autres avant
  d'ouvrir. Une modale du dessus cachait celle du dessous ; une vue, elle, s'empilerait
  visiblement (deux vues affichées, deux entrées actives).
- **Grille de cartes en `flex-wrap`, sans colonnes.** `.charts-grid` répartit les cartes
  par rangées (`flex: 1 1 380px`, plancher 380 px, `min-width: 0` pour rétrécir sous
  390 px de fenêtre). Grid a été écarté pour deux raisons mesurées : un
  `repeat(3, minmax(0,1fr))` forcé dès 1450 px laissait une colonne morte (443 px sur
  « Dividende par action » et « Payout », 887 px pour la carte seule de « Retour à
  l'actionnaire »), et `auto-fit` ne corrige que les groupes dont le nombre de cartes est
  un multiple du nombre de colonnes — 7 cartes en 3+3+1 laissaient encore 807 px à
  1440 px, et 4 cartes en 3+1 la même chose. Grid ne sait pas étirer une rangée
  incomplète ; flex si (la carte orpheline s'étire jusqu'au bord).
  Ce que décide la **taxonomie** (`config.DIVIDEND_GROUPS` / `QUANT_GROUPS`, champ
  `wide`), c'est quelles cartes sont pleine largeur **par nature** — « Métriques clés »
  l'est, parce que ses huit chiffres tiennent sur un rang en pleine largeur et sur trois
  rangs en tuile étroite. Nuance assumée : le flex étire AUSSI la carte orpheline d'un
  groupe impair (3+3+1 → la dernière occupe la rangée), ce qui est le prix payé pour
  supprimer la colonne morte. Ce n'est donc pas `wide` qui rend une carte large, c'est
  `wide` qui la rend large **même quand elle n'est pas seule sur sa rangée**.

## Accessibility

- Rail et onglets : entrée active marquée (`aria-current`), focus visible, navigation
  clavier. Les libellés des onglets sont toujours rendus (jamais une infobulle seule) ; en
  rail d'icônes, le `<button>` porte un `aria-label` (le nom de l'espace) en plus du
  `title` (son explication), donc il reste nommable une fois le libellé visuellement
  retiré — les infobulles n'existent pas au tactile.
- **Le rail n'est jamais recouvert** : les espaces sont des vues, pas des couches. Le
  passage d'un espace à l'autre se fait donc au clic comme au clavier (Tab dans le rail) ;
  Échap reste le raccourci de retour à Analyse.
- Fenêtre fixe du graphe héro : flèches ←/→ pour déplacer la fenêtre quand la zone est
  focus, `Shift` pour un pas fin.
- Contraste assuré sur les fonds colorés (bandes σ, matrice de corrélation).
