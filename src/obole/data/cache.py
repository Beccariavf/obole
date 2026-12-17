"""Cache disque SQLite. Seul ce module + yahoo.py touchent le disque/réseau.

Stocke des blobs picklés par (ticker, kind) avec un timestamp pour le TTL.
Un seul fichier SQLite, pas d'ORM (YAGNI). Sobriété : on évite les re-fetch.
"""

from __future__ import annotations

import json
import pickle
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from obole import config
from obole.observability import get_logger, safe_label

logger = get_logger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (
    ticker TEXT NOT NULL,
    kind   TEXT NOT NULL,
    payload BLOB NOT NULL,
    fetched_at REAL NOT NULL,
    PRIMARY KEY (ticker, kind)
)
"""
_MANUAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS manual_fundamentals (
    ticker TEXT NOT NULL,
    year   INTEGER NOT NULL,
    metric TEXT NOT NULL,
    value  REAL NOT NULL,
    added_at REAL NOT NULL,
    PRIMARY KEY (ticker, year, metric)
)
"""
_CATEGORIES_SCHEMA = """
CREATE TABLE IF NOT EXISTS custom_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL
)
"""
_INDICES_SCHEMA = """
CREATE TABLE IF NOT EXISTS custom_indices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES custom_categories(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    tickers TEXT NOT NULL,
    created_at REAL NOT NULL
)
"""
_SETTINGS_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL
)
"""
_EVENTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ref TEXT NOT NULL,
    event_date TEXT NOT NULL,
    label TEXT NOT NULL,
    description TEXT,
    created_at REAL NOT NULL
)
"""
_CREATE_EVENTS_INDEX = "CREATE INDEX IF NOT EXISTS idx_events_ref ON events (ref, event_date)"

# --- Portefeuille (#17) ------------------------------------------------------
# Transactions = source de vérité ; les positions sont recalculées, jamais
# saisies. Mono-devise EUR assumée (`currency` conservée pour un jalon futur).
_PORTFOLIO_ACCOUNTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS portfolio_accounts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    currency   TEXT NOT NULL DEFAULT 'EUR',
    created_at REAL NOT NULL
)
"""
_PORTFOLIO_TRANSACTIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS portfolio_transactions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES portfolio_accounts(id) ON DELETE CASCADE,
    ticker     TEXT NOT NULL,
    side       TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    quantity   REAL NOT NULL,
    price      REAL NOT NULL,
    fees       REAL NOT NULL DEFAULT 0,
    currency   TEXT NOT NULL DEFAULT 'EUR',
    note       TEXT,
    created_at REAL NOT NULL
)
"""
_PORTFOLIO_DIVIDENDS_SCHEMA = """
CREATE TABLE IF NOT EXISTS portfolio_dividends (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES portfolio_accounts(id) ON DELETE CASCADE,
    ticker     TEXT NOT NULL,
    pay_date   TEXT NOT NULL,
    amount     REAL NOT NULL,
    status     TEXT NOT NULL DEFAULT 'confirmed',
    source     TEXT NOT NULL DEFAULT 'manual',
    created_at REAL NOT NULL
)
"""
_CREATE_PORTFOLIO_TX_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_portfolio_tx_account ON portfolio_transactions (account_id)"
)
_CREATE_PORTFOLIO_TX_TICKER_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_portfolio_tx_ticker "
    "ON portfolio_transactions (account_id, ticker)"
)
_CREATE_PORTFOLIO_DIV_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_portfolio_div_account ON portfolio_dividends (account_id)"
)
_CREATE_PORTFOLIO_DIV_TICKER_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_portfolio_div_ticker "
    "ON portfolio_dividends (account_id, ticker)"
)

# --- Étiquettes / portefeuilles virtuels (#17.6) -----------------------------
# Une transaction porte AU PLUS une étiquette (`tag`, nullable) : un portefeuille
# virtuel = l'ensemble des transactions étiquetées. Aucune table de référence :
# la liste des étiquettes est le DISTINCT des `tag` non nuls. Colonne ajoutée par
# `ALTER TABLE` (migration 6 -> 7) : nullable, donc sans effet sur les lignes
# existantes. Index partiel (WHERE tag IS NOT NULL) : n'indexe que ce qui compte.
_PORTFOLIO_TX_TAG_COLUMN = "ALTER TABLE portfolio_transactions ADD COLUMN tag TEXT"
_CREATE_PORTFOLIO_TX_TAG_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_portfolio_tx_tag "
    "ON portfolio_transactions (tag) WHERE tag IS NOT NULL"
)

# --- Paramètres de valorisation par titre (#20) ------------------------------
# La calculatrice de prix juste persiste ses paramètres (et le prix juste
# enregistré) PAR TICKER : « Enregistrer » fixe le prix juste de la fiche,
# « Réinitialiser » l'efface. Un seul enregistrement par titre (PK), payload
# JSON opaque (les clés sont validées côté service, pas ici).
_VALUATION_SETTINGS_SCHEMA = """
CREATE TABLE IF NOT EXISTS valuation_settings (
    ticker     TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    updated_at REAL NOT NULL
)
"""


# --- Thèses d'entreprise (#09.3) --------------------------------------------
# Une thèse par ticker (contrainte UNIQUE) : `content` est un JSON opaque
# (structure validée côté service, pas ici), édité par `save` (upsert).
_THESES_SCHEMA = """
CREATE TABLE IF NOT EXISTS theses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker     TEXT NOT NULL UNIQUE,
    content    TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
)
"""

# --- Points de contrôle suivis (#21, bande « Suivi ») -----------------------
# Liste POSSÉDÉE par l'utilisateur, rattachée à un ticker et INDÉPENDANTE du
# document markdown de la thèse (les deux ne portent pas forcément les mêmes
# éléments). Pattern des `events` : lignes simples, une par point, `done` en
# entier 0/1 (SQLite n'a pas de booléen natif).
_CHECKPOINTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS checkpoints (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ref        TEXT NOT NULL,
    label      TEXT NOT NULL,
    done       INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
)
"""
_CREATE_CHECKPOINTS_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_checkpoints_ref ON checkpoints (ref, created_at)"
)

# --- Brouillons d'import (#23) ----------------------------------------------
# Un import (venu d'une IA via le MCP, ou d'un collage dans l'UI) est d'abord
# **staged** : proposé, jamais appliqué — l'application est un acte humain
# (routes REST, jamais un outil MCP). `payload` est un JSON opaque (structure
# validée côté service). `status` : pending | applied | rejected.
_IMPORT_DRAFTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS import_drafts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    target     TEXT NOT NULL,
    ref        TEXT NOT NULL,
    payload    TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending',
    created_at REAL NOT NULL,
    applied_at REAL
)
"""
_CREATE_IMPORT_DRAFTS_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_import_drafts_status " "ON import_drafts (status, created_at)"
)

# --- Watchlist (#25) ---------------------------------------------------------
# Trois rangs FIXES (`config.WATCH_TIERS`), une seule appartenance par ticker :
# `ticker` est donc la clé primaire (pas de table de listes). `tier` est borné
# en base par un CHECK — la validation métier vit dans `services/watchlist.py`,
# mais le schéma refuse une valeur hors 1..3 même en écriture directe.
_WATCHLIST_ITEMS_SCHEMA = """
CREATE TABLE IF NOT EXISTS watchlist_items (
    ticker   TEXT PRIMARY KEY,
    tier     INTEGER NOT NULL CHECK (tier BETWEEN 1 AND 3),
    added_at REAL NOT NULL
)
"""
_CREATE_WATCHLIST_ITEMS_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_watch_items_tier ON watchlist_items (tier, ticker)"
)

# Fenêtre de confiance PAR TITRE, indépendante de l'appartenance : retirer une
# valeur de la watchlist ne détruit pas sa référence, et la fiche (comme le
# Résumé) peut en lire une sans que le titre soit suivi. `ref_start` est une
# date ISO (AAAA-MM-JJ), validée côté service.
_TICKER_REFS_SCHEMA = """
CREATE TABLE IF NOT EXISTS ticker_refs (
    ticker     TEXT PRIMARY KEY,
    ref_start  TEXT NOT NULL,
    updated_at REAL NOT NULL
)
"""

# --- Journal des changements (#36) ------------------------------------------
# Une photo par titre et par jour (ISO), écrite en fin de classement de la
# watchlist. La clé primaire rend l'écriture idempotente : la dernière
# exécution du jour remplace la précédente. Donnée **dérivée** (comme le cache),
# hors sauvegarde utilisateur. `trend_bullish` est un entier 0/1/NULL : SQLite
# n'a pas de booléen natif.
_INDICATOR_SNAPSHOTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS indicator_snapshots (
    ticker             TEXT NOT NULL,
    day                TEXT NOT NULL,
    tier               INTEGER,
    price              REAL,
    z                  REAL,
    safety_margin_pct  REAL,
    pot_5y_pct         REAL,
    trend_gap_pct      REAL,
    trend_bullish      INTEGER,
    recorded_at        REAL NOT NULL,
    PRIMARY KEY (ticker, day)
)
"""

# --- Résultats d'entreprise (#46) -------------------------------------------
# Sources de la société, une ligne par ticker : site relations investisseurs,
# ISIN et LEI. `updated_at` est un horodatage ISO (TEXT) — la table est révisée
# rarement et l'ISO se lit tel quel. Les identifiants sont nullable : l'ISIN
# peut venir de `identity.isin`, le LEI n'est pas toujours connu.
_COMPANY_SOURCES_SCHEMA = """
CREATE TABLE IF NOT EXISTS company_sources (
    ticker     TEXT PRIMARY KEY,
    ir_url     TEXT,
    isin       TEXT,
    lei        TEXT,
    updated_at TEXT
)
"""

# Une fiche par `(ticker, période)` : la contrainte UNIQUE rend le réenregistrement
# idempotent (upsert). `content` est du markdown, `sources` un JSON opaque (liste
# validée côté service). `created_at` est préservé lors d'un remplacement.
_EARNINGS_REPORTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS earnings_reports (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker       TEXT NOT NULL,
    period       TEXT NOT NULL,
    published_on TEXT NOT NULL,
    content      TEXT NOT NULL,
    sources      TEXT NOT NULL,
    created_at   REAL NOT NULL,
    updated_at   REAL NOT NULL,
    UNIQUE (ticker, period)
)
"""
_CREATE_EARNINGS_REPORTS_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_earnings_reports_ticker "
    "ON earnings_reports (ticker, published_on)"
)

