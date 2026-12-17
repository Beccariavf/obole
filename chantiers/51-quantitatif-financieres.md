# #51 — Quantitatif des financières (banque / assureur / autre) + ratio combiné + capitaux propres + CSM

> **Statut :** fait · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche (historique) :** `feat/quantitatif-financieres` · **Taille :** ~1 session

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

Le Quantitatif des financières affichait quatre cartes génériques figées en JS
(`src/obole/web/charts.js::financialGroups`) et aucune métrique métier de #49. Les
postes financiers existent pourtant dans `config.FINANCIAL_METRICS` et le profil
(`identity.financial_profile` : `bank` / `insurer` / `other`) est déjà sérialisé par
`services/serialize.py`.

Pour les assureurs, l'actif net comptable sous-estime l'entreprise : sous IFRS 17, la
CSM (profits futurs des contrats) est au passif. L'actif net tangible reste donc en
secondaire derrière « capitaux propres + CSM nette ». Le ratio combiné dommages est le
chiffre publié par la société, saisi ou proposé par l'IA via `propose_import` puis
validé par l'utilisateur, à la demande ; aucune estimation ESEF.

## 2. Objectif

Un Quantitatif propre au profil de la financière (banque, assureur, autre), piloté par
`config.py` et exposé par `/api/meta` sous `financial_quant_groups` ; un poste source
« Ratio combiné » ; deux dérivés assureur « Capitaux propres + CSM nette » (et par
action) ; une calculatrice qui propose le P/(CP+CSM) pour un assureur.

## 3. Non-objectifs

- Pas de nouvel outil MCP d'écriture : le ratio combiné passe par `propose_import`
  (brouillon validé par l'humain) et la saisie manuelle.
- Pas de collecte ESEF pour ces postes ; « Ratio combiné » n'est jamais mappé ni estimé.
- Pas de multiple historique « P/(CP+CSM) » dans `fundamentals.valuation` : la médiane
  reste vide, sans erreur.
- Pas de changement de la régression, du schéma SQLite (`SCHEMA_VERSION`) ni de la
  routine `resume_resultats`.

## 4. Exigences

- 4.1 Taxonomie `config.FINANCIAL_QUANT_GROUPS` par profil (`bank` / `insurer` /
  `other`), exposée par `/api/meta` (`financial_quant_groups`), choisie côté front selon
  `identity.financial_profile` (repli `other`) et filtrée sur les métriques présentes.
- 4.2 Profil banque : Rentabilité (ROTE · ROE · ROA, Bénéfice net, BNPA dilué),
  Exploitation & risque (coefficient d'exploitation, coût du risque en pb, encours de
  crédits clients), Bilan & solvabilité (CET1, actif net tangible par action, actif net,
  total de l'actif, actions).
- 4.3 Profil assureur : Rentabilité (ROE · ROA, Bénéfice net, BNPA dilué, ratio combiné
  dommages), Valeur & CSM (CSM, capitaux propres + CSM nette et par action, actif net
  tangible par action en secondaire), Solvabilité (Solvabilité II, actif net, actions).
- 4.4 Profil autre : Rentabilité puis Bilan.
- 4.5 Poste source « Ratio combiné » (unité `pct`, seuil `RATIO_THRESHOLDS` : bleu sous
  100 %, rouge au-dessus), accepté à l'import/export CSV, jamais déduit de yfinance ni de
  l'ESEF ; docstring de `propose_import` mise à jour (sans nouvel outil MCP).
- 4.6 Dérivés « Capitaux propres + CSM nette » = Actif net + CSM × (1 −
  `INSURER_CSM_TAX_RATE` / 100), `INSURER_CSM_TAX_RATE = 25`, et sa version par action ;
  `None` si Actif net ou CSM manque ; `MODEL_VERSION` v12.
- 4.7 Calculatrice assureur : `eps`, `csm_book` (« Capitaux propres + CSM nette/Action »,
  multiple « P/(CP+CSM) »), puis `tbv` ; banque et autre inchangés ; base par défaut
  d'un assureur `csm_book` si présente.
- 4.8 Aucune régression pour les industrielles.

## 5. Critères d'acceptation

- [ ] `/api/meta` expose `financial_quant_groups.bank/insurer/other`.
- [ ] Le front choisit le jeu selon `identity.financial_profile` et filtre les métriques
      absentes ; `charts.js::financialGroups` ne contient plus de titre ni de métrique
      littéral.
- [ ] « Ratio combiné » reconnu à l'import CSV et jamais mappé en ESEF.
- [ ] Dérivés capitaux propres + CSM nette (avec et sans CSM) testés.
- [ ] Payload de calculatrice assureur (`eps`, `csm_book`, `tbv`) vs banque (`eps`, `tbv`).
- [ ] Portes hors réseau, `npm test`, preuve serveur sur base jetable.

## 6. Invariants préservés

- La calibration Pernod (`z = −3.81`, ±0.15) n'est pas concernée : impact 🟢.
- Seuils, titres de cartes et unités dans `config.py` uniquement ; aucun littéral côté JS.
- Bleu = bien, rouge = mal ; jamais vert/rouge.
- `SCHEMA_VERSION` inchangé ; `MODEL_VERSION` 11 → 12.

## 7. Jalons

- **J1** — Configuration, dérivés, ratio combiné, API (`/api/meta`, calculatrice),
  front Quantitatif et Valorisation, tests.
- **J2** — Documentation (`api.md`, `data.md`, `design.md`, fiche + index) et preuve
  serveur.

## 8. Note de reprise

- **Plan** : plan validé par l'utilisateur (plan-51) exécuté en autonome jusqu'à la PR
  en brouillon.
- **Branche (historique)** : `feat/quantitatif-financieres`, fusionnée sur `main`.
- **État** : implémentation, documentation et preuve serveur livrées ; revue
  indépendante passée (filtrage des cartes sur les métriques réellement renseignées
  corrigé). Fusionné sur `main` (PR 25), aucun jalon restant.
- **Vérification sur données réelles** (copie de la base) : Crédit Agricole affiche les
  cartes bancaires ; AXA les groupes « Valeur & CSM » et « Solvabilité », avec la base
  `csm_book` par défaut dans la calculatrice.
- **Limites connues** : Coface et Scor n'ont pas de CSM dans les faits ESEF lus (Coface
  relève sans doute de la méthode simplifiée IFRS 17, sans CSM ; pour Scor, la CSM est
  probablement publiée en annexe dimensionnelle, écartée par le parseur) ; leurs cartes
  CSM restent vides et leur calculatrice retombe sur le PER. Ratio combiné et ratio de
  Solvabilité II restent vides tant qu'ils ne sont pas saisis ou proposés par l'IA.
