# Obole

**Analyse boursière long terme pilotée par une IA.** Obole régresse `ln(prix)` sur le temps
pour situer une action par rapport à sa propre tendance de fond — puis expose l'ensemble à un
assistant (Claude, etc.) via le protocole **MCP**, qui peut lire les analyses *et* alimenter
le portefeuille.

Local, mono-utilisateur, sans compte à créer : vos données restent chez vous, dans un SQLite.

> ⚠️ Obole n'est **pas un conseil en investissement**. Voir [DISCLAIMER.md](DISCLAIMER.md).

## La méthode : la droite d'Obole

On régresse le logarithme du cours sur le temps (moindres carrés ordinaires). La droite obtenue
représente la **tendance de fond** de la valeur ; l'écart vertical à cette droite, exprimé en
écarts-types (σ), mesure la **valorisation** : au-dessus, la valeur est chère par rapport à sa
propre trajectoire ; en dessous, décotée.

- **Distance σ** = valorisation (prix brut, historique complet).
- **Pente annualisée** = performance de fond.
- **Potentiels 5 / 10 ans** = retour annualisé nécessaire pour rejoindre la droite.
- **Performance passée** = lue sur les prix **dividendes réinvestis** (série ajustée).
- **Tendance** = moyennes mobiles (fenêtres réglables).

Deux séries, deux usages : `raw` pour la valorisation, `adjusted` pour la performance. Les
confondre fausse tout — c'est l'invariant central du projet.

## Installation

Python **3.11+** requis.

```bash
git clone git@github.com:Beccariavf/obole.git
cd obole
./start.sh          # crée le venv, installe, sert sur http://127.0.0.1:8000
```