# --- Marques de versement (#52) ---------------------------------------------
# Donnée utilisateur : un versement précis (ticker + date de détachement) peut
# être marqué « acompte » ou « exceptionnel ». `kind` est contraint en base sur
# la source unique `config.DIVIDEND_MARK_KINDS` (validation métier côté service).
_MARK_KINDS_SQL = ", ".join(f"'{kind}'" for kind in config.DIVIDEND_MARK_KINDS)
_DIVIDEND_MARKS_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS dividend_marks (
    ticker     TEXT NOT NULL,
    pay_date   TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ({_MARK_KINDS_SQL})),
    created_at TEXT NOT NULL,
    PRIMARY KEY (ticker, pay_date)
)
"""

# --- Comptes officiels ESEF (#50) -------------------------------------------
# Tables **dérivées** (retéléchargeables depuis la source officielle) : exclues
# de la sauvegarde/restauration utilisateur et des copies de sécurité.
# `esef_filings` : un dépôt DILA par nom de fichier (`file_id` PK), son statut
# d'analyse et l'exercice détecté. `esef_facts` : un fait numérique non
# dimensionnel par `(file_id, concept, période, unité)`. `period_start` est NULL
# pour un fait instantané (bilan).
_ESEF_FILINGS_SCHEMA = """
CREATE TABLE IF NOT EXISTS esef_filings (
    file_id      TEXT PRIMARY KEY,
    ticker       TEXT NOT NULL,
    isin         TEXT,
    lei          TEXT,
    company      TEXT,
    published_at TEXT,
    title        TEXT,
    url          TEXT,
    period_end   TEXT,
    status       TEXT NOT NULL CHECK (status IN ('ok','not_esef','not_annual','error')),
    error        TEXT,
    fact_count   INTEGER NOT NULL DEFAULT 0,
    processed_at TEXT NOT NULL
)
"""
_CREATE_ESEF_FILINGS_TICKER_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_esef_filings_ticker ON esef_filings (ticker)"
)
_ESEF_FACTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS esef_facts (
    file_id      TEXT NOT NULL REFERENCES esef_filings(file_id) ON DELETE CASCADE,
    concept      TEXT NOT NULL,
    period_start TEXT,
    period_end   TEXT NOT NULL,
    value        REAL NOT NULL,
    unit         TEXT NOT NULL,
    decimals     INTEGER,
    PRIMARY KEY (file_id, concept, period_start, period_end, unit)
)
"""
# SQLite n'applique pas l'unicité d'une PK contenant NULL : un index d'expression
# garantit aussi l'unicité des faits instantanés (`period_start` NULL).
_CREATE_ESEF_FACTS_UNIQUE_INDEX = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_esef_facts_unique "
    "ON esef_facts (file_id, concept, IFNULL(period_start, ''), period_end, unit)"
)


# --- Versioning du schéma (#02) ---------------------------------------------
# `PRAGMA user_version` porte le numéro de version réellement appliqué à la base.
# Une base neuve est à 0 et reçoit la migration 0 -> 1 (le schéma ci-dessus) ;
# une base existante non versionnée (créée avant #02) est elle aussi à 0 et
# converge vers la même version sans perdre ses données, car les
# `CREATE TABLE IF NOT EXISTS` sont sans effet là où les tables existent.


def _read_user_version(conn: sqlite3.Connection) -> int:
    """Version de schéma courante de la base (0 si jamais versionnée)."""
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _write_user_version(conn: sqlite3.Connection, version: int) -> None:
    """Écrit `PRAGMA user_version` (pas de paramètre lié possible : int validé)."""
    conn.execute(f"PRAGMA user_version={int(version)}")


def _migrate_0_to_1(conn: sqlite3.Connection) -> None:
    """Baseline : crée le schéma initial (toutes les tables + index).

    Idempotent par construction (`IF NOT EXISTS`) : sert aussi bien une base
    neuve qu'une base existante non versionnée, sans toucher aux données.
    """
    conn.execute(_SCHEMA)
    conn.execute(_MANUAL_SCHEMA)
    conn.execute(_CATEGORIES_SCHEMA)
    conn.execute(_INDICES_SCHEMA)
    conn.execute(_SETTINGS_SCHEMA)
    conn.execute(_EVENTS_SCHEMA)
    conn.execute(_CREATE_EVENTS_INDEX)


def _migrate_1_to_2(conn: sqlite3.Connection) -> None:
    """#17 : ajoute les tables du portefeuille (comptes, transactions, dividendes).

    Idempotent (`CREATE TABLE/INDEX IF NOT EXISTS`) : une base neuve passe par la
    baseline 0 -> 1 puis cette migration, une base v1 existante ne reçoit que les
    nouvelles tables — ses données sont préservées. Aucune modification des tables
    existantes.
    """
    conn.execute(_PORTFOLIO_ACCOUNTS_SCHEMA)
    conn.execute(_PORTFOLIO_TRANSACTIONS_SCHEMA)
    conn.execute(_PORTFOLIO_DIVIDENDS_SCHEMA)
    conn.execute(_CREATE_PORTFOLIO_TX_INDEX)
    conn.execute(_CREATE_PORTFOLIO_TX_TICKER_INDEX)
    conn.execute(_CREATE_PORTFOLIO_DIV_INDEX)
    conn.execute(_CREATE_PORTFOLIO_DIV_TICKER_INDEX)


def _migrate_2_to_3(conn: sqlite3.Connection) -> None:
    """#20 : ajoute la table des paramètres de valorisation par titre.

    Idempotent (`CREATE TABLE IF NOT EXISTS`) : une base neuve passe par les
    migrations successives, une base v2 existante ne reçoit que la nouvelle
    table — ses données sont préservées.
    """
    conn.execute(_VALUATION_SETTINGS_SCHEMA)


def _migrate_3_to_4(conn: sqlite3.Connection) -> None:
    """#09.3 : ajoute la table des thèses d'entreprise (MCP).

    Idempotent (`CREATE TABLE IF NOT EXISTS`) : une base neuve passe par les
    migrations successives, une base v3 existante ne reçoit que la nouvelle
    table — ses données sont préservées.
    """
    conn.execute(_THESES_SCHEMA)


def _migrate_4_to_5(conn: sqlite3.Connection) -> None:
    """#21 : ajoute la table des points de contrôle suivis (bande « Suivi »).

    Idempotent (`CREATE TABLE/INDEX IF NOT EXISTS`) : une base neuve passe par les
    migrations successives, une base v4 existante ne reçoit que la nouvelle
    table — ses données sont préservées.
    """
    conn.execute(_CHECKPOINTS_SCHEMA)
    conn.execute(_CREATE_CHECKPOINTS_INDEX)


def _migrate_5_to_6(conn: sqlite3.Connection) -> None:
    """#23 : ajoute la table des brouillons d'import (staging IA/humain).

    Idempotent (`CREATE TABLE/INDEX IF NOT EXISTS`) : une base neuve passe par les
    migrations successives, une base v5 existante ne reçoit que la nouvelle
    table — ses données sont préservées. Aucune écriture métier : un brouillon
    n'est appliqué que par un acte explicite de l'utilisateur (route REST).
    """
    conn.execute(_IMPORT_DRAFTS_SCHEMA)
    conn.execute(_CREATE_IMPORT_DRAFTS_INDEX)


def _migrate_6_to_7(conn: sqlite3.Connection) -> None:
    """#17.6 : ajoute l'étiquette (`tag`) aux transactions du portefeuille.

    `ALTER TABLE ... ADD COLUMN tag TEXT` (nullable) : les lignes existantes
    restent valides (tag NULL = « sans étiquette »). Index partiel sur les `tag`
    non nuls.

    **Idempotente et sûre en concurrence.** `ALTER TABLE` n'accepte pas
    `IF NOT EXISTS` : deux connexions peuvent lire la même version de schéma et
    tenter l'ajout en parallèle (la première migration n'étant pas encore
    commitée) — la seconde échouerait sur « duplicate column name ». On vérifie
    donc la présence de la colonne (PRAGMA) ET on tolère l'erreur de doublon
    (fenêtre entre la lecture et l'écriture), comme le font les autres migrations
    via `IF NOT EXISTS`. L'index est, lui, créé en `IF NOT EXISTS`.
    """
    columns = {row[1] for row in conn.execute("PRAGMA table_info(portfolio_transactions)")}
    if "tag" not in columns:
        try:
            conn.execute(_PORTFOLIO_TX_TAG_COLUMN)
        except sqlite3.OperationalError as exc:  # course : un autre thread l'a ajoutée
            if "duplicate column" not in str(exc).lower():
                raise
    conn.execute(_CREATE_PORTFOLIO_TX_TAG_INDEX)


def _migrate_7_to_8(conn: sqlite3.Connection) -> None:
    """#25 : ajoute la watchlist (`watchlist_items`) et les références par titre.

    Idempotent (`CREATE TABLE/INDEX IF NOT EXISTS`) : une base neuve passe par les
    migrations successives, une base v7 existante ne reçoit que les deux nouvelles
    tables — ses données sont préservées. Aucune écriture métier : la watchlist
    démarre vide, et une valeur n'y entre que par un geste explicite (UI ou MCP).
    """
    conn.execute(_WATCHLIST_ITEMS_SCHEMA)
    conn.execute(_CREATE_WATCHLIST_ITEMS_INDEX)
    conn.execute(_TICKER_REFS_SCHEMA)


def _migrate_8_to_9(conn: sqlite3.Connection) -> None:
    """#36 : ajoute le journal des changements (`indicator_snapshots`).

    Idempotent (`CREATE TABLE IF NOT EXISTS`) : une base v8 existante reçoit la
    nouvelle table sans perdre ses données. Le journal démarre vide ; il est
    alimenté par chaque classement de watchlist, jamais saisi à la main.
    """
    conn.execute(_INDICATOR_SNAPSHOTS_SCHEMA)


