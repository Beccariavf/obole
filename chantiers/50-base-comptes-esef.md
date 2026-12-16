# #50 — Base de comptes officiels (ESEF) des valeurs françaises

> **Statut :** fait · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟠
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
- 4.7 Fusion dans la fiche : priorité **ESEF > manuel > yfinance** (inversée après la première collecte, à la demande de l'utilisateur ; d'abord manuel > ESEF), exercices ESEF ajoutés
  à l'historique ; la fiche signale les exercices issus des comptes officiels.
- 4.8 Univers : screener français ≥ 500 M€ ∪ watchlist ∪ portefeuille. Une valeur sans
  dépôt ESEF (Euronext Growth) garde yfinance.
- 4.9 Mise à jour hebdomadaire : script d'installation d'un agent `launchd` utilisateur
  (installation laissée à l'utilisateur), route de statut de la collecte, outil MCP de
  lecture des comptes officiels (version au choix).

## 5. Critères d'acceptation

- [x] Analyseur : tests sur documents synthétiques couvrant 4.1 ; faits extraits de Renault,
      Crédit Agricole et AXA 2025 conformes aux valeurs relevées (CA Renault 57 922 M€, PNB
      ACA 28 079 M€, revenu d'assurance AXA 89 953 M€).
- [x] `obole esef-sync --ticker RNO.PA` remplit les exercices 2020 → 2025 ; une seconde
      exécution ne télécharge rien.
- [x] Taux de couverture mesuré sur l'univers et consigné dans la note de reprise.
- [x] Fiche RNO.PA, ACA.PA, CS.PA : historique allongé, exercices officiels signalés,
      coût du risque et CSM présents pour ACA et CS (lien avec #49).
- [x] Portes de `coding-assertions.md`, `npm test`, e2e, `pytest -m network` vertes.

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
  2020-2025, Crédit Agricole 2019-2025 (deux dépôts 2026 quasi homonymes, le plus récent
  fait foi), AXA 2019-2025.
- **Pièges rencontrés et traités** : (1) l'exercice d'un dépôt est la date de fin
  **la plus récente** des durées ~12 mois — la « plus fréquente » attribuait 2024 au dépôt
  ACA 2025 (69 faits comparatifs 2024 contre 68 faits 2025). (2) Faits contradictoires
  ACA 2023 (même `decimals`) : avertissement journalisé, première valeur gardée.
  (3) Mnémonique `CS` → deux ISIN distincts : ISIN majoritaire AXA retenu avec
  avertissement. (4) Dépôt AXA 2020 non normalisé : visionneuse HTML (JavaScript, non XML)
  + vrai paquet ESEF imbriqué ; l'analyseur cherche `reports/`, puis un paquet imbriqué
  (un niveau, `__MACOSX` exclu), puis tout `.xhtml`/`.html` hors `META-INF/`. (5) Entités
  HTML nommées (`&nbsp;`…) traduites en références numériques à la lecture.
**J2 livré** : correspondance source unique `config.ESEF_METRIC_MAP` + fonction pure
`data/esef_mapping.py::map_facts` (expressions signées ordonnées, préfixe d'extension
variable, schéma/profil, exercice décalé, unités et refus journalisé sur devise
différente) ; fusion commune `data/fundamentals.py::merge_sources` appliquée par
`data/yahoo.py::fetch_fundamentals` en priorité **yfinance → ESEF → manuel** — ordre d'origine, inversé depuis en ESEF > manuel, voir plus bas — (le manuel
gagne, l'ESEF complète les exercices antérieurs, `Fundamentals.esef_years`,
`MODEL_VERSION` v10, recalcul unique des dérivés) et purge du cache `fundamentals` du
ticker dès qu'une synchronisation écrit de nouveaux faits ; univers
`obole esef-sync --universe` (screener FR ≥ `ESEF_UNIVERSE_MIN_CAP` ∪ watchlist ∪
positions détenues, dédoublonné, ordre stable, repli journalisé sur watchlist ∪
portefeuille ∪ `UNIVERSE_FR` si Yahoo manque) ; routes `GET /api/esef/status` et
`GET /api/esef/<ticker>?version=latest|reported` (logique dans `services/esef.py`) ;
outil MCP lecture seule `get_official_accounts` ; badge sobre « ESEF » sur les exercices
dans la fiche (libellé accessible « Comptes officiels ESEF ») ; agent
`scripts/esef-launchd.sh install|uninstall|status` (plist
`~/Library/LaunchAgents/fr.obole.esef-sync.plist`, lundi 07:30, `RunAtLoad` faux,
commande absolue `<racine>/.venv/bin/python -m obole esef-sync --universe`, sortie
`<racine>/logs/esef-sync.log`, dossier cible surchargeable par `ESEF_LAUNCHD_DIR`).

- **Preuve réelle** (base jetable `c50j2.sqlite`, jamais la base utilisateur) :
  `obole esef-sync --ticker RNO.PA --ticker RI.PA --ticker ACA.PA --ticker CS.PA
  --ticker BNP.PA --ticker SU.PA --ticker MC.PA --ticker TTE.PA --ticker ALNTG.PA` →
  48 dépôts trouvés, 48 traités, 0 ignoré, 0 en erreur, 14 418 faits écrits,
  1 185 630 973 octets téléchargés. Exercices ESEF et nombre d'exercices de la fiche
  yfinance → après fusion : Renault 2020-2025 (5 → 6) ; Pernod 2020-2026 (5 → 7) ;
  Crédit Agricole 2019-2025 (5 → 7) ; AXA 2019-2025 (5 → 7) ; BNP 2020-2025 (5 → 6) ;
  Schneider 2019-2025 (5 → 7) ; LVMH 2019-2025 (5 → 7) ; TotalEnergies 2020-2025
  (5 → 6) ; ALNTG.PA : 1 dépôt `not_esef`, 0 fait, fiche inchangée (5 → 5, aucun exercice
  ESEF). Vérifié via le serveur de la branche sur le port 8050 avec cette base (arrêté
  ensuite).
- **Valeurs contrôlées** contre les rapports : Renault CA 2025 57 922 M€ ; Crédit
  Agricole PNB 2025 28 079 M€ ; coût du risque ACA 2025 1 973 M€ → 35,28 pb (encours de
  crédits 559 235 M€) ; CSM AXA 2025 36 086 M€ (34 669 + 1 417) ; résultat net part du
  groupe AXA 2020 3 164 M€ ; exercice Pernod Ricard 2025 clos le 30/06/2025 (CA
  10 959 M€, résultat net part du groupe 1 626 M€) ; TotalEnergies, comptes en USD
  malgré une cotation en EUR, correctement mappés avec `financial_currency`.
- **Couverture des métriques par valeur** (métriques canoniques non trouvées dans l'ESEF ;
  yfinance ou le manuel conserve alors sa valeur) — mesure de qualité de la correspondance
  sur les valeurs de la preuve :

  | Valeur | Métriques ESEF manquantes |
  | --- | --- |
  | RNO.PA | 2020-2021 : Actions en circulation ; 2022 : Actions, Cash-flow d'exploitation, Free Cash Flow ; 2023 : Cash-flow d'exploitation, Free Cash Flow ; 2024-2025 : aucune |
  | RI.PA | Actions en circulation sur 2020-2026 ; aucune autre |
  | ACA.PA | Actions en circulation sur 2019-2025 ; Encours de crédits clients 2019-2023 |
  | CS.PA | Charges d'exploitation 2019-2025 ; CSM 2019-2020 (présente 2021-2025) |
  | BNP.PA | Actions en circulation 2020-2025 ; aucune autre |
  | SU.PA | Dette brute et Dette nette 2019-2025 (emprunt non courant seul publié) |
  | MC.PA | Résultat opérationnel 2023-2025 ; 2019 : toutes sauf Actions en circulation ; 2020-2022 : aucune |
  | TTE.PA | Résultat opérationnel et Actions en circulation 2020-2025 |
  | ALNTG.PA | Aucun dépôt exploitable (`not_esef`), aucune métrique |

**Contrôle de l'orchestrateur (J2).** (1) Sens des couches : la correspondance
(`data/esef_mapping.py`) et `models.financial_profile` sortent d'`engine/`, que
`data/yahoo.py` aurait importé à contre-sens. (2) BPA Crédit Agricole 2019-2020 balisé
par le déposant avec l'échelle des millions (804 000 € au lieu de 0,804 €) : tout montant
par action au-delà de `config.ESEF_MAX_PER_SHARE` est écarté (journalisé), jamais
rééchelonné — le CAGR du BPA 5A d'ACA passe de −92 % (faux) à « -- ». (3) Limite de
lecture : AXA bascule d'IFRS 4 à IFRS 17 en 2023 ; ses Revenus 2020 (96,7 Md€) et 2025
(91,1 Md€) ne mesurent pas la même chose, la croissance 5A (−1,2 %) se lit avec cette
rupture comptable.

**Première collecte de l'univers (après fusion).** 187 valeurs, 851 dépôts `ok`,
26 `not_esef`, 8 `error` (paquets défectueux à la source : ZIP invalides, XHTML vide ou
mal formé — retentés à chaque exécution). 20 valeurs sans dépôt : émetteurs étrangers
(déposent hors AMF), Euronext Access/Growth, lignes non-actions, et quatre émetteurs
français dont le mnémonique DILA est faux (Amundi, Coface, Ayvens, Robertet) — d'où le
repli de recherche par ISIN (`config.ESEF_ISIN_OVERRIDES`, ISIN de « Sources de la
société » prioritaire).

**Priorité inversée (décision utilisateur).** La fusion devient **ESEF > manuel >
yfinance** (`MODEL_VERSION` v11) : le chiffre officiel fait foi même face à une saisie ;
la saisie reste utile pour ce que l'ESEF ne porte pas (CET1, Solvabilité II, exercices
plus anciens). La carte « Données complémentaires » le dit.
