import time
from contextlib import closing

from .database import connect
from .identity import parse_riot_id

MATCH_FIELDS = (
    "match_id",
    "game_duration",
    "game_creation",
    "game_start_timestamp",
    "game_end_timestamp",
    "queue_id",
    "is_remake",
)
PLAYER_MATCH_FIELDS = (
    "puuid",
    "match_id",
    "champ_name",
    "champ_img",
    "win",
    "kills",
    "assists",
    "deaths",
    "gold",
    "damage",
    "vision",
    "wards_placed",
    "wards_killed",
    "team",
    "position",
    "summoner_1_id",
    "summoner_2_id",
    "summoner_1_img",
    "summoner_2_img",
    "keystone",
    "tree_2",
    "keystone_img",
    "tree_2_img",
    "item_0",
    "item_1",
    "item_2",
    "item_3",
    "item_4",
    "item_5",
    "item_0_img",
    "item_1_img",
    "item_2_img",
    "item_3_img",
    "item_4_img",
    "item_5_img",
    "trinket",
    "trinket_img",
    "total_minions_killed",
    "champ_level",
    "kda",
)


def cached_puuid(riot_id):
    game_name, tag_line = parse_riot_id(riot_id)
    with closing(connect()) as connection:
        row = connection.execute(
            "SELECT puuid FROM players "
            "WHERE name = ? COLLATE NOCASE AND tag = ? COLLATE NOCASE",
            (game_name, tag_line),
        ).fetchone()
    return row["puuid"] if row else None


def get_cached_player_name(puuid):
    with closing(connect()) as connection:
        row = connection.execute(
            "SELECT name, tag FROM players WHERE puuid = ?",
            (puuid,),
        ).fetchone()
    return (row["name"], row["tag"]) if row else None


def update_cached_player_name(puuid, game_name, tag_line, level=None):
    values = (puuid, game_name, tag_line)
    if not all(isinstance(value, str) and value.strip() for value in values):
        raise ValueError("Invalid Riot account")
    with closing(connect()) as connection, connection:
        connection.execute(
            """
            INSERT INTO players (puuid, name, tag, level, name_updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(puuid) DO UPDATE SET
                name = excluded.name,
                tag = excluded.tag,
                level = COALESCE(excluded.level, players.level),
                name_updated_at = excluded.name_updated_at
            """,
            (puuid, game_name, tag_line, level, int(time.time() * 1000)),
        )


def _upsert_players(connection, players):
    connection.executemany(
        """
        INSERT INTO players (puuid, name, tag, level, name_updated_at)
        VALUES (:puuid, :name, :tag, :level, :name_updated_at)
        ON CONFLICT(puuid) DO UPDATE SET
            name = CASE
                WHEN excluded.name_updated_at >= players.name_updated_at
                THEN excluded.name ELSE players.name
            END,
            tag = CASE
                WHEN excluded.name_updated_at >= players.name_updated_at
                THEN excluded.tag ELSE players.tag
            END,
            level = COALESCE(excluded.level, players.level),
            name_updated_at = MAX(
                players.name_updated_at,
                excluded.name_updated_at
            )
        """,
        players,
    )


def _upsert_rows(connection, table, fields, rows, conflict_fields):
    if not rows:
        return
    columns = ", ".join(fields)
    placeholders = ", ".join(f":{field}" for field in fields)
    updates = ", ".join(
        f"{field} = excluded.{field}"
        for field in fields
        if field not in conflict_fields
    )
    conflict = ", ".join(conflict_fields)
    connection.executemany(
        f"INSERT INTO {table} ({columns}) VALUES ({placeholders}) "
        f"ON CONFLICT({conflict}) DO UPDATE SET {updates}",
        rows,
    )