def _migrate_9_to_10(conn: sqlite3.Connection) -> None:
    """#46 : ajoute les sources de société et les fiches de résultats.

    Idempotent (`CREATE TABLE/INDEX IF NOT EXISTS`) : une base v9 existante reçoit
    les deux nouvelles tables sans perdre ses données. Les deux démarrent vides ;
    une fiche n'entre en base que par le MCP ou la route de semis, jamais par une
    migration.
    """
    conn.execute(_COMPANY_SOURCES_SCHEMA)
    conn.execute(_EARNINGS_REPORTS_SCHEMA)
    conn.execute(_CREATE_EARNINGS_REPORTS_INDEX)


def _migrate_10_to_11(conn: sqlite3.Connection) -> None:
    """#50 : ajoute les dépôts ESEF et leurs faits numériques.

    Idempotent (`CREATE TABLE/INDEX IF NOT EXISTS`) : une base v10 existante
    reçoit les deux tables dérivées sans perdre ses données. Elles démarrent
    vides ; le collecteur `esef-sync` les alimente depuis la source DILA.
    """
    conn.execute(_ESEF_FILINGS_SCHEMA)
    conn.execute(_CREATE_ESEF_FILINGS_TICKER_INDEX)
    conn.execute(_ESEF_FACTS_SCHEMA)
    conn.execute(_CREATE_ESEF_FACTS_UNIQUE_INDEX)


def _migrate_11_to_12(conn: sqlite3.Connection) -> None:
    """#52 : ajoute les marques utilisateur sur les versements de dividendes.

    Idempotent (`CREATE TABLE IF NOT EXISTS`) : une base v11 existante reçoit la
    nouvelle table sans perdre ses données. Elle démarre vide ; une marque n'y
    entre que par un geste explicite dans le front (jamais par le MCP).
    """
    conn.execute(_DIVIDEND_MARKS_SCHEMA)


# Migrations ordonnées : clé = version source, valeur = passage n -> n+1.
# Ajouter une évolution de schéma = une entrée ici + incrémenter
# `config.SCHEMA_VERSION`. Aucune rétro-compatibilité descendante (YAGNI).
MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {
    0: _migrate_0_to_1,
    1: _migrate_1_to_2,
    2: _migrate_2_to_3,
    3: _migrate_3_to_4,
    4: _migrate_4_to_5,
    5: _migrate_5_to_6,
    6: _migrate_6_to_7,
    7: _migrate_7_to_8,
    8: _migrate_8_to_9,
    9: _migrate_9_to_10,
    10: _migrate_10_to_11,
    11: _migrate_11_to_12,
}


def _migrate(conn: sqlite3.Connection) -> None:
    """Amène le schéma à `config.SCHEMA_VERSION`, de façon atomique et idempotente.

    Une base déjà à jour ne déclenche rien. Les migrations sont appliquées
    séquentiellement. Le DDL de SQLite étant transactionnel, on ouvre une
    transaction explicite — le module sqlite3 n'en ouvre pas implicitement autour
    du DDL — afin qu'un échec en cours de route laisse la base strictement dans
    son état d'origine (aucune migration à moitié faite).

    La transaction est **`BEGIN IMMEDIATE`** (verrou d'écriture pris d'emblée) :
    deux connexions qui ouvrent une base en retard de version sont ainsi
    **sérialisées** (le `busy_timeout` fait patienter l'une derrière l'autre, au
    lieu de les faire migrer en parallèle). La version est **relue après
    l'acquisition du verrou** : la seconde découvre alors le schéma déjà à jour et
    ne rejoue pas les migrations (idempotence vraie sous concurrence).
    """
    current = _read_user_version(conn)
    if current >= config.SCHEMA_VERSION:
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Relecture APRÈS le verrou : une autre connexion a pu migrer entre-temps.
        current = _read_user_version(conn)
        for version in range(current, config.SCHEMA_VERSION):
            migration = MIGRATIONS.get(version)
            if migration is None:
                raise RuntimeError(f"Migration manquante : schéma v{version} -> v{version + 1}")
            migration(conn)
        _write_user_version(conn, config.SCHEMA_VERSION)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


T = TypeVar("T")


def _backoff(attempt: int) -> None:
    """Attente entre deux tentatives d'écriture.

    Isolée dans une fonction pour que les tests puissent la neutraliser (et
    relâcher un verrou simulé) sans attendre réellement.
    """
    time.sleep(config.SQLITE_WRITE_BACKOFF_S * attempt)


def _retry_locked(operation: Callable[[], T]) -> T:
    """Rejoue une opération bloquée par un verrou SQLite temporaire.

    SQLite lève `OperationalError: database is locked` quand `busy_timeout`
    expire. On rejoue l'instruction avec un back-off linéaire ; un verrou
    permanent finit par remonter l'erreur après `config.SQLITE_WRITE_RETRIES`
    tentatives (pas de boucle infinie). Toute autre erreur remonte aussitôt.
    """
    for attempt in range(config.SQLITE_WRITE_RETRIES):
        try:
            return operation()
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or attempt == config.SQLITE_WRITE_RETRIES - 1:
                raise
            _backoff(attempt + 1)
    raise AssertionError("retry épuisé sans erreur")  # pragma: no cover - inatteignable


class _LockRetryingConnection(sqlite3.Connection):
    """Connexion qui retente une instruction bloquée par un verrou temporaire.

    Le retry vit au niveau des méthodes d'exécution : toutes les écritures de ce
    module passent par là (y compris `BEGIN IMMEDIATE` / `COMMIT` des migrations),
    sans décorer une à une la trentaine de fonctions d'écriture.

    Le `commit` implicite du `with _conn()` n'est pas retenté : en WAL, le verrou
    d'écriture est acquis dès la première instruction, donc un `COMMIT` bloqué
    n'est pas le cas réaliste.
    """

    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        return _retry_locked(lambda: super(_LockRetryingConnection, self).execute(sql, parameters))

    def executemany(self, sql: str, seq_of_parameters: Any, /) -> sqlite3.Cursor:
        return _retry_locked(
            lambda: super(_LockRetryingConnection, self).executemany(sql, seq_of_parameters)
        )

    def executescript(self, sql_script: str, /) -> sqlite3.Cursor:
        return _retry_locked(lambda: super(_LockRetryingConnection, self).executescript(sql_script))


def _conn() -> sqlite3.Connection:
    # Le dossier de données peut ne pas exister au premier lancement d'une
    # installation fraîche (pipx/pip) : on le crée, sinon SQLite échoue avec
    # « unable to open database file ».
    Path(config.CACHE_DB).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        config.CACHE_DB,
        timeout=config.SQLITE_BUSY_TIMEOUT,
        factory=_LockRetryingConnection,
    )
    # `busy_timeout` d'abord sur la connexion : attend sous contention plutôt
    # que lever `database is locked` (essentiel quand plusieurs threads écrivent).
    conn.execute(f"PRAGMA busy_timeout={config.SQLITE_BUSY_TIMEOUT}")
    conn.execute("PRAGMA foreign_keys=ON")
    # WAL : lecture/écriture concurrentes. Le changement de journal_mode peut
    # être en contention transitoire au tout premier accès multi-thread : on le
    # protège (un accès suivant le repassera en WAL si besoin), jamais bloquant.
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.OperationalError:
        pass
    try:
        _migrate(conn)
    except Exception:
        conn.close()
        raise
    return conn


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Connexion brute à la base (PRAGMA et migrations appliqués), fermée en sortie.

    Réservée aux modules de `data/` ayant besoin d'opérations non couvertes par
    l'API publique de ce module (sauvegarde/restauration). Tout le reste doit
    passer par les fonctions publiques : c'est ce qui garde le SQL confiné ici.
    """
    conn = _conn()
    try:
        yield conn
    finally:
        conn.close()


def get(ticker: str, kind: str, ttl: int) -> Any | None:
    """Renvoie l'objet caché s'il existe et n'a pas expiré, sinon None.

    Un blob illisible (pickle écrit par une version antérieure du paquet, classe
    renommée ou disparue) est traité comme un **miss** : l'entrée est purgée et
    l'appelant refait sa requête. Le cache est une optimisation, jamais une
    dépendance — un cache corrompu ne doit pas casser l'application.
    """
    with _conn() as conn:
        row = conn.execute(
            "SELECT payload, fetched_at FROM cache WHERE ticker=? AND kind=?",
            (ticker.upper(), kind),
        ).fetchone()
    if row is None:
        return None
    payload, fetched_at = row
    if time.time() - fetched_at > ttl:
        return None
    try:
        return pickle.loads(payload)
    except Exception as exc:  # noqa: BLE001 — tout blob illisible = miss
        logger.warning(
            "cache illisible (ticker=%s, kind=%s, type=%s) : entrée purgée",
            safe_label(ticker),
            safe_label(kind),
            type(exc).__name__,
        )
        _purge_entry(ticker, kind)
        return None


def _purge_entry(ticker: str, kind: str) -> None:
    """Supprime une entrée illisible (best-effort : jamais bloquant)."""
    try:
        with _conn() as conn:
            conn.execute(
                "DELETE FROM cache WHERE ticker=? AND kind=?",
                (ticker.upper(), kind),
            )
    except sqlite3.Error:
        pass


def put(ticker: str, kind: str, value: Any) -> None:
    with _conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cache (ticker, kind, payload, fetched_at) VALUES (?,?,?,?)",
            (ticker.upper(), kind, pickle.dumps(value), time.time()),
        )


def invalidate(ticker: str) -> None:
    """Refresh manuel : purge toutes les entrées d'un ticker."""
    with _conn() as conn:
        conn.execute("DELETE FROM cache WHERE ticker=?", (ticker.upper(),))


def purge_kind(ticker: str, kind: str) -> None:
    """Purge une seule famille d'entrées de cache pour un ticker."""
    with _conn() as conn:
        conn.execute(
            "DELETE FROM cache WHERE ticker=? AND kind=?",
            (ticker.upper(), kind),
        )


