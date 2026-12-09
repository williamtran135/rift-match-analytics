import json
import math
import os
import re
import sqlite3
import time
from collections import Counter, defaultdict
from contextlib import closing
from functools import lru_cache
from math import isfinite

import requests

from .riot_api import (
    get_api_key,
    get_match_dto,
    get_match_ids,
    get_puuid,
    get_ranked_stats,
)
from .database import connect
from .league_data import RUNE_MAP, SPELL_MAP

DEFAULT_PATCH = "15.24.1"
MATCH_FIELDS = (
    "match_id",
    "game_duration",
    "game_creation",
    "game_start_timestamp",
    "game_end_timestamp",
    "queue_id",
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


def _split_riot_id(riot_id):
    value = (riot_id or "").strip()
    separator = "#" if "#" in value else "-"
    if separator not in value:
        raise ValueError("Use a Riot ID in the form Game Name#TAG.")
    game_name, tag_line = (part.strip() for part in value.rsplit(separator, 1))
    if not game_name or not tag_line:
        raise ValueError("Use a Riot ID in the form Game Name#TAG.")
    return game_name, tag_line


@lru_cache(maxsize=1)
def get_patch():
    try:
        response = requests.get(
            "https://ddragon.leagueoflegends.com/api/versions.json",
            timeout=15,
        )
        response.raise_for_status()
        return response.json()[0]
    except (requests.RequestException, IndexError, TypeError, ValueError):
        return os.environ.get("DD_PATCH", DEFAULT_PATCH)


def _asset_url(patch, asset_type, asset_id):
    if not asset_id or str(asset_id) == "0":
        return ""
    return (
        "https://ddragon.leagueoflegends.com/cdn/"
        f"{patch}/img/{asset_type}/{asset_id}.png"
    )


def _patch_from_match(match_dto, fallback=None):
    version = match_dto.get("info", {}).get("gameVersion")
    match = re.match(r"^(\d+)\.(\d+)\.", version or "")
    return f"{match[1]}.{match[2]}.1" if match else fallback or get_patch()


def _cached_puuid(riot_id):
    game_name, tag_line = _split_riot_id(riot_id)
    try:
        with closing(connect()) as connection:
            row = connection.execute(
                "SELECT puuid FROM players "
                "WHERE name = ? COLLATE NOCASE AND tag = ? COLLATE NOCASE",
                (game_name, tag_line),
            ).fetchone()
    except sqlite3.Error:
        return None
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


def _match_from_dto(match_id, match_dto):
    info = match_dto["info"]
    return {
        "match_id": match_id,
        "game_duration": info["gameDuration"],
        "game_creation": info["gameCreation"],
        "game_start_timestamp": info.get(
            "gameStartTimestamp",
            info["gameCreation"],
        ),
        "game_end_timestamp": info["gameEndTimestamp"],
        "queue_id": info["queueId"],
    }


def _rune_images(participant):
    styles = participant.get("perks", {}).get("styles", [])
    keystone = (
        str(styles[0]["selections"][0]["perk"])
        if styles and styles[0].get("selections")
        else None
    )
    secondary = str(styles[1]["style"]) if len(styles) > 1 else None
    base = "https://ddragon.leagueoflegends.com/cdn/img/"
    return (
        keystone,
        secondary,
        base + RUNE_MAP[keystone] if keystone in RUNE_MAP else "",
        base + RUNE_MAP[secondary] if secondary in RUNE_MAP else "",
    )


def _player_match_from_dto(participant, match_id, patch):
    keystone, secondary, keystone_image, secondary_image = _rune_images(participant)
    spell_base = f"https://ddragon.leagueoflegends.com/cdn/{patch}/img/spell/"
    spell_1 = str(participant.get("summoner1Id") or "")
    spell_2 = str(participant.get("summoner2Id") or "")
    item_ids = [int(participant.get(f"item{slot}") or 0) for slot in range(7)]
    kills = int(participant.get("kills") or 0)
    assists = int(participant.get("assists") or 0)
    deaths = int(participant.get("deaths") or 0)

    row = {
        "puuid": participant["puuid"],
        "match_id": match_id,
        "champ_name": participant.get("championName") or "Unknown",
        "champ_img": _asset_url(
            patch,
            "champion",
            participant.get("championName"),
        ),
        "win": int(bool(participant.get("win"))),
        "kills": kills,
        "assists": assists,
        "deaths": deaths,
        "gold": int(participant.get("goldEarned") or 0),
        "damage": int(participant.get("totalDamageDealtToChampions") or 0),
        "vision": int(participant.get("visionScore") or 0),
        "wards_placed": int(participant.get("wardsPlaced") or 0),
        "wards_killed": int(participant.get("wardsKilled") or 0),
        "team": int(participant.get("teamId") or 0),
        "position": participant.get("teamPosition")
        or participant.get("individualPosition")
        or "",
        "summoner_1_id": int(spell_1) if spell_1 else None,
        "summoner_2_id": int(spell_2) if spell_2 else None,
        "summoner_1_img": spell_base + SPELL_MAP.get(spell_1, ""),
        "summoner_2_img": spell_base + SPELL_MAP.get(spell_2, ""),
        "keystone": int(keystone) if keystone else None,
        "tree_2": int(secondary) if secondary else None,
        "keystone_img": keystone_image,
        "tree_2_img": secondary_image,
        "trinket": item_ids[6],
        "trinket_img": _asset_url(patch, "item", item_ids[6]),
        "total_minions_killed": int(participant.get("totalMinionsKilled") or 0)
        + int(participant.get("neutralMinionsKilled") or 0),
        "champ_level": int(participant.get("champLevel") or 0),
        "kda": round((kills + assists) / deaths, 2) if deaths else None,
    }
    for slot, item_id in enumerate(item_ids[:6]):
        row[f"item_{slot}"] = item_id
        row[f"item_{slot}_img"] = _asset_url(patch, "item", item_id)
    return row


def fetch_recent_games(riot_id, start_time=None, start=0, count=20):
    game_name, tag_line = _split_riot_id(riot_id)
    api_key = get_api_key()
    if not api_key:
        raise RuntimeError("API_KEY is required to fetch Riot match data")

    puuid = _cached_puuid(riot_id) or get_puuid(game_name, tag_line, api_key)
    match_ids = get_match_ids(
        puuid,
        api_key,
        start_time=start_time,
        start=start,
        count=count,
    )
    players = {}
    matches = []
    player_matches = []
    fallback_patch = None

    for match_id in match_ids:
        match_dto = get_match_dto(match_id, api_key)
        match = _match_from_dto(match_id, match_dto)
        matches.append(match)
        patch = _patch_from_match(match_dto, fallback_patch)
        fallback_patch = fallback_patch or patch

        for participant in match_dto["info"]["participants"]:
            player = {
                "puuid": participant["puuid"],
                "name": participant.get("riotIdGameName")
                or participant.get("summonerName")
                or "Unknown",
                "tag": participant.get("riotIdTagline") or "",
                "level": None,
                "name_updated_at": match["game_end_timestamp"],
            }
            previous = players.get(player["puuid"])
            if (
                previous is None
                or player["name_updated_at"] > previous["name_updated_at"]
            ):
                players[player["puuid"]] = player
            player_matches.append(_player_match_from_dto(participant, match_id, patch))

    return {
        "players": list(players.values()),
        "matches": matches,
        "player_matches": player_matches,
    }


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
            data.get("matches", []),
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
        game_name, tag_line = _split_riot_id(riot_id_or_puuid)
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
            win=bool(row["win"]),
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


def _rank_summary(entries):
    ranked = [
        entry
        for entry in entries
        if isinstance(entry, dict)
        and entry.get("queueType") in {"RANKED_SOLO_5x5", "RANKED_FLEX_SR"}
    ]
    ranked.sort(key=lambda entry: entry.get("queueType") != "RANKED_SOLO_5x5")
    if not ranked:
        return {"label": "Unranked", "tier": None, "record": None}

    entry = ranked[0]
    tier = str(entry.get("tier") or "").upper()
    division = str(entry.get("rank") or "").upper()
    lp = max(int(entry.get("leaguePoints") or 0), 0)
    wins = max(int(entry.get("wins") or 0), 0)
    losses = max(int(entry.get("losses") or 0), 0)
    rank = " ".join(part for part in (tier.title(), division) if part)
    games = wins + losses
    win_rate = round(wins * 100 / games) if games else 0
    return {
        "label": f"{rank} · {lp} LP" if rank else "Unranked",
        "tier": tier or None,
        "record": f"{wins}W {losses}L · {win_rate}%",
    }


def get_player_rank(puuid, platform="na1", max_age_seconds=300):
    if not puuid:
        return _rank_summary([])

    now = int(time.time())
    cached_entries = None
    with closing(connect()) as connection:
        row = connection.execute(
            "SELECT entries_json, updated_at FROM rank_cache "
            "WHERE platform = ? AND puuid = ?",
            (platform, puuid),
        ).fetchone()
    if row:
        try:
            cached_entries = json.loads(row["entries_json"])
        except (TypeError, ValueError):
            cached_entries = None
        if cached_entries is not None and now - row["updated_at"] < max_age_seconds:
            return _rank_summary(cached_entries)

    api_key = get_api_key()
    if not api_key:
        return _rank_summary(cached_entries or [])
    try:
        entries = get_ranked_stats(puuid, api_key, platform)
    except RuntimeError:
        if cached_entries is not None:
            return _rank_summary(cached_entries)
        raise
    if not isinstance(entries, list):
        entries = []
    with closing(connect()) as connection, connection:
        connection.execute(
            """
            INSERT INTO rank_cache (platform, puuid, entries_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(platform, puuid) DO UPDATE SET
                entries_json = excluded.entries_json,
                updated_at = excluded.updated_at
            """,
            (platform, puuid, json.dumps(entries), now),
        )
    return _rank_summary(entries)


def _number(value, default=0.0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if isfinite(number) else default


def _text(value, default="Unknown"):
    if value is None:
        return default
    if isinstance(value, float) and math.isnan(value):
        return default
    value = str(value).strip()
    return value or default


def _rate(numerator, denominator):
    return round(numerator * 100 / denominator, 1) if denominator else 0.0


def _kda(kills, assists, deaths):
    return round((kills + assists) / deaths, 2) if deaths else None


def _empty_champion_stats():
    return {
        "champ_name": "Unknown",
        "champ_img": "",
        "games": 0,
        "wins": 0,
        "kills": 0.0,
        "assists": 0.0,
        "deaths": 0.0,
    }


def _champion_rows(groups, limit=5):
    rows = []
    for champion in groups.values():
        games = champion["games"]
        rows.append(
            {
                "champ_name": champion["champ_name"],
                "champ_img": champion["champ_img"],
                "games": games,
                "win_rate": _rate(champion["wins"], games),
                "kda": _kda(
                    champion["kills"],
                    champion["assists"],
                    champion["deaths"],
                ),
            }
        )
    return sorted(
        rows,
        key=lambda row: (-row["games"], row["champ_name"]),
    )[:limit]


def build_dashboard_stats(matches, limit=5):
    champions = defaultdict(_empty_champion_stats)
    allies = defaultdict(_empty_champion_stats)
    enemies = defaultdict(_empty_champion_stats)
    roles = Counter()
    games = wins = ally_appearances = enemy_appearances = 0
    kills = assists = deaths = minions = duration = damage = vision = 0.0
    latest_game_end = 0.0

    for match in matches:
        main_player = match.get("main_player")
        if not main_player:
            continue
        games += 1
        won = bool(match.get("win"))
        wins += int(won)
        match_duration = _number(match.get("game_duration"))
        duration += match_duration
        latest_game_end = max(
            latest_game_end,
            _number(match.get("game_end_timestamp")),
        )

        main_kills = _number(main_player.get("kills"))
        main_assists = _number(main_player.get("assists"))
        main_deaths = _number(main_player.get("deaths"))
        kills += main_kills
        assists += main_assists
        deaths += main_deaths
        minions += _number(main_player.get("total_minions_killed"))
        damage += _number(main_player.get("damage"))
        vision += _number(main_player.get("vision"))

        position = _text(main_player.get("position"), "")
        if position:
            roles[position] += 1

        champion_name = _text(main_player.get("champ_name"))
        champion = champions[champion_name]
        champion.update(
            champ_name=champion_name,
            champ_img=_text(main_player.get("champ_img"), ""),
        )
        champion["games"] += 1
        champion["wins"] += int(won)
        champion["kills"] += main_kills
        champion["assists"] += main_assists
        champion["deaths"] += main_deaths

        main_puuid = main_player.get("puuid")
        main_team = _number(main_player.get("team"))
        for participant in match.get("players", []):
            if participant.get("puuid") == main_puuid:
                continue
            participant_champion = _text(participant.get("champ_name"))
            is_ally = _number(participant.get("team")) == main_team
            group = allies if is_ally else enemies
            row = group[participant_champion]
            row.update(
                champ_name=participant_champion,
                champ_img=_text(participant.get("champ_img"), ""),
            )
            row["games"] += 1
            row["wins"] += int(won)
            if is_ally:
                ally_appearances += 1
            else:
                enemy_appearances += 1

    champion_rows = _champion_rows(champions, limit)
    return {
        "games": games,
        "wins": wins,
        "losses": games - wins,
        "win_rate": _rate(wins, games),
        "champion_count": len(champions),
        "ally_appearances": ally_appearances,
        "enemy_appearances": enemy_appearances,
        "avg_kda": _kda(kills, assists, deaths),
        "cs_per_min": round(minions * 60 / duration, 1) if duration else 0.0,
        "avg_damage": round(damage / games) if games else 0,
        "avg_vision": round(vision / games, 1) if games else 0.0,
        "primary_role": roles.most_common(1)[0][0] if roles else "—",
        "latest_game_end": int(latest_game_end) if latest_game_end else None,
        "champions": champion_rows,
        "allies": _champion_rows(allies, limit),
        "enemies": _champion_rows(enemies, limit),
        "top_champion": champion_rows[0] if champion_rows else None,
    }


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
