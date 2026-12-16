# #46 — Résultats d'entreprise : analyse approfondie de chaque publication

> **Statut :** fait · **Priorité :** 🟡 Q2 · **Impact Pernod :** 🟢
> **Branche proposée :** `feat/resultats-entreprise` · **Taille :** ~1-2 sessions

> **Convention de traçabilité.** La branche est un **repère de travail**, pas une preuve : elle
> n'est annotée « Branche (historique) » qu'une fois le chantier **clos** (jamais tant qu'il reste
> des jalons). Ne jamais citer de SHA — cf. `CLAUDE.md` §Workflow git.

---

## 1. Contexte

- La section **Thèse & Société** (`src/obole/web/index.html`, `#these-section`) porte déjà la
  bande **Suivi** (`web/suivi.js`, #21) : date du prochain résultat (`profile.next_earnings`,
  drapeau `next_earnings_estimated`) et points de contrôle persistés par ticker.
- Rien ne garde la trace de **ce qu'a dit la société** à chaque publication : la thèse est un
  document unique (`save_thesis` remplace), les événements sont des annotations courtes.
- Règle du projet : **le serveur n'appelle aucun modèle** (`project-brief.md`). L'IA rédige
  et persiste via le MCP, l'app affiche — comme la thèse.
- Les transcriptions de conférences n'existent souvent pas pour les petites et moyennes
  valeurs françaises ; le consensus est lacunaire hors grandes capitalisations. La source
  de base est donc le **communiqué + la présentation**, la transcription quand elle existe.
  Le MCP Equibles branché côté client de l'IA (jamais appelé par Obole) couvre aussi
  Euronext Paris.

## 2. Objectif

Chaque publication de résultats d'une valeur devient une **fiche datée** qui analyse en
profondeur ce que dit la direction, produite par l'agent IA de l'utilisateur à partir des
**sources officielles** de la société, enregistrée via le MCP et consultable dans la fiche.

## 3. Non-objectifs

- Aucun appel de modèle côté serveur, aucune clé API dans l'app.
- Pas de récupération automatique de documents par Obole (liste déterministe des documents
  officiels : chantier ultérieur, après vérification de l'accès au dépôt réglementé).
- Pas d'écriture MCP du site IR ni des identifiants : jugement humain, saisi dans le front.
- Pas de rubrique « impact sur la thèse » : rôle de `review_thesis`.
- Pas d'intégration au calendrier (#47) : l'état « résumé fait / à faire » vient après.

## 4. Exigences

- 4.1 **Sources de la société**, une ligne par ticker : site relations investisseurs (URL
  http/https), ISIN (prérempli depuis `identity.isin` s'il est vide), LEI (20 caractères
  alphanumériques). Lecture/écriture REST, lecture MCP. Incluses dans la sauvegarde.
- 4.2 **Fiche de résultat** rattachée à `(ticker, période)` — période normalisée parmi
  `FY AAAA`, `H1 AAAA`, `H2 AAAA`, `Q1..Q4 AAAA` — avec la date de publication, le contenu
  markdown et une **liste de sources non vide** (`type` ∈ communiqué, présentation,
  transcription, rapport, autre ; `title` ; `url` ; `date`). Relancer sur la même période
  **remplace** la fiche (upsert) ; l'historique est l'ensemble des périodes.
- 4.3 Le contenu suit un **gabarit** : bandeau court (chiffres clés vs N-1, verdict de
  surprise contre guidance / consensus si disponible / N-1, une référence absente notée
  « non mesurable »), puis quatre rubriques : ce qui a changé vs la publication précédente,
  moteurs par segment, Q&A et non-dits (si transcription), risques et signaux faibles.
- 4.4 **Consigne** : une seule source de texte côté serveur, servie à la fois par une route
  REST (bouton « Copier la consigne ») et par un prompt MCP. Elle impose l'ordre des
  sources (dépôt réglementé info-financiere.fr, puis communiqué et présentation du site IR
  enregistré, puis Euronext ; transcription et consensus en dernier), l'obligation de
  citer chaque source avec sa date, le gabarit, et **n'enregistrer aucune fiche sans
  document fiable**. Elle inclut le site IR, l'ISIN, le LEI, la dernière fiche enregistrée
  (pour « ce qui a changé ») et la date du dernier/prochain résultat connu.
- 4.5 **Outils MCP** : `get_company_sources` (lecture), `list_earnings_reports` (lecture,
  sans contenu), `get_earnings_report` (lecture), `save_earnings_report` (écriture :
  snapshot, masqué en lecture seule), `delete_earnings_report` (écriture) ; prompt
  `resume_resultats(ticker)`.
- 4.6 **Front** : dans Thèse & Société, une partie **« Résultats »** qui contient la bande
  Suivi (déplacée dedans, comportement inchangé), le formulaire des sources de la société,
  le bouton « Copier la consigne », et l'historique des fiches (période, date, sources ;
  dépliage du markdown rendu par `markdown.js` ; suppression).