# --- Réglages utilisateur ----------------------------------------------------


def get_settings() -> dict[str, Any]:
    """Réglages effectifs, avec les défauts appliqués pour ceux jamais définis.

    Lit la table `settings` et fusionne avec `config.SETTING_DEFS` : toute clé
    absente (ou invalide) retombe sur son défaut. Ne lève jamais — un réglage
    corrompu en base ne doit pas casser les fiches. Le type de la valeur suit le
    défaut du `SETTING_DEFS` (`int` pour les fenêtres de MM, `str` pour le
    benchmark du portefeuille). Les index de MM sont renvoyés la longueur de la
    série étant vérifiée en aval (trend_is_bullish renvoie None).
    """
    out: dict[str, Any] = {key: defs["default"] for key, defs in config.SETTING_DEFS.items()}
    with _conn() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    for key, raw in rows:
        spec = config.SETTING_DEFS.get(key)
        if spec is None:
            continue  # clé obsolète, ignorée (schéma extensible)
        val = _coerce_setting(spec["default"], raw)
        if val is None or not _setting_valid(key, val):
            continue  # valeur corrompue -> défaut
        out[key] = val
    return out


def _coerce_setting(default: int | str, raw: object) -> int | str | None:
    """Convertit une valeur brute en base vers le type du défaut (None si invalide)."""
    try:
        if isinstance(default, bool):  # bool avant int (bool est sous-classe de int)
            return None
        if isinstance(default, int):
            return int(raw)  # type: ignore[arg-type]
        return str(raw)
    except (TypeError, ValueError):
        return None


def set_settings(partial: dict) -> dict[str, Any]:
    """Fusionne et persiste les réglages, puis renvoie l'état complet.

    N'accepte que des clés de `SETTING_DEFS` (les autres sont ignorées). Valide
    chaque valeur via `_setting_valid` (bornes + cohérence short<long) : lève
    ValueError si invalide (l'API la transforme en 422). La cohérence croisée est
    vérifiée sur l'état complet : moyennes mobiles (courte < longue) et seuils de
    conviction (Tier 1 > Tier 2). Les clés absentes du dict `partial` conservent
    leur valeur courante.
    """
    current = get_settings()
    for key, raw in partial.items():
        spec = config.SETTING_DEFS.get(key)
        if spec is None:
            continue
        val = _coerce_setting(spec["default"], raw)
        if val is None:
            raise ValueError(f"Réglage invalide pour {key} : {raw!r}")
        if not _setting_valid(key, val):
            raise ValueError(f"Réglage hors bornes ou incohérent pour {key} : {val}")
        current[key] = val
    # Cohérence globale recalculée sur l'état complet (short < long).
    if not (
        _setting_valid("trend_ma_short", current["trend_ma_short"])
        and _setting_valid("trend_ma_long", current["trend_ma_long"])
        and current["trend_ma_short"] < current["trend_ma_long"]  # type: ignore[operator]
    ):
        raise ValueError("Moyenne mobile courte doit être < la longue")
    # Seuils de conviction (#27) : un seuil Tier 1 sous le Tier 2 n'a pas de sens
    # (le Tier 1 deviendrait plus permissif que le Tier 2).
    if not (
        _setting_valid("conviction_tier1_min", current["conviction_tier1_min"])
        and _setting_valid("conviction_tier2_min", current["conviction_tier2_min"])
        and current["conviction_tier1_min"] > current["conviction_tier2_min"]  # type: ignore[operator]
    ):
        raise ValueError("Le seuil Tier 1 doit être supérieur au seuil Tier 2")
    with _conn() as conn:
        for key, val in current.items():
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?,?,?)",
                (key, str(val), time.time()),
            )
    return current


def _setting_valid(key: str, value: int | str) -> bool:
    """Respecte les bornes du réglage (SETTING_DEFS.min/max).

    Pour un `int`, les bornes sont numériques ; pour une `str`, ce sont des bornes
    de LONGUEUR (min/max de caractères). Le type est celui du défaut. Un réglage
    qui déclare `choices` (liste fermée, ex. la période du portefeuille) n'accepte
    que ces valeurs.
    """
    spec = config.SETTING_DEFS.get(key)
    if spec is None:
        return False
    choices = spec.get("choices")
    if choices is not None and value not in choices:
        return False
    default = spec["default"]
    if isinstance(default, int) and not isinstance(default, bool):
        if isinstance(value, bool) or not isinstance(value, int):
            return False
        return spec["min"] <= value <= spec["max"]
    if isinstance(default, str):
        if not isinstance(value, str):
            return False
        return spec["min"] <= len(value) <= spec["max"]
    return False


# --- Paramètres de valorisation par titre (#20) ------------------------------


def get_valuation_settings(ticker: str) -> dict | None:
    """Paramètres de la calculatrice pour un titre, ou None si jamais enregistrés.

    Le payload est un JSON opaque : sa validation (clés, types) est faite par le
    service, pas ici. Ne lève jamais — une entrée corrompue est ignorée.
    """
    with _conn() as conn:
        row = conn.execute(
            "SELECT payload FROM valuation_settings WHERE ticker=?",
            (ticker.upper(),),
        ).fetchone()
    if row is None:
        return None
    try:
        data = json.loads(row[0])
    except (json.JSONDecodeError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def set_valuation_settings(ticker: str, payload: dict) -> None:
    """Enregistre (remplace) les paramètres de valorisation d'un titre."""
    with _conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO valuation_settings (ticker, payload, updated_at) "
            "VALUES (?,?,?)",
            (ticker.upper(), json.dumps(payload), time.time()),
        )


def clear_valuation_settings(ticker: str) -> None:
    """Efface les paramètres enregistrés d'un titre (« Réinitialiser »)."""
    with _conn() as conn:
        conn.execute("DELETE FROM valuation_settings WHERE ticker=?", (ticker.upper(),))


# --- Thèses d'entreprise (#09.3) --------------------------------------------


def get_thesis(ticker: str) -> dict | None:
    """Thèse d'un titre, ou None si absente. `content` décodé depuis le JSON.

    Le payload est opaque : sa structure est validée côté service, pas ici. Une
    entrée corrompue (JSON invalide) est traitée comme absente — jamais de crash.
    """
    with _conn() as conn:
        row = conn.execute(
            "SELECT id, ticker, content, created_at, updated_at FROM theses WHERE ticker=?",
            (ticker.upper(),),
        ).fetchone()
    if row is None:
        return None
    try:
        content = json.loads(row[2])
    except (json.JSONDecodeError, TypeError):
        return None
    return {
        "id": row[0],
        "ticker": row[1],
        "content": content,
        "created_at": row[3],
        "updated_at": row[4],
    }


def list_theses() -> list[dict]:
    """Toutes les thèses (métadonnées seules, `content` exclu), par titre."""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT id, ticker, created_at, updated_at FROM theses ORDER BY ticker"
        ).fetchall()
    return [{"id": r[0], "ticker": r[1], "created_at": r[2], "updated_at": r[3]} for r in rows]


def save_thesis(ticker: str, content: dict) -> int:
    """Crée ou remplace la thèse d'un titre (une par ticker). Renvoie l'id.

    `created_at` est préservé lors d'une mise à jour ; `updated_at` est réécrit.
    """
    now = time.time()
    key = ticker.upper()
    with _conn() as conn:
        row = conn.execute("SELECT id FROM theses WHERE ticker=?", (key,)).fetchone()
        payload = json.dumps(content)
        if row is None:
            cur = conn.execute(
                "INSERT INTO theses (ticker, content, created_at, updated_at) VALUES (?,?,?,?)",
                (key, payload, now, now),
            )
            return int(cur.lastrowid)
        conn.execute(
            "UPDATE theses SET content=?, updated_at=? WHERE ticker=?",
            (payload, now, key),
        )
        return int(row[0])


def delete_thesis(ticker: str) -> None:
    """Supprime la thèse d'un titre (silencieux si absente)."""
    with _conn() as conn:
        conn.execute("DELETE FROM theses WHERE ticker=?", (ticker.upper(),))


# --- Points de contrôle suivis (#21) -----------------------------------------


def list_checkpoints(ref: str) -> list[dict]:
    """Points de contrôle d'un ticker, par ordre de création (plus ancien d'abord).

    L'ordre de création est l'ordre d'affichage : c'est celui dans lequel
    l'utilisateur a écrit sa liste, et il ne doit pas bouger au cochage.
    """
    with _conn() as conn:
        rows = conn.execute(
            "SELECT id, label, done FROM checkpoints WHERE ref=? ORDER BY created_at, id",
            (ref,),
        ).fetchall()
    return [{"id": r[0], "label": r[1], "done": bool(r[2])} for r in rows]


def get_checkpoint(checkpoint_id: int) -> dict | None:
    """Un point de contrôle par id. None si absent."""
    with _conn() as conn:
        row = conn.execute(
            "SELECT id, ref, label, done FROM checkpoints WHERE id=?", (checkpoint_id,)
        ).fetchone()
    if row is None:
        return None
    return {"id": row[0], "ref": row[1], "label": row[2], "done": bool(row[3])}


def count_checkpoints(ref: str) -> int:
    """Nombre de points de contrôle d'un ticker (cap `CHECKPOINT_MAX_PER_REF`)."""
    with _conn() as conn:
        return int(
            conn.execute("SELECT COUNT(*) FROM checkpoints WHERE ref=?", (ref,)).fetchone()[0]
        )


def add_checkpoint(ref: str, label: str, done: bool = False) -> int:
    with _conn() as conn:
        cur = conn.execute(
            "INSERT INTO checkpoints (ref, label, done, created_at) VALUES (?,?,?,?)",
            (ref, label, 1 if done else 0, time.time()),
        )
        return int(cur.lastrowid)


def update_checkpoint(checkpoint_id: int, label: str, done: bool) -> None:
    with _conn() as conn:
        conn.execute(
            "UPDATE checkpoints SET label=?, done=? WHERE id=?",
            (label, 1 if done else 0, checkpoint_id),
        )


