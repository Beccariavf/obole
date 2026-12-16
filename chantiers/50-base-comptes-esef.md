# #50 — Base de comptes officiels (ESEF) des valeurs françaises

> **Statut :** en cours · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟠
> **Branche proposée :** `feat/esef-collecte` puis `feat/esef-fiche` · **Taille :** 2 jalons

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

- yfinance plafonne à 4-5 exercices de comptes (`aidd_docs/memory/data.md` §Sources) : la
  qualité, la croissance et les CAGR de la fiche sont calculés sur une fenêtre courte.
- Depuis l'exercice 2020, les sociétés cotées sur un marché réglementé de l'UE publient leur
  rapport financier annuel au format **ESEF** : XHTML avec balises iXBRL des états financiers
  consolidés IFRS (taxonomie `ifrs-full` + extensions propres à chaque société).
- Le stockage officiel français (DILA, alimenté par l'AMF) est interrogeable par l'**API
  info-financière** (`https://www.info-financiere.gouv.fr/api/explore/v2.1`, jeu
  `flux-amf-new-prod`), filtrable par mnémonique Euronext
  (`identificationsociete_iso_code_tkr_iso_cd_tkr`), ISIN et extension du fichier ; chaque
  dépôt porte ISIN, LEI, date, titre et `url_de_recuperation` (téléchargement direct).
- Vérifié en brainstorm (décembre 2026) : dossiers ESEF trouvés pour Renault, Pernod Ricard,
  LVMH, Kering, Crédit Agricole et AXA (`.zip` ou `.xbri`, document en `.xhtml` ou `.html`) ;
  chaque rapport porte l'exercice et le précédent ; le premier exercice ESEF (2020) manque
  souvent (report d'un an autorisé), couvert par les comparatifs du rapport 2021.
- Pièges observés : attributs entre guillemets simples (Renault), espaces insécables
  `&#xa0;` dans les nombres (AXA), extensions de concepts nombreuses (26 % chez Renault),
  documents de 80 à 120 Mo, paquets de 6 à 47 Mo. filings.xbrl.org est incomplet (LVMH 2025,
  Kering 2024-2025, Société Générale 2024 absents) : il n'est pas utilisé.

## 2. Objectif

Obole collecte, extrait et conserve les **chiffres officiels** des rapports annuels ESEF des
valeurs suivies et de l'univers français ≥ 500 M€, se met à jour seul chaque semaine, et la
fiche s'en sert en priorité sur yfinance — historique de 2020 à aujourd'hui, qui s'allonge
chaque année.

## 3. Non-objectifs

- Pas de semestriel ni de trimestriel (non obligatoires en ESEF).
- Pas de conservation des paquets ni des documents : seuls les faits extraits sont gardés
  (les fichiers restent retéléchargeables depuis la source officielle).
- Pas de lecture des annexes en texte (balisage par blocs) : ce détail passe par l'IA à la
  demande (#46), hors de ce chantier.
- Pas de contournement d'aucune sorte d'une source qui refuse l'accès : la source est
  abandonnée et le refus déclaré.
- Pas de dépendance lourde (Arelle) : un analyseur iXBRL ciblé, sur la bibliothèque
  standard, testé sur les formats réels.

## 4. Exigences

- 4.1 Analyseur iXBRL (`data/ixbrl.py`) : faits numériques `ix:nonFraction` non
  dimensionnels, contextes (instant / durée), unités, `scale`, `sign`, `decimals`, formats
  `ixt:` usuels (point ou virgule décimale, zéro tiret, espaces et insécables), balises
  imbriquées, guillemets simples ou doubles, documents `.xhtml` et `.html`, lecture en flux
  (mémoire bornée sur 120 Mo).
- 4.2 Persistance : table des dépôts (identifiant de fichier DILA, ticker, ISIN, LEI, date,
  titre, exercice, statut, erreur, nombre de faits) et table des faits (dépôt, concept,
  début, fin, valeur, unité, décimales). Donnée **dérivée** : hors sauvegarde utilisateur.
  Migration de schéma v11.
- 4.3 Deux lectures des retraités : « dernière version » (fait du dépôt le plus récent pour
  un exercice) et « telle que publiée » (fait du dépôt dont c'est l'exercice courant).
- 4.4 Collecteur (`services/esef_sync.py` + `data/esef.py`) : recherche des dépôts par
  mnémonique, téléchargement en flux vers un fichier temporaire, extraction, suppression du
  fichier, idempotence (un dépôt traité ne l'est plus), reprise après interruption, échec
  d'un dépôt isolé (statut + erreur) sans arrêter le lot, débit poli (séquentiel, pause).
- 4.5 Commande `obole esef-sync` (options : ticker, univers, rattrapage) ; journal dans
  `logs/`.
- 4.6 Correspondance concepts → métriques dans `config.py` (source unique), pour les deux
  schémas (industriel, financier — noms de #49), avec alternatives ordonnées et sommes ou
  différences de concepts ; une métrique introuvable reste absente.
- 4.7 Fusion dans la fiche : priorité **manuel > ESEF > yfinance**, exercices ESEF ajoutés
  à l'historique ; la fiche signale les exercices issus des comptes officiels.
- 4.8 Univers : screener français ≥ 500 M€ ∪ watchlist ∪ portefeuille. Une valeur sans
  dépôt ESEF (Euronext Growth) garde yfinance.
- 4.9 Mise à jour hebdomadaire : script d'installation d'un agent `launchd` utilisateur
  (installation laissée à l'utilisateur), route de statut de la collecte, outil MCP de
  lecture des comptes officiels (version au choix).

## 5. Critères d'acceptation

- [ ] Analyseur : tests sur documents synthétiques couvrant 4.1 ; faits extraits de Renault,
      Crédit Agricole et AXA 2025 conformes aux valeurs relevées (CA Renault 57 922 M€, PNB
      ACA 28 079 M€, revenu d'assurance AXA 89 953 M€).
- [ ] `obole esef-sync --ticker RNO.PA` remplit les exercices 2020 → 2025 ; une seconde
      exécution ne télécharge rien.
- [ ] Taux de couverture mesuré sur l'univers et consigné dans la note de reprise.
- [ ] Fiche RNO.PA, ACA.PA, CS.PA : historique allongé, exercices officiels signalés,
      coût du risque et CSM présents pour ACA et CS (lien avec #49).
- [ ] Portes de `coding-assertions.md`, `npm test`, e2e, `pytest -m network` vertes.

## 6. Invariants préservés

- La calibration Pernod (`z = −3.81`) reste verte : la régression ne lit que les cours.
- `data/` est la seule couche qui touche le réseau et le disque ; `engine/` reste pur.
- Aucun appel de modèle côté serveur ; aucune donnée personnelle envoyée à la source.

## 7. Jalons

- **J1** — Analyseur, persistance, collecteur, commande ; preuve sur quelques valeurs.
- **J2** — Correspondance, fusion dans la fiche, univers, statut, MCP, agent `launchd`,
  rattrapage de l'univers et mesure de couverture.

## 8. Note de reprise

**J1 livré** : analyseur iXBRL (`data/ixbrl.py`), schéma v11 (`esef_filings`/`esef_facts`
dérivées), lectures `facts_latest`/`facts_as_reported`, collecteur `services/esef_sync.py`
et commande `obole esef-sync --ticker … | --all-known`.

- **Preuve réelle** (base jetable, `RNO.PA` + `ACA.PA` + `CS.PA`) : 17 dépôts trouvés
  (5/7/5), 17 traités, 0 en erreur, 5 563 faits écrits, 511 635 326 octets téléchargés
  en 55 s ; seconde exécution : 0 octet téléchargé, 17 ignorés en 0,7 s.
  Exercice 2025 : Renault `ifrs-full:Revenue` = 57 922 000 000 € ; Crédit Agricole
  `CASAP3_2025_FR:NetBankingIncome` = 28 079 000 000 € ; AXA
  `ifrs-full:InsuranceRevenue` = 89 953 000 000 €.
- **Couverture constatée** sur les trois valeurs : Renault exercices annuels IFRS
  2020-2025 (5 dépôts `ok`), Crédit Agricole 2019-2025 (7 dépôts `ok`, deux dépôts 2026
  quasi homonymes), AXA 2021-2025 (4 dépôts `ok` ; le dépôt 2020 est `not_esef`, son
  HTML n'étant pas sous `reports/`).
- **Pièges rencontrés** : (1) le dépôt ACA « 2025 » porte 69 faits annuels IFRS 2024
  contre 68 pour 2025 — la règle « fin la plus fréquente » lui attribue donc
  `period_end = 2024-12-31`, si bien que `facts_as_reported("ACA.PA")` n'expose pas
  2025 (sans effet sur `facts_latest`, ni sur la valeur 2025) ; à trancher en J2 si un
  critère plus robuste (dossier du paquet, dernière clôture) devient nécessaire.
  (2) Faits contradictoires ACA 2023 (même `decimals`) : avertissement journalisé,
  première valeur gardée. (3) Mnémonique `CS` → deux ISIN distincts : ISIN majoritaire
  AXA retenu avec avertissement. (4) Le dépôt AXA 2020, HTML hors `reports/`, reste
  `not_esef` conformément au ciblage `*/reports/*`.
- **Reste J2** : correspondance concepts → métriques (`config.py`), fusion dans la fiche,
  univers, statut/MCP/agent `launchd`, rattrapage de l'univers et mesure de couverture.
