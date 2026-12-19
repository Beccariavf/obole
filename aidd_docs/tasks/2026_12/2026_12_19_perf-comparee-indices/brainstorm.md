---
status: approved
---

# Graphique de performance comparée par catégorie d'indices

Dans « Mes indices », chaque catégorie gagne un bloc repliable sous son tableau. Il compare d'un coup d'œil la trajectoire et la performance des indices de la catégorie, ce que le tableau Position σ / Pente / Tendance ne montre pas.

## Clair

- Le bloc se trouve sous le tableau de chaque carte `.idx-cat`. Il est **fermé par défaut à chaque visite** et rien n'est mémorisé. Ses données ne sont chargées qu'à l'ouverture.
- Le graphique superpose les indices de la catégorie en **base 100**, dividendes réinvestis comme les paniers. Une légende liste les indices. L'info-bulle donne, à la date survolée, la valeur de chaque indice.
- Lisibilité avec 10 lignes : toutes les lignes sont en encre douce fine. Survoler ou cliquer une ligne, ou son nom dans la légende, la colore et l'épaissit. Une seule couleur vive à la fois.
- Dates modifiables : des puces 1A / 3A / 5A / 10A / MAX et deux champs de date (début, fin). Le graphique repart en base 100 au début choisi.
- Début commun : la base 100 se pose à la première date où tous les indices existent. Une période qui commence plus tôt est rognée, et le graphique le signale.
- Ligne CAC 40 (`^FCHI`) en pointillé encre, sur le graphique et dans le tableau.
- Tableau 1A / 3A / 5A annualisé (CAGR), au dernier cours, plus une colonne « Période » qui reprend la plage du graphique.
- Couleur du tableau : bleu si l'indice fait mieux que la médiane de la catégorie, rouge s'il fait moins bien. L'intensité suit l'écart. Aucun vert.

## Supposé

- La période par défaut est 5A. Les horizons et la période par défaut vivent dans `config.py`, exposés par `/api/meta`.
- Le CAC 40 n'entre pas dans le calcul de la médiane. Sa ligne du tableau reste neutre, sans couleur de jugement.
- Sous un historique commun de 3 ou 5 ans, la cellule affiche « — » au lieu d'un chiffre extrapolé.
- La performance est calculée à partir des séries de panier déjà en cache. Aucune nouvelle source de données.
- Aucun outil MCP dans un premier temps.

## Ouvert

- CAC 40 brut (`^FCHI`, indice de prix) ou série dividendes réinvestis : la comparaison brute avantage les paniers d'environ 3 points par an.
- Catégorie d'un seul indice : faut-il quand même afficher le bloc, ou le masquer ?