def delete_checkpoint(checkpoint_id: int) -> None:
    with _conn() as conn:
        conn.execute("DELETE FROM checkpoints WHERE id=?", (checkpoint_id,))


# --- Watchlist (#25) ---------------------------------------------------------
# Tickers normalisés en majuscules (comme les thèses/checkpoints) : la couche
# `services/` valide, ici on ne fait que du SQL confiné. `upsert_watch_item`
# PRÉSERVE `added_at` quand seul le tier change — la date d'entrée dans la
# watchlist reste la date du premier ajout.


def list_watch_items() -> list[dict]:
    """Valeurs suivies, triées par tier puis ticker (ordre stable de la liste)."""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT ticker, tier, added_at FROM watchlist_items ORDER BY tier, ticker"
        ).fetchall()
    return [{"ticker": r[0], "tier": int(r[1]), "added_at": r[2]} for r in rows]


def get_watch_item(ticker: str) -> dict | None:
    """Une valeur suivie (ticker + tier + date d'ajout), ou None."""
    with _conn() as conn:
        row = conn.execute(
            "SELECT ticker, tier, added_at FROM watchlist_items WHERE ticker=?",
            (ticker.upper(),),
        ).fetchone()
    if row is None:
        return None
    return {"ticker": row[0], "tier": int(row[1]), "added_at": row[2]}


def upsert_watch_item(ticker: str, tier: int) -> None:
    """Ajoute ou déplace une valeur ; `added_at` est conservé si elle existe déjà."""
    key = ticker.upper()
    with _conn() as conn:
        row = conn.execute("SELECT ticker FROM watchlist_items WHERE ticker=?", (key,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO watchlist_items (ticker, tier, added_at) VALUES (?,?,?)",
                (key, tier, time.time()),
            )
        else:
            conn.execute("UPDATE watchlist_items SET tier=? WHERE ticker=?", (tier, key))


def delete_watch_item(ticker: str) -> bool:
    """Retire une valeur. Renvoie True si une ligne existait."""
    with _conn() as conn:
        cur = conn.execute("DELETE FROM watchlist_items WHERE ticker=?", (ticker.upper(),))
        return cur.rowcount > 0


def count_watch_items() -> int:
    """Nombre de valeurs suivies (plafond `config.WATCHLIST_MAX_ITEMS`)."""
    with _conn() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM watchlist_items").fetchone()[0])


def get_ticker_ref(ticker: str) -> str | None:
    """Date de début de la fenêtre de confiance d'un titre (ISO), ou None."""
    with _conn() as conn:
        row = conn.execute(
            "SELECT ref_start FROM ticker_refs WHERE ticker=?", (ticker.upper(),)
        ).fetchone()
    return None if row is None else str(row[0])


def set_ticker_ref(ticker: str, ref_start: str) -> None:
    """Enregistre (remplace) la référence d'un titre. `ref_start` est validée côté service."""
    key = ticker.upper()
    with _conn() as conn:
        conn.execute(
            "INSERT INTO ticker_refs (ticker, ref_start, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(ticker) DO UPDATE SET ref_start=excluded.ref_start, "
            "updated_at=excluded.updated_at",
            (key, ref_start, time.time()),
        )


def clear_ticker_ref(ticker: str) -> None:
    """Efface la référence d'un titre (retour à la fenêtre 20 ans par défaut)."""
    with _conn() as conn:
        conn.execute("DELETE FROM ticker_refs WHERE ticker=?", (ticker.upper(),))


def list_ticker_refs() -> dict[str, str]:
    """Toutes les références `{ticker: ref_start}` (une seule requête pour le scan)."""
    with _conn() as conn:
        rows = conn.execute("SELECT ticker, ref_start FROM ticker_refs ORDER BY ticker").fetchall()
    return {r[0]: r[1] for r in rows}


# --- Journal des changements (#36) ------------------------------------------
# SQL confiné : le service valide les dates et les tickers, ici on ne fait que
# persister/relire. `trend_bullish` est stocké en 0/1/NULL et restitué en booléen
# (ou None : indicateur absent), comme les autres colonnes optionnelles.


def _snapshot_bool(value: object) -> int | None:
    """Convertit un booléen métier en entier SQLite (None reste None)."""
    if value is None:
        return None
    return 1 if value else 0


def upsert_snapshots(rows: list[dict]) -> int:
    """Écrit des photos d'indicateurs, une par `(ticker, day)`.

    La clé primaire rend l'appel idempotent : réexécuter un classement le même
    jour **remplace** la photo précédente. `recorded_at` vaut l'horodatage fourni
    ou, à défaut, l'instant courant. Renvoie le nombre de lignes traitées.
    """
    if not rows:
        return 0
    now = time.time()
    values = [
        (
            str(row["ticker"]).upper(),
            str(row["day"]),
            row.get("tier"),
            row.get("price"),
            row.get("z"),
            row.get("safety_margin_pct"),
            row.get("pot_5y_pct"),
            row.get("trend_gap_pct"),
            _snapshot_bool(row.get("trend_bullish")),
            float(row.get("recorded_at", now)),
        )
        for row in rows
    ]
    with _conn() as conn:
        conn.executemany(
            "INSERT INTO indicator_snapshots "
            "(ticker, day, tier, price, z, safety_margin_pct, pot_5y_pct, "
            "trend_gap_pct, trend_bullish, recorded_at) VALUES (?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(ticker, day) DO UPDATE SET "
            "tier=excluded.tier, price=excluded.price, z=excluded.z, "
            "safety_margin_pct=excluded.safety_margin_pct, "
            "pot_5y_pct=excluded.pot_5y_pct, trend_gap_pct=excluded.trend_gap_pct, "
            "trend_bullish=excluded.trend_bullish, recorded_at=excluded.recorded_at",
            values,
        )
    return len(values)


def _snapshot_row(row: tuple) -> dict:
    """Une photo relue, types restaurés (booléen 0/1 -> bool/None)."""
    return {
        "ticker": row[0],
        "day": row[1],
        "tier": None if row[2] is None else int(row[2]),
        "price": row[3],
        "z": row[4],
        "safety_margin_pct": row[5],
        "pot_5y_pct": row[6],
        "trend_gap_pct": row[7],
        "trend_bullish": None if row[8] is None else bool(row[8]),
        "recorded_at": row[9],
    }


_SNAPSHOT_COLUMNS = (
    "ticker, day, tier, price, z, safety_margin_pct, pot_5y_pct, "
    "trend_gap_pct, trend_bullish, recorded_at"
)


def list_snapshots(since: str | None = None) -> list[dict]:
    """Photos d'indicateurs, triées par ticker puis par jour.

    `since` (jour ISO) ne garde que les photos **à partir de** ce jour ; sans
    filtre, tout le journal est renvoyé (volume négligeable : une ligne par titre
    et par jour). Le service des changements lit l'historique complet pour
    choisir la photo de base.
    """
    sql = f"SELECT {_SNAPSHOT_COLUMNS} FROM indicator_snapshots"
    params: tuple[object, ...] = ()
    if since is not None:
        sql += " WHERE day >= ?"
        params = (since,)
    sql += " ORDER BY ticker, day"
    with _conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_snapshot_row(row) for row in rows]


def list_snapshots_for_ticker(ticker: str, since: str | None = None) -> list[dict]:
    """Photos d'un titre, de la plus ancienne à la plus récente (filtre `since`)."""
    sql = f"SELECT {_SNAPSHOT_COLUMNS} FROM indicator_snapshots WHERE ticker=?"
    params: list[object] = [ticker.upper()]
    if since is not None:
        sql += " AND day >= ?"
        params.append(since)
    sql += " ORDER BY day"
    with _conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_snapshot_row(row) for row in rows]


# --- Brouillons d'import (#23) ----------------------------------------------
# Staging : un import proposé (par une IA via le MCP, ou par un collage UI) est
# stocké `pending` et n'a AUCUN effet métier. Seule `apply_import_draft`
# (appelée par la route REST, jamais par un outil MCP) écrit dans les tables
# réelles. `payload` est un JSON opaque (structure validée côté service).


def add_import_draft(target: str, ref: str, payload: dict, status: str = "pending") -> int:
    """Crée un brouillon d'import et renvoie son identifiant."""
    with _conn() as conn:
        cur = conn.execute(
            "INSERT INTO import_drafts (target, ref, payload, status, created_at) VALUES (?,?,?,?,?)",
            (target, ref, json.dumps(payload), status, time.time()),
        )
        return int(cur.lastrowid)


def get_import_draft(draft_id: int) -> dict | None:
    """Un brouillon par id (payload décodé). None si absent."""
    with _conn() as conn:
        row = conn.execute(
            "SELECT id, target, ref, payload, status, created_at, applied_at "
            "FROM import_drafts WHERE id=?",
            (draft_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row[0],
        "target": row[1],
        "ref": row[2],
        "payload": json.loads(row[3]),
        "status": row[4],
        "created_at": row[5],
        "applied_at": row[6],
    }


def list_import_drafts(status: str = "pending") -> list[dict]:
    """Brouillons d'un statut, du plus récent au plus ancien (payload exclus)."""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT id, target, ref, status, created_at, applied_at "
            "FROM import_drafts WHERE status=? ORDER BY created_at DESC, id DESC",
            (status,),
        ).fetchall()
    return [
        {
            "id": r[0],
            "target": r[1],
            "ref": r[2],
            "status": r[3],
            "created_at": r[4],
            "applied_at": r[5],
        }
        for r in rows
    ]


def count_import_drafts(status: str = "pending") -> int:
    """Nombre de brouillons d'un statut (cap `IMPORT_MAX_DRAFTS`)."""
    with _conn() as conn:
        return int(
            conn.execute("SELECT COUNT(*) FROM import_drafts WHERE status=?", (status,)).fetchone()[
                0
            ]
        )


def list_import_draft_ids_before(cutoff: float, status: str = "pending") -> list[int]:
    """Identifiants des brouillons d'un statut créés avant `cutoff` (purge TTL)."""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT id FROM import_drafts WHERE status=? AND created_at < ? ORDER BY created_at",
            (status, cutoff),
        ).fetchall()
    return [int(r[0]) for r in rows]


