import os
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path

DATABASE_PATH = Path(
    os.environ.get(
        "DATABASE_PATH", Path(__file__).resolve().parents[1] / "instance" / "matches.db"
    )
)
_database_override = ContextVar("database_override", default=None)


@contextmanager
def use_database(path):
    token = _database_override.set(path)
    try:
        yield
    finally:
        _database_override.reset(token)


def connect():
    connection = sqlite3.connect(_database_override.get() or DATABASE_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _add_missing_columns(connection, table, columns):
    existing = {
        row["name"] for row in connection.execute(f"PRAGMA table_info({table})")
    }
    for name, definition in columns.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def init_db():
    (_database_override.get() or DATABASE_PATH).parent.mkdir(
        parents=True, exist_ok=True
    )
    with closing(connect()) as connection, connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS players (
                puuid TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                tag TEXT NOT NULL,
                level INTEGER,
                name_updated_at INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS matches (
                match_id TEXT PRIMARY KEY,
                game_duration INTEGER NOT NULL,
                game_creation INTEGER NOT NULL,
                game_start_timestamp INTEGER NOT NULL,
                game_end_timestamp INTEGER NOT NULL,
                queue_id INTEGER NOT NULL,
                is_remake INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS player_matches (
                puuid TEXT NOT NULL REFERENCES players(puuid) ON DELETE CASCADE,
                match_id TEXT NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
                champ_name TEXT NOT NULL,
                champ_img TEXT,
                win INTEGER,
                kills INTEGER NOT NULL,
                assists INTEGER NOT NULL,
                deaths INTEGER NOT NULL,
                gold INTEGER NOT NULL,
                damage INTEGER NOT NULL,
                vision INTEGER NOT NULL,
                wards_placed INTEGER NOT NULL,
                wards_killed INTEGER NOT NULL,
                team INTEGER NOT NULL,
                position TEXT,
                summoner_1_id INTEGER,
                summoner_2_id INTEGER,
                summoner_1_img TEXT,
                summoner_2_img TEXT,
                keystone INTEGER,
                tree_2 INTEGER,
                keystone_img TEXT,
                tree_2_img TEXT,
                item_0 INTEGER,
                item_1 INTEGER,
                item_2 INTEGER,
                item_3 INTEGER,
                item_4 INTEGER,
                item_5 INTEGER,
                item_0_img TEXT,
                item_1_img TEXT,
                item_2_img TEXT,
                item_3_img TEXT,
                item_4_img TEXT,
                item_5_img TEXT,
                trinket INTEGER,
                trinket_img TEXT,
                total_minions_killed INTEGER NOT NULL,
                champ_level INTEGER NOT NULL,
                kda REAL,
                PRIMARY KEY (puuid, match_id)
            );

            CREATE TABLE IF NOT EXISTS rank_cache (
                platform TEXT NOT NULL,
                puuid TEXT NOT NULL,
                entries_json TEXT NOT NULL,
                updated_at INTEGER NOT NULL,
                PRIMARY KEY (platform, puuid)
            );

            CREATE INDEX IF NOT EXISTS idx_players_riot_id
                ON players(name COLLATE NOCASE, tag COLLATE NOCASE);
            CREATE INDEX IF NOT EXISTS idx_matches_creation
                ON matches(game_creation DESC);
            CREATE INDEX IF NOT EXISTS idx_player_matches_match
                ON player_matches(match_id, team);
            """)
        _add_missing_columns(
            connection,
            "players",
            {"name_updated_at": "INTEGER NOT NULL DEFAULT 0"},
        )
        _add_missing_columns(
            connection,
            "matches",
            {"game_start_timestamp": "INTEGER"},
        )
        connection.execute(
            "UPDATE matches SET game_start_timestamp = game_creation "
            "WHERE game_start_timestamp IS NULL"
        )
        _add_missing_columns(connection, "player_matches", {"position": "TEXT"})
        _add_missing_columns(
            connection, "matches", {"is_remake": "INTEGER NOT NULL DEFAULT 0"}
        )


def reset_db():
    init_db()
    with closing(connect()) as connection, connection:
        for table in ("rank_cache", "player_matches", "matches", "players"):
            connection.execute(f"DELETE FROM {table}")