def save_to_db(data, riot_id_or_puuid):
    with closing(connect()) as connection, connection:
        _upsert_players(connection, data.get("players", []))
        _upsert_rows(
            connection,
            "matches",
            MATCH_FIELDS,
            [{"is_remake": False, **match} for match in data.get("matches", [])],
            ("match_id",),
        )
        _upsert_rows(
            connection,
            "player_matches",
            PLAYER_MATCH_FIELDS,
            data.get("player_matches", []),
            ("puuid", "match_id"),
        )
    return load_from_db(riot_id_or_puuid)


def _resolve_puuid(connection, riot_id_or_puuid):
    if not riot_id_or_puuid:
        return None
    try:
        game_name, tag_line = parse_riot_id(riot_id_or_puuid)
    except ValueError:
        return riot_id_or_puuid
    row = connection.execute(
        "SELECT puuid FROM players "
        "WHERE name = ? COLLATE NOCASE AND tag = ? COLLATE NOCASE",
        (game_name, tag_line),
    ).fetchone()
    return row["puuid"] if row else None


def load_from_db(riot_id_or_puuid):
    with closing(connect()) as connection:
        puuid = _resolve_puuid(connection, riot_id_or_puuid)
        if not puuid:
            return {"matches": []}
        rows = connection.execute(
            """
            SELECT
                pm.*,
                m.game_duration,
                m.game_creation,
                m.game_start_timestamp,
                m.game_end_timestamp,
                m.queue_id,
                m.is_remake,
                p.name AS player_name,
                p.tag AS player_tag,
                p.level AS player_level
            FROM player_matches AS pm
            JOIN matches AS m USING (match_id)
            JOIN players AS p USING (puuid)
            WHERE pm.match_id IN (
                SELECT match_id
                FROM player_matches
                WHERE puuid = ?
            )
            ORDER BY m.game_creation DESC, pm.team, pm.puuid
            """,
            (puuid,),
        ).fetchall()

    grouped = {}
    for source in rows:
        row = dict(source)
        match_id = row["match_id"]
        match = grouped.setdefault(
            match_id,
            {
                "match_id": match_id,
                "game_duration": row["game_duration"],
                "game_creation": row["game_creation"],
                "game_start_timestamp": row["game_start_timestamp"],
                "game_end_timestamp": row["game_end_timestamp"],
                "queue_id": row["queue_id"],
                "is_remake": bool(row["is_remake"]),
                "players": [],
                "main_player": None,
            },
        )
        player = {
            field: row.get(field)
            for field in PLAYER_MATCH_FIELDS
            if field not in {"match_id"}
        }
        player.update(
            name=row["player_name"],
            tag=row["player_tag"],
            level=row["player_level"],
            win=bool(row["win"]) if row["win"] is not None else None,
        )
        match["players"].append(player)
        if row["puuid"] == puuid:
            match["main_player"] = player

    matches = list(grouped.values())
    for match in matches:
        blue = [player for player in match["players"] if player["team"] == 100]
        red = [player for player in match["players"] if player["team"] == 200]
        main_player = match["main_player"]
        match.update(
            blue_players=blue,
            red_players=red,
            blue_kills=sum(player["kills"] for player in blue),
            red_kills=sum(player["kills"] for player in red),
            blue_gold=sum(player["gold"] for player in blue),
            red_gold=sum(player["gold"] for player in red),
            win=main_player["win"] if main_player else None,
            blue_win=any(player["win"] for player in blue),
            red_win=any(player["win"] for player in red),
        )
    return {"matches": matches}


def get_latest_game_time(riot_id_or_puuid=None):
    with closing(connect()) as connection:
        if riot_id_or_puuid:
            puuid = _resolve_puuid(connection, riot_id_or_puuid)
            row = connection.execute(
                """
                SELECT m.game_creation
                FROM matches AS m
                JOIN player_matches AS pm USING (match_id)
                WHERE pm.puuid = ?
                ORDER BY m.game_creation DESC
                LIMIT 1
                """,
                (puuid,),
            ).fetchone()
        else:
            row = connection.execute(
                "SELECT game_creation FROM matches ORDER BY game_creation DESC LIMIT 1"
            ).fetchone()
    return row["game_creation"] if row else None