def mark_import_draft(draft_id: int, status: str) -> None:
    """Change le statut d'un brouillon (`applied` / `rejected`) et date l'acte.

    La ligne est **conservée** : c'est la trace d'audit (qui a appliqué quoi, et
    quand). On ne supprime que les brouillons purgés (TTL) ou explicitement
    effacés.
    """
    with _conn() as conn:
        conn.execute(
            "UPDATE import_drafts SET status=?, applied_at=? WHERE id=?",
            (status, time.time(), draft_id),
        )


def apply_import_draft(draft_id: int, ref: str, entries: list[Entry]) -> int:
    """Applique un brouillon **en une seule transaction** : écrit les données
    manuelles ET marque le brouillon `applied`.

    C'est le point dur de l'atomicité (#23) : si l'écriture métier et le passage
    de statut étaient séparés, un crash entre les deux laisserait un brouillon
    `pending` avec les données **déjà écrites** — le rejouer dupliquerait
    l'import. Le contexte `with _conn()` commit tout ou rien.

    La ligne `applied` est conservée (audit) : `list_import_drafts("applied")`
    reste donc observable. Renvoie le nombre d'entrées écrites.
    """
    ticker = ref.upper()
    now = time.time()
    with _conn() as conn:
        for e in entries:
            conn.execute(
                "INSERT OR REPLACE INTO manual_fundamentals "
                "(ticker, year, metric, value, added_at) VALUES (?,?,?,?,?)",
                (ticker, e["year"], e["metric"], e["value"], now),
            )
        conn.execute(
            "UPDATE import_drafts SET status=?, applied_at=? WHERE id=?",
            ("applied", now, draft_id),
        )
    return len(entries)


def delete_import_draft(draft_id: int) -> None:
    """Supprime définitivement un brouillon (purge TTL ou effacement)."""
    with _conn() as conn:
        conn.execute("DELETE FROM import_drafts WHERE id=?", (draft_id,))


# --- Manuel fundamentals ---

Entry = dict[str, str | float]  # {"ticker": str, "year": int, "metric": str, "value": float}


def get_manual(ticker: str) -> list[Entry]:
    """Toutes les entrées manuelles pour un ticker."""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT year, metric, value FROM manual_fundamentals WHERE ticker=? ORDER BY year DESC, metric",
            (ticker.upper(),),
        ).fetchall()
    return [{"year": r[0], "metric": r[1], "value": r[2]} for r in rows]


def put_manual(ticker: str, entries: list[Entry]) -> None:
    """Insère ou remplace des entrées manuelles (batch)."""
    ticker = ticker.upper()
    now = time.time()
    with _conn() as conn:
        for e in entries:
            conn.execute(
                "INSERT OR REPLACE INTO manual_fundamentals (ticker, year, metric, value, added_at) VALUES (?,?,?,?,?)",
                (ticker, e["year"], e["metric"], e["value"], now),
            )


def delete_manual_year(ticker: str, year: int) -> None:
    """Supprime toutes les entrées manuelles d'une année."""
    with _conn() as conn:
        conn.execute(
            "DELETE FROM manual_fundamentals WHERE ticker=? AND year=?",
            (ticker.upper(), year),
        )


def delete_manual(ticker: str) -> None:
    """Supprime toutes les entrées manuelles d'un ticker."""
    with _conn() as conn:
        conn.execute(
            "DELETE FROM manual_fundamentals WHERE ticker=?",
            (ticker.upper(),),
        )


# --- Événements (annotations datées des graphiques) --------------------------


def list_events(ref: str) -> list[dict]:
    """Événements d'un graphe (ref = ticker, RATIO:A/B ou INDEX:<id>), par date."""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT id, event_date, label, description FROM events WHERE ref=? ORDER BY event_date, id",
            (ref,),
        ).fetchall()
    return [{"id": r[0], "date": r[1], "label": r[2], "description": r[3]} for r in rows]


def get_event(event_id: int) -> dict | None:
    """Un événement par id. None si absent."""
    with _conn() as conn:
        row = conn.execute(
            "SELECT id, ref, event_date, label, description FROM events WHERE id=?", (event_id,)
        ).fetchone()
    if row is None:
        return None
    return {"id": row[0], "ref": row[1], "date": row[2], "label": row[3], "description": row[4]}


def add_event(ref: str, date: str, label: str, description: str | None) -> int:
    with _conn() as conn:
        cur = conn.execute(
            "INSERT INTO events (ref, event_date, label, description, created_at) VALUES (?,?,?,?,?)",
            (ref, date, label, description, time.time()),
        )
        return int(cur.lastrowid)


def update_event(event_id: int, date: str, label: str, description: str | None) -> None:
    with _conn() as conn:
        conn.execute(
            "UPDATE events SET event_date=?, label=?, description=? WHERE id=?",
            (date, label, description, event_id),
        )


def delete_event(event_id: int) -> None:
    with _conn() as conn:
        conn.execute("DELETE FROM events WHERE id=?", (event_id,))


# --- Indices personnalisés ---------------------------------------------------
# Définitions persistées (survivent au refresh et aux redémarrages), pattern des
# données manuelles. Les séries calculées, elles, passent par la table `cache`
# (clé `INDEX:<id>` / kind "basket") avec le TTL prix standard.


def list_indices_by_category() -> list[dict]:
    """Catégories + indices (définitions uniquement, aucun calcul)."""
    with _conn() as conn:
        rows = conn.execute(
            """
            SELECT c.id, c.name, i.id, i.name, i.tickers
            FROM custom_categories c
            LEFT JOIN custom_indices i ON i.category_id = c.id
            ORDER BY c.name, i.name
            """
        ).fetchall()
    cats: dict[int, dict] = {}
    for cat_id, cat_name, idx_id, idx_name, tickers in rows:
        if cat_id not in cats:
            cats[cat_id] = {"id": cat_id, "name": cat_name, "indices": []}
        if idx_id is not None:
            cats[cat_id]["indices"].append(
                {"id": idx_id, "name": idx_name, "tickers": json.loads(tickers)}
            )
    return list(cats.values())


def get_index_definition(index_id: int) -> dict | None:
    """Définition d'un indice (avec sa catégorie). None si absent."""
    with _conn() as conn:
        row = conn.execute(
            """
            SELECT i.id, i.name, i.tickers, c.id, c.name
            FROM custom_indices i
            JOIN custom_categories c ON c.id = i.category_id
            WHERE i.id = ?
            """,
            (index_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row[0],
        "name": row[1],
        "tickers": json.loads(row[2]),
        "category_id": row[3],
        "category": row[4],
    }


def category_exists(category_id: int) -> bool:
    with _conn() as conn:
        row = conn.execute("SELECT 1 FROM custom_categories WHERE id=?", (category_id,)).fetchone()
    return row is not None


def create_category(name: str) -> int:
    with _conn() as conn:
        cur = conn.execute(
            "INSERT INTO custom_categories (name, created_at) VALUES (?,?)",
            (name, time.time()),
        )
        return int(cur.lastrowid)


def delete_category(category_id: int) -> None:
    """Supprime une catégorie et ses indices (cascade) + purge leurs caches."""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT id FROM custom_indices WHERE category_id=?", (category_id,)
        ).fetchall()
        conn.execute("DELETE FROM custom_categories WHERE id=?", (category_id,))
    for (idx_id,) in rows:
        invalidate(f"INDEX:{idx_id}")


def create_index(category_id: int, name: str, tickers: list[str]) -> int:
    with _conn() as conn:
        cur = conn.execute(
            "INSERT INTO custom_indices (category_id, name, tickers, created_at) VALUES (?,?,?,?)",
            (category_id, name, json.dumps(tickers), time.time()),
        )
        return int(cur.lastrowid)


def update_index(index_id: int, category_id: int, name: str, tickers: list[str]) -> None:
    """Remplace la définition complète d'un indice (+ purge de sa série cachée)."""
    with _conn() as conn:
        conn.execute(
            "UPDATE custom_indices SET category_id=?, name=?, tickers=? WHERE id=?",
            (category_id, name, json.dumps(tickers), index_id),
        )
    invalidate(f"INDEX:{index_id}")


def delete_index(index_id: int) -> None:
    """Supprime un indice (+ purge de sa série cachée)."""
    with _conn() as conn:
        conn.execute("DELETE FROM custom_indices WHERE id=?", (index_id,))
    invalidate(f"INDEX:{index_id}")


# --- Portefeuille (#17) ------------------------------------------------------
# I/O brut des tables du portefeuille. La validation vit dans `data/portfolio.py`
# (comme `events.py` au-dessus de ces fonctions) : ce module reste du SQL pur.


def list_portfolio_accounts() -> list[dict]:
    with _conn() as conn:
        rows = conn.execute(
            "SELECT id, name, currency, created_at FROM portfolio_accounts ORDER BY name, id"
        ).fetchall()
    return [{"id": r[0], "name": r[1], "currency": r[2], "created_at": r[3]} for r in rows]


def get_portfolio_account(account_id: int) -> dict | None:
    with _conn() as conn:
        row = conn.execute(
            "SELECT id, name, currency, created_at FROM portfolio_accounts WHERE id=?",
            (account_id,),
        ).fetchone()
    if row is None:
        return None
    return {"id": row[0], "name": row[1], "currency": row[2], "created_at": row[3]}


def create_portfolio_account(name: str, currency: str) -> int:
    with _conn() as conn:
        cur = conn.execute(
            "INSERT INTO portfolio_accounts (name, currency, created_at) VALUES (?,?,?)",
            (name, currency, time.time()),
        )
        return int(cur.lastrowid)


def delete_portfolio_account(account_id: int) -> None:
    """Supprime un compte (transactions/dividendes en cascade via FK)."""
    with _conn() as conn:
        conn.execute("DELETE FROM portfolio_accounts WHERE id=?", (account_id,))