Ou via [pipx](https://pipx.pypa.io/), sans cloner :

```bash
pipx install git+https://github.com/Beccariavf/obole.git
obole               # -> http://127.0.0.1:8000
```

Vos données (base, logs, images de thèses) vivent hors du paquet : dans la racine du dépôt en
développement, sinon dans `~/.local/share/obole` (surchargeable par `OBOLE_DATA_DIR`).

## Utilisation

Tapez un ticker (`RI.PA`, `AAPL`, `BNP.PA`) et cliquez **Analyser**.

La fiche se navigue par sections — `Résumé`, `Quantitatif`, `Dividende`, `Finance`,
`Thèse & Société`, `Résultats`, `Valorisation`, `Risque & dynamique` — et l'adresse reflète la section (`#RI.PA/quantitatif`),
donc un lien est partageable. Autres écrans : **screener** de l'univers français,
**indices** personnalisés (paniers equal-weight chaînés en total return), **portefeuille**
(comptes, transactions, dividendes, positions, performance TWR face à un benchmark, risque)
et **watchlist** (3 tiers de conviction, marges de sécurité contre le prix juste enregistré
ou la droite de référence, fenêtre de confiance par titre).

## Le MCP : l'IA comme cerveau, Obole comme mémoire

Obole embarque un serveur **MCP** (transport stdio). Une IA cliente peut alors lire les
analyses, chercher un ticker, lancer un screener, rédiger une thèse, lire et classer la
watchlist, y ajouter/déplacer une valeur — et **écrire** dans le portefeuille. Elle ne peut
pas définir la fenêtre de confiance ni le prix juste : ce sont des jugements humains.

```bash
obole --mcp                        # tous les outils : lecture + écriture
obole --mcp --read-only            # lecture seule : les outils d'écriture ne sont pas exposés
```

En mode nominal, chaque écriture pilotée par l'IA **copie la base** au préalable
(`cache.sqlite.bak`) : une hallucination ne détruit pas vos données sans filet.

Le serveur ne fait **aucun** appel de modèle : il expose des données et des opérations.
L'IA raisonne, rédige et propose ; Obole calcule et persiste.

Pour l'analyse des résultats d'entreprise, ajoutez aussi le connecteur **MCP Equibles**
à votre client : il fournit les conférences et leur transcription ; Obole ne l'appelle
jamais.

### Outils exposés, par famille

Une ligne par outil. Les outils d'**écriture** sont masqués par `--read-only` ; en mode
nominal, chacun copie la base avant de s'exécuter.

| Famille | Outil | Accès |
|---|---|---|
| Socle | `obole_status` | lecture |
| Analyse & ratio | `get_stock_analysis` | lecture |
| Analyse & ratio | `get_ratio_analysis` | lecture |
| Analyse & ratio | `get_index_analysis` | lecture |
| Recherche & screener | `search_tickers` | lecture |
| Recherche & screener | `screen_french_stocks` | lecture |
| Cours & régression | `get_price_chart` | lecture |
| Cours & régression | `get_regression_windows` | lecture |
| Cours & régression | `measure_between` | lecture |
| Méthode | `get_method_reference` | lecture |
| Comptes officiels | `get_official_accounts` | lecture |
| Journal & événements | `get_changes_since` | lecture |
| Journal & événements | `review_thesis` | lecture |
| Journal & événements | `list_events` | lecture |
| Journal & événements | `get_saved_valuation` | lecture |
| Journal & événements | `refresh_ticker` | lecture |
| Journal & événements | `add_event` | écriture |
| Journal & événements | `delete_event` | écriture |
| Thèse & points de contrôle | `write_thesis` | lecture |
| Thèse & points de contrôle | `get_thesis` | lecture |
| Thèse & points de contrôle | `list_theses` | lecture |
| Thèse & points de contrôle | `list_checkpoints` | lecture |
| Thèse & points de contrôle | `save_thesis` | écriture |
| Thèse & points de contrôle | `delete_thesis` | écriture |
| Thèse & points de contrôle | `add_checkpoint` | écriture |
| Thèse & points de contrôle | `update_checkpoint` | écriture |
| Thèse & points de contrôle | `delete_checkpoint` | écriture |
| Watchlist | `get_watchlist` | lecture |
| Watchlist | `rank_watchlist` | lecture |
| Watchlist | `add_to_watchlist` | écriture |
| Watchlist | `remove_from_watchlist` | écriture |
| Portefeuille | `get_portfolio_summary` | lecture |
| Portefeuille | `get_portfolio_performance` | lecture |
| Portefeuille | `get_portfolio_dividends` | lecture |
| Portefeuille | `get_portfolio_risk` | lecture |
| Portefeuille | `get_holding_performance` | lecture |
| Portefeuille | `test_portfolio_correlation` | lecture |
| Portefeuille | `list_accounts` | lecture |
| Portefeuille | `list_transactions` | lecture |
| Portefeuille | `list_dividends` | lecture |
| Portefeuille | `list_positions` | lecture |
| Portefeuille | `list_portfolio_tags` | lecture |
| Portefeuille | `create_account` | écriture |
| Portefeuille | `delete_account` | écriture |
| Portefeuille | `add_transaction` | écriture |
| Portefeuille | `update_transaction` | écriture |
| Portefeuille | `delete_transaction` | écriture |
| Portefeuille | `add_dividend` | écriture |
| Portefeuille | `update_dividend` | écriture |
| Portefeuille | `delete_dividend` | écriture |
| Indices | `list_indices` | lecture |
| Indices | `create_index` | écriture |
| Indices | `update_index` | écriture |
| Indices | `delete_index` | écriture |
| Indices | `create_index_category` | écriture |
| Indices | `delete_index_category` | écriture |
| Indices | `add_tickers_to_index` | écriture |
| Indices | `remove_tickers_from_index` | écriture |
| Import CSV | `propose_import` | écriture (brouillon) |

Trois **prompts** (du texte, aucun appel de modèle) orchestrent la méthode :
`revue_hebdo`, `nouveau_titre` et `arbitrage`. Ils invitent l'IA à appeler
`get_method_reference` pour expliquer un libellé, une couleur ou un seuil.

Exemple de configuration cliente (Claude Desktop) :

```json
{
  "mcpServers": {
    "obole": {
      "command": "obole",
      "args": ["--mcp"]
    }
  }
}
```

Sans installation du paquet dans le venv (pas de script `obole` sur le PATH), nommez le
module et le chemin des sources — cette forme marche dans tous les cas, installée ou non :

```bash
PYTHONPATH=src .venv/bin/python -m obole.mcp.server
OBOLE_MCP_READ_ONLY=1 PYTHONPATH=src .venv/bin/python -m obole.mcp.server
```

En configuration cliente, `command` et `env` sont **indissociables** : sans `PYTHONPATH`,
le serveur meurt à l'import avant de parler le protocole.

```json
{
  "mcpServers": {
    "obole": {
      "command": "/chemin/absolu/vers/le/depot/.venv/bin/python",
      "args": ["-m", "obole.mcp.server"],
      "env": { "PYTHONPATH": "/chemin/absolu/vers/le/depot/src" }
    }
  }
}
```

## Comptes officiels ESEF (mise à jour hebdomadaire)

Les comptes annuels officiels ESEF (rapports XHTML/iXBRL déposés auprès de l'AMF et
interrogeables via l'API info-financière DILA) alimentent la fiche en priorité sur yfinance
(ils priment aussi sur la saisie manuelle, qui comble ce que l'ESEF ne porte pas). Collecte ponctuelle ou complète :

```bash
obole esef-sync --ticker RNO.PA
obole esef-sync --universe      # screener FR ≥ 500 M€ ∪ watchlist ∪ portefeuille
obole esef-sync --all-known
```

Les dépôts se cherchent par mnémonique Euronext, puis par ISIN si la base de l'AMF porte
un code erroné (cas d'Amundi, Coface, Ayvens, Robertet) : saisir l'ISIN dans « Sources de
la société » (onglet Résultats) suffit pour qu'une valeur manquante soit trouvée à la
collecte suivante.

Pour une mise à jour hebdomadaire automatique (lundi 07:30, sans exécution au chargement),
installez l'agent launchd utilisateur — installation laissée à votre main :

```bash
scripts/esef-launchd.sh install
scripts/esef-launchd.sh status
scripts/esef-launchd.sh uninstall
```

Le plist `~/Library/LaunchAgents/fr.obole.esef-sync.plist` lance
`<racine>/.venv/bin/python -m obole esef-sync --universe` depuis la racine et écrit
`<racine>/logs/esef-sync.log`. `ESEF_LAUNCHD_DIR` permet de cibler un autre dossier pour
tester le script sans toucher au dossier réel. Le statut de collecte est exposé par
`GET /api/esef/status`, les comptes officiels par `GET /api/esef/<ticker>` et l'outil MCP
`get_official_accounts`.

## Sécurité

Obole est un outil **mono-poste, sans authentification**. Il refuse par défaut d'écouter sur une
adresse non locale : `obole --host 0.0.0.0` échoue, sauf `OBOLE_ALLOW_REMOTE=1` explicite.
L'exposer sur un réseau le rendrait accessible à quiconque.

Le MCP écrit dans vos données : donnez-lui un répertoire de travail dédié
(`OBOLE_DATA_DIR`) plutôt que votre fichier de comptes réel. Détails et procédure de
signalement dans [SECURITY.md](SECURITY.md).

## Architecture

Couches à sens unique — une dépendance ne remonte jamais :

```
web → api → services → engine → data
```

```
src/obole/
  data/      # yfinance + cache SQLite (seule couche réseau & disque)
  engine/    # cœur pur : régression log, distance σ, potentiels, labels, qualité
  services/  # cas d'usage : orchestration data+engine (analyse, screener, thèse, portfolio)
  api/       # FastAPI : exposition JSON + service du front
  mcp/       # surface de pilotage IA (outils verbe, aucun seuil dupliqué)
  web/       # front HTML + Alpine.js + Plotly (sans build, vendorisé)
  config.py  # constantes & seuils — source unique
  models.py  # contrats typés entre couches
```

La régression est calculée à **trois endroits qui doivent rester cohérents** : le serveur
Python (`engine/regression.py`), et deux fois côté client (`web/charts.js`) pour recalculer à
la volée sans aller-retour réseau. Un test de parité (`web-tests/regression-parity.test.js`)
verrouille l'alignement.

## Développement

```bash
pip install -e ".[dev]"

ruff check . && ruff format --check .
mypy src/obole/engine src/obole/services src/obole/mcp src/obole/models.py
pytest -m "not network"           # suite rapide, hors réseau
pytest -m network                 # garde-fou de calibration (appelle yfinance)
pip-audit                         # vulnérabilités des dépendances

cd web-tests && npm test          # tests du front (Vitest + jsdom)
cd web-tests && npm run test:e2e  # smoke Playwright
```

Les contributions sont bienvenues — voir [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

[AGPL-3.0-or-later](LICENSE). Les composants tiers vendorisés (Plotly, Alpine.js, marked,
DOMPurify, Inter) sont listés dans [THIRD-PARTY.md](THIRD-PARTY.md).

## Notes

- yfinance fournit ~20-30 ans de cours mais seulement ~4-5 ans de comptes, et plafonne la
  recherche à ~5 résultats : ces manques sont signalés par des avertissements, jamais par un crash.
- Cache agressif (prix 1 jour, comptes 7 jours) ; bouton ↻ pour rafraîchir.
- Schéma de comptes adapté aux financières (banques, assurances).
