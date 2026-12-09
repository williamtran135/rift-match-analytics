import os
import re
from functools import lru_cache

import requests

from .identity import parse_riot_id
from .league_data import RUNE_MAP, SPELL_MAP
from .repository import cached_puuid
from .riot_api import get_api_key, get_match_dto, get_match_ids, get_puuid

DEFAULT_PATCH = "15.24.1"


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
        "is_remake": any(
            p.get("gameEndedInEarlySurrender") is True for p in info["participants"]
        ),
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
        "win": participant.get("win"),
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
    game_name, tag_line = parse_riot_id(riot_id)
    api_key = get_api_key()
    if not api_key:
        raise RuntimeError("RIOT_API_KEY is required to fetch Riot match data")

    puuid = cached_puuid(riot_id) or get_puuid(game_name, tag_line, api_key)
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