def list_portfolio_transactions(
    account_id: int | None = None, tag: str | None = None
) -> list[dict]:
    """Transactions, filtrables par compte et/ou étiquette (#17.6). Tri : date puis id.

    Les deux filtres se **combinent** (ET) : « ce compte ET cette étiquette »
    autant que l'un ou l'autre seul. `tag=None` = pas de filtre d'étiquette (et
    non « les transactions sans étiquette ») : la sémantique « sans étiquette »
    n'est pas exposée (le sélecteur du front propose « Toutes » uniquement).
    """
    where: list[str] = []
    params: list[object] = []
    if account_id is not None:
        where.append("account_id=?")
        params.append(account_id)
    if tag is not None:
        where.append("tag=?")
        params.append(tag)
    sql = (
        "SELECT id, account_id, ticker, side, trade_date, quantity, price, fees, "
        "currency, note, tag, created_at FROM portfolio_transactions"
    )
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY trade_date, id"
    with _conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_tx_row(r) for r in rows]


def list_portfolio_tags(account_id: int | None = None) -> list[str]:
    """Étiquettes distinctes non vides des transactions, triées (insensible casse).

    Aucune table de référence : un portefeuille virtuel n'existe que par les
    transactions qui le portent. Sert l'auto-complétion et le sélecteur du front.

    `account_id` restreint la liste aux étiquettes présentes dans ce compte
    (#17.6) : le sélecteur du front ne propose alors que des étiquettes qui
    existent réellement pour le périmètre affiché (sinon on pourrait choisir une
    étiquette absente du compte et vider l'écran sans explication).
    """
    sql = "SELECT DISTINCT tag FROM portfolio_transactions WHERE tag IS NOT NULL AND tag<>''"
    params: list[object] = []
    if account_id is not None:
        sql += " AND account_id=?"
        params.append(account_id)
    sql += " ORDER BY tag COLLATE NOCASE"
    with _conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [r[0] for r in rows]


def get_portfolio_transaction(tx_id: int) -> dict | None:
    with _conn() as conn:
        row = conn.execute(
            "SELECT id, account_id, ticker, side, trade_date, quantity, price, fees, "
            "currency, note, tag, created_at FROM portfolio_transactions WHERE id=?",
            (tx_id,),
        ).fetchone()
    return None if row is None else _tx_row(row)


def add_portfolio_transaction(tx: dict) -> int:
    with _conn() as conn:
        cur = conn.execute(
            "INSERT INTO portfolio_transactions "
            "(account_id, ticker, side, trade_date, quantity, price, fees, currency, note, "
            "tag, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                tx["account_id"],
                tx["ticker"],
                tx["side"],
                tx["trade_date"],
                tx["quantity"],
                tx["price"],
                tx["fees"],
                tx["currency"],
                tx["note"],
                tx["tag"],
                time.time(),
            ),
        )
        return int(cur.lastrowid)


def update_portfolio_transaction(tx_id: int, tx: dict) -> None:
    with _conn() as conn:
        conn.execute(
            "UPDATE portfolio_transactions SET account_id=?, ticker=?, side=?, trade_date=?, "
            "quantity=?, price=?, fees=?, currency=?, note=?, tag=? WHERE id=?",
            (
                tx["account_id"],
                tx["ticker"],
                tx["side"],
                tx["trade_date"],
                tx["quantity"],
                tx["price"],
                tx["fees"],
                tx["currency"],
                tx["note"],
                tx["tag"],
                tx_id,
            ),
        )


def delete_portfolio_transaction(tx_id: int) -> None:
    with _conn() as conn:
        conn.execute("DELETE FROM portfolio_transactions WHERE id=?", (tx_id,))


def set_portfolio_transactions_tag(account_id: int | None, ticker: str, tag: str | None) -> int:
    """Applique une étiquette à TOUTES les transactions d'un titre (#17.6).

    « Étiqueter une position » = étiqueter les transactions qui la composent.
    `account_id=None` = tous les comptes ; sinon le seul compte donné. `tag=None`
    efface l'étiquette. Renvoie le nombre de lignes modifiées.
    """
    where = ["ticker=?"]
    params: list[object] = [ticker]
    if account_id is not None:
        where.append("account_id=?")
        params.append(account_id)
    sql = f"UPDATE portfolio_transactions SET tag=? WHERE {' AND '.join(where)}"
    with _conn() as conn:
        cur = conn.execute(sql, [tag, *params])
        return int(cur.rowcount)


def _tx_row(r: tuple) -> dict:
    return {
        "id": r[0],
        "account_id": r[1],
        "ticker": r[2],
        "side": r[3],
        "trade_date": r[4],
        "quantity": r[5],
        "price": r[6],
        "fees": r[7],
        "currency": r[8],
        "note": r[9],
        "tag": r[10],
        "created_at": r[11],
    }


def list_portfolio_dividends(account_id: int | None = None) -> list[dict]:
    with _conn() as conn:
        if account_id is None:
            rows = conn.execute(
                "SELECT id, account_id, ticker, pay_date, amount, status, source, created_at "
                "FROM portfolio_dividends ORDER BY pay_date, id"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, account_id, ticker, pay_date, amount, status, source, created_at "
                "FROM portfolio_dividends WHERE account_id=? ORDER BY pay_date, id",
                (account_id,),
            ).fetchall()
    return [_div_row(r) for r in rows]


def get_portfolio_dividend(div_id: int) -> dict | None:
    with _conn() as conn:
        row = conn.execute(
            "SELECT id, account_id, ticker, pay_date, amount, status, source, created_at "
            "FROM portfolio_dividends WHERE id=?",
            (div_id,),
        ).fetchone()
    return None if row is None else _div_row(row)


def add_portfolio_dividend(div: dict) -> int:
    with _conn() as conn:
        cur = conn.execute(
            "INSERT INTO portfolio_dividends "
            "(account_id, ticker, pay_date, amount, status, source, created_at) VALUES (?,?,?,?,?,?,?)",
            (
                div["account_id"],
                div["ticker"],
                div["pay_date"],
                div["amount"],
                div["status"],
                div["source"],
                time.time(),
            ),
        )
        return int(cur.lastrowid)


def update_portfolio_dividend(div_id: int, div: dict) -> None:
    with _conn() as conn:
        conn.execute(
            "UPDATE portfolio_dividends SET account_id=?, ticker=?, pay_date=?, amount=?, "
            "status=?, source=? WHERE id=?",
            (
                div["account_id"],
                div["ticker"],
                div["pay_date"],
                div["amount"],
                div["status"],
                div["source"],
                div_id,
            ),
        )


def delete_portfolio_dividend(div_id: int) -> None:
    with _conn() as conn:
        conn.execute("DELETE FROM portfolio_dividends WHERE id=?", (div_id,))


def _div_row(r: tuple) -> dict:
    return {
        "id": r[0],
        "account_id": r[1],
        "ticker": r[2],
        "pay_date": r[3],
        "amount": r[4],
        "status": r[5],
        "source": r[6],
        "created_at": r[7],
    }


# --- Résultats d'entreprise (#46) -------------------------------------------
# SQL confiné : `data/earnings.py` valide les tickers, périodes, sources et
# bornes. Ici on ne fait que persister/relire. `sources` est un JSON opaque relu
# de façon tolérante (une entrée corrompue retombe sur une liste vide, jamais sur
# un crash d'affichage).


def get_company_sources(ticker: str) -> dict | None:
    """Sources de la société pour un ticker, ou None si jamais enregistrées."""
    with _conn() as conn:
        row = conn.execute(
            "SELECT ticker, ir_url, isin, lei, updated_at FROM company_sources WHERE ticker=?",
            (ticker.upper(),),
        ).fetchone()
    if row is None:
        return None
    return {
        "ticker": row[0],
        "ir_url": row[1],
        "isin": row[2],
        "lei": row[3],
        "updated_at": row[4],
    }


def set_company_sources(ticker: str, ir_url: str | None, isin: str | None, lei: str | None) -> None:
    """Enregistre (remplace) les sources de la société. Valeurs déjà validées."""
    with _conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO company_sources (ticker, ir_url, isin, lei, updated_at) "
            "VALUES (?,?,?,?,?)",
            (ticker.upper(), ir_url, isin, lei, datetime.now(UTC).isoformat()),
        )


# --- Marques de versement (#52) ---------------------------------------------
# SQL confiné : `services/dividend_marks.py` valide ticker, date ISO et type
# avant d'écrire. Un ticker est stocké en majuscules (comme partout).


def get_dividend_marks(ticker: str) -> dict[str, str]:
    """Marques d'un ticker : `{date ISO: kind}`, triées par date."""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT pay_date, kind FROM dividend_marks WHERE ticker=? ORDER BY pay_date",
            (ticker.upper(),),
        ).fetchall()
    return {row[0]: row[1] for row in rows}


def set_dividend_mark(ticker: str, pay_date: str, kind: str) -> None:
    """Crée ou met à jour la marque `(ticker, pay_date)` (upsert)."""
    with _conn() as conn:
        conn.execute(
            "INSERT INTO dividend_marks (ticker, pay_date, kind, created_at) "
            "VALUES (?,?,?,?) "
            "ON CONFLICT(ticker, pay_date) DO UPDATE SET kind=excluded.kind",
            (ticker.upper(), pay_date, kind, datetime.now(UTC).isoformat()),
        )


def delete_dividend_mark(ticker: str, pay_date: str) -> bool:
    """Supprime une marque. Renvoie True si une ligne existait."""
    with _conn() as conn:
        cur = conn.execute(
            "DELETE FROM dividend_marks WHERE ticker=? AND pay_date=?",
            (ticker.upper(), pay_date),
        )
        return cur.rowcount > 0


def _report_sources(raw: object) -> list[dict]:
    """Liste de sources relue depuis son JSON (tolérante : corrompu -> vide)."""
    try:
        data = json.loads(str(raw))
    except (json.JSONDecodeError, TypeError):
        return []
    return data if isinstance(data, list) else []


_REPORT_COLUMNS = "id, ticker, period, published_on, content, sources, created_at, updated_at"