## 5. Critères d'acceptation

- [x] Migration de schéma v9 → v10 ; une base v9 s'ouvre et se met à niveau.
- [x] Sauvegarde/restauration incluent sources et fiches ; une archive ancienne reste restaurable.
- [x] `save_earnings_report` refuse période invalide, contenu vide, sources vides ou URL non http(s).
- [x] Ré-enregistrer la même période remplace la fiche ; deux périodes coexistent.
- [x] La route de consigne et le prompt MCP renvoient le même texte (test).
- [x] Les outils d'écriture sont absents en `--read-only`.
- [x] La partie Résultats s'affiche dans Thèse & Société avec Suivi dedans ; le bouton copie la consigne.
- [x] Portes : ruff, format, mypy, pytest hors réseau, Vitest, e2e verts.

## 6. Invariants préservés

- Couches à sens unique ; aucune logique dans `api/` ; `engine/` intact.
- Aucun appel de modèle ; la calibration Pernod n'est pas touchée (🟢).
- Couleurs : aucun vert/rouge de jugement hors polarité bleu/rouge.

## 7. Jalons

- **J1** — Persistance (schéma v10, `data/`, sauvegarde) + services + routes REST.
- **J2** — Surface MCP (outils, prompt, consigne partagée) + doc `api.md`.
- **J3** — Front : partie Résultats, Suivi déplacé, sources, consigne, historique.

## 8. Note de reprise

- Brainstorm approuvé le 2026-12-11. Exécution déléguée à OpenCode (orchestration).
- Jalons livrés : J1 persistance (schéma v10, `data/earnings.py`,
  `services/earnings.py`, routes REST, sauvegarde) ; J2 surface MCP (cinq outils,
  prompt `resume_resultats`, consigne partagée) ; J3 front (bloc « Résultats »
  dans Thèse & Société, Suivi déplacé, sources, consigne, historique).
- Preuve : serveur sur une base jetable, fiche semée par le service, `GET
  /api/earnings/RI.PA` et `/prompt` répondent ; e2e `resultats.spec.js` couvre
  Suivi inclus, sources, copie et historique. Le `.venv` de ce worktree
  (Python 3.14) plante en segmentation dans pandas `bdate_range` : les portes
  pytest/e2e ont tourné avec le
  Python 3.13 d'un worktree voisin, sans toucher aux dépendances de ce dossier.
- Retouche après livraison (2026-12-12) : « Résultats » devient un **onglet de
  section à part** (`#<ticker>/resultats`), sorti de Thèse & Société, avec trois
  cartes homogènes (Suivi, fiches, sources) et un état vide en étapes ; le
  calendrier ouvre désormais cet onglet pour un résultat.
- Consigne réécrite (2026-12-12) après un essai réel sur ACA.PA : la grille de
  conformité (bandeau, verdict triple, « non mesurable », quatre rubriques)
  produisait un audit. L'IA joue désormais un analyste du secteur, part de la
  transcription, et suit une structure adaptée au métier (blocs financier ou
  industriel). Les §4.3 et §4.4 ci-dessus décrivent la première version.
- #46.1 (2026-12-15) : la consigne s'appuie sur le MCP Equibles côté agent
  (symbole `MIC:TICKER` hors US ou ticker nu pour les États-Unis, déduit du
  suffixe Yahoo via `config.EQUIBLES_MIC_BY_SUFFIX`,
  procédure GetEarningsCallEvent → GetEarningsCallTranscript paginée →
  GetEarningsCallQuestions → GetGuidance, GetEarningsBrief en simple recoupement) ;
  repli sur la transcription collée ou la page equibles.com du titre. Le communiqué
  et la présentation restent la référence des chiffres ; une transcription Equibles
  est enregistrée de type `transcription` avec l'URL « Listen and read » de
  l'événement. Obole n'appelle toujours aucun service.
- Suite prévue : état « résumé fait / à faire » dans le calendrier (#47) ; liste
  déterministe des documents officiels par Obole.