def _report_row(row: tuple, include_content: bool = True) -> dict:
    out = {
        "id": row[0],
        "ticker": row[1],
        "period": row[2],
        "published_on": row[3],
        "sources": _report_sources(row[5]),
        "created_at": row[6],
        "updated_at": row[7],
    }
    if include_content:
        out["content"] = row[4]
    return out


def list_earnings_reports(ticker: str, include_content: bool = True) -> list[dict]:
    """Fiches d'un ticker, de la publication la plus récente à la plus ancienne."""
    with _conn() as conn:
        rows = conn.execute(
            f"SELECT {_REPORT_COLUMNS} FROM earnings_reports WHERE ticker=? "
            "ORDER BY published_on DESC, period DESC",
            (ticker.upper(),),
        ).fetchall()
    return [_report_row(row, include_content) for row in rows]


def get_earnings_report(ticker: str, period: str) -> dict | None:
    """Une fiche par `(ticker, période)`, contenu inclus. None si absente."""
    with _conn() as conn:
        row = conn.execute(
            f"SELECT {_REPORT_COLUMNS} FROM earnings_reports WHERE ticker=? AND period=?",
            (ticker.upper(), period),
        ).fetchone()
    return None if row is None else _report_row(row)


def upsert_earnings_report(
    ticker: str,
    period: str,
    published_on: str,
    content: str,
    sources: list[dict],
) -> int:
    """Crée ou remplace une fiche `(ticker, période)`. Renvoie son id.

    `created_at` est préservé lors d'un remplacement ; `updated_at` est réécrit.
    """
    now = time.time()
    key = ticker.upper()
    payload = json.dumps(sources, ensure_ascii=False)
    with _conn() as conn:
        row = conn.execute(
            "SELECT id FROM earnings_reports WHERE ticker=? AND period=?",
            (key, period),
        ).fetchone()
        if row is None:
            cur = conn.execute(
                "INSERT INTO earnings_reports "
                "(ticker, period, published_on, content, sources, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (key, period, published_on, content, payload, now, now),
            )
            return int(cur.lastrowid)
        conn.execute(
            "UPDATE earnings_reports SET published_on=?, content=?, sources=?, updated_at=? "
            "WHERE id=?",
            (published_on, content, payload, now, row[0]),
        )
        return int(row[0])


def delete_earnings_report(ticker: str, period: str) -> bool:
    """Supprime une fiche. Renvoie True si une ligne existait."""
    with _conn() as conn:
        cur = conn.execute(
            "DELETE FROM earnings_reports WHERE ticker=? AND period=?",
            (ticker.upper(), period),
        )
        return cur.rowcount > 0


# --- Comptes officiels ESEF (#50) -------------------------------------------
# SQL confiné : `data/esef.py` valide les tickers et les statuts. Les deux
# tables sont **dérivées** (retéléchargeables) : jamais dans la sauvegarde
# utilisateur. L'écriture d'un dépôt et de ses faits est une transaction unique
# (suppression des anciens faits puis upsert du dépôt, tout ou rien).

_FILING_COLUMNS = (
    "file_id, ticker, isin, lei, company, published_at, title, url, "
    "period_end, status, error, fact_count, processed_at"
)


def _esef_filing_row(row: tuple) -> dict:
    return {
        "file_id": row[0],
        "ticker": row[1],
        "isin": row[2],
        "lei": row[3],
        "company": row[4],
        "published_at": row[5],
        "title": row[6],
        "url": row[7],
        "period_end": row[8],
        "status": row[9],
        "error": row[10],
        "fact_count": int(row[11]),
        "processed_at": row[12],
    }


def save_esef_filing(filing: dict, facts: list[dict]) -> int:
    """Écrit (ou remplace) un dépôt et ses faits en **une seule transaction**.

    Les faits du `file_id` sont remplacés intégralement : un dépôt en `error`
    retenté puis réussi ne laisse pas de faits partiels. Renvoie le nombre de
    faits insérés.
    """
    file_id = str(filing["file_id"])
    rows = [
        (
            file_id,
            str(fact["concept"]),
            fact.get("period_start"),
            str(fact["period_end"]),
            float(fact["value"]),
            str(fact.get("unit", "")),
            fact.get("decimals"),
        )
        for fact in facts
    ]
    with _conn() as conn:
        conn.execute("DELETE FROM esef_facts WHERE file_id=?", (file_id,))
        conn.execute(
            "INSERT INTO esef_filings "
            "(file_id, ticker, isin, lei, company, published_at, title, url, "
            "period_end, status, error, fact_count, processed_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(file_id) DO UPDATE SET "
            "ticker=excluded.ticker, isin=excluded.isin, lei=excluded.lei, "
            "company=excluded.company, published_at=excluded.published_at, "
            "title=excluded.title, url=excluded.url, period_end=excluded.period_end, "
            "status=excluded.status, error=excluded.error, "
            "fact_count=excluded.fact_count, processed_at=excluded.processed_at",
            (
                file_id,
                str(filing["ticker"]),
                filing.get("isin"),
                filing.get("lei"),
                filing.get("company"),
                filing.get("published_at"),
                filing.get("title"),
                filing.get("url"),
                filing.get("period_end"),
                str(filing["status"]),
                filing.get("error"),
                int(filing.get("fact_count", len(rows))),
                str(filing["processed_at"]),
            ),
        )
        if rows:
            conn.executemany(
                "INSERT INTO esef_facts "
                "(file_id, concept, period_start, period_end, value, unit, decimals) "
                "VALUES (?,?,?,?,?,?,?)",
                rows,
            )
    return len(rows)


def list_esef_filings(ticker: str | None = None) -> list[dict]:
    """Dépôts ESEF (filtrés par ticker si fourni), du plus récent au plus ancien."""
    sql = f"SELECT {_FILING_COLUMNS} FROM esef_filings"
    params: tuple[object, ...] = ()
    if ticker is not None:
        sql += " WHERE ticker=?"
        params = (ticker.upper(),)
    sql += " ORDER BY published_at DESC, file_id DESC"
    with _conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_esef_filing_row(row) for row in rows]


def list_esef_known_tickers() -> list[str]:
    """Tickers déjà présents dans `esef_filings` (option `--all-known`)."""
    with _conn() as conn:
        rows = conn.execute("SELECT DISTINCT ticker FROM esef_filings ORDER BY ticker").fetchall()
    return [str(row[0]) for row in rows]


# État de la dernière exécution du collecteur : donnée dérivée stockée dans la
# table `cache` (sans TTL), hors sauvegarde utilisateur comme les tables ESEF.
_ESEF_SYNC_STATE_TICKER = "__ESEF__"
_ESEF_SYNC_STATE_KIND = "sync_state"


def save_esef_sync_state(payload: dict) -> None:
    """Enregistre le résumé de dernière exécution ESEF (remplace le précédent)."""
    with _conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cache (ticker, kind, payload, fetched_at) VALUES (?,?,?,?)",
            (
                _ESEF_SYNC_STATE_TICKER,
                _ESEF_SYNC_STATE_KIND,
                pickle.dumps(payload),
                time.time(),
            ),
        )


def get_esef_sync_state() -> dict | None:
    """Dernier résumé d'exécution ESEF, ou None s'il n'a jamais été enregistré."""
    with _conn() as conn:
        row = conn.execute(
            "SELECT payload FROM cache WHERE ticker=? AND kind=?",
            (_ESEF_SYNC_STATE_TICKER, _ESEF_SYNC_STATE_KIND),
        ).fetchone()
    if row is None:
        return None
    try:
        payload = pickle.loads(row[0])
    except Exception:  # noqa: BLE001 — état dérivé illisible = absent
        return None
    return payload if isinstance(payload, dict) else None


def _esef_facts_dict(rows: list[tuple]) -> dict[tuple[str, str | None, str, str], float]:
    return {(str(r[0]), r[1], str(r[2]), str(r[3])): float(r[4]) for r in rows}


def esef_facts_latest(ticker: str) -> dict[tuple[str, str | None, str, str], float]:
    """Lecture « dernière version » : dépôt `ok` publié le plus récemment.

    Pour chaque `(concept, période, unité)`, retient la valeur du dépôt `ok` de
    ce ticker dont `published_at` est le plus grand (à égalité : dépôt traité le
    plus récemment, puis `file_id`).
    """
    sql = """
        WITH ranked AS (
            SELECT f.concept, f.period_start, f.period_end, f.unit, f.value,
                   ROW_NUMBER() OVER (
                       PARTITION BY f.concept, f.period_start, f.period_end, f.unit
                       ORDER BY l.published_at DESC, l.processed_at DESC, l.file_id DESC
                   ) AS rn
            FROM esef_facts f
            JOIN esef_filings l ON l.file_id = f.file_id
            WHERE l.ticker = ? AND l.status = 'ok'
        )
        SELECT concept, period_start, period_end, unit, value
        FROM ranked WHERE rn = 1
    """
    with _conn() as conn:
        rows = conn.execute(sql, (ticker.upper(),)).fetchall()
    return _esef_facts_dict(rows)


def esef_facts_as_reported(ticker: str) -> dict[tuple[str, str | None, str, str], float]:
    """Lecture « telle que publiée » : dépôt dont l'exercice est celui du fait.

    Ne garde que les faits du dépôt `ok` dont `period_end` (exercice du dépôt)
    égale la fin de période du fait — les comparatifs d'un rapport ultérieur ne
    remplacent donc pas la valeur publiée pour leur propre exercice.
    """
    sql = """
        WITH ranked AS (
            SELECT f.concept, f.period_start, f.period_end, f.unit, f.value,
                   ROW_NUMBER() OVER (
                       PARTITION BY f.concept, f.period_start, f.period_end, f.unit
                       ORDER BY l.published_at DESC, l.processed_at DESC, l.file_id DESC
                   ) AS rn
            FROM esef_facts f
            JOIN esef_filings l ON l.file_id = f.file_id
            WHERE l.ticker = ? AND l.status = 'ok' AND l.period_end = f.period_end
        )
        SELECT concept, period_start, period_end, unit, value
        FROM ranked WHERE rn = 1
    """
    with _conn() as conn:
        rows = conn.execute(sql, (ticker.upper(),)).fetchall()
    return _esef_facts_dict(rows)
