from datetime import UTC, datetime
from math import isfinite

_ROLES = {
    "TOP": (0, "Top"),
    "JUNGLE": (1, "Jungle"),
    "MIDDLE": (2, "Mid"),
    "BOTTOM": (3, "Bot"),
    "UTILITY": (4, "Support"),
}
_ROLE_ALIASES = {"MID": "MIDDLE", "BOT": "BOTTOM", "SUPPORT": "UTILITY"}
_COUNT_FIELDS = (
    "kills",
    "deaths",
    "assists",
    "gold",
    "damage",
    "vision",
    "wards_placed",
    "wards_killed",
    "total_minions_killed",
    "champ_level",
    "team",
    "summoner_1_id",
    "summoner_2_id",
    "keystone",
    "tree_2",
    "item_0",
    "item_1",
    "item_2",
    "item_3",
    "item_4",
    "item_5",
    "trinket",
)
_IMAGE_FIELDS = (
    "champ_img",
    "summoner_1_img",
    "summoner_2_img",
    "keystone_img",
    "tree_2_img",
    "item_0_img",
    "item_1_img",
    "item_2_img",
    "item_3_img",
    "item_4_img",
    "item_5_img",
    "trinket_img",
)


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) and number >= 0 else None


def _count(value):
    return int(_number(value) or 0)


def _text(value, default=""):
    if not isinstance(value, str):
        return default
    value = value.strip()
    return default if value.lower() in ("", "nan", "none", "null", "<na>") else value


def _boolean(value):
    if isinstance(value, str):
        value = value.strip().lower()
        if value in ("true", "1"):
            return True
        if value in ("false", "0"):
            return False
        return None
    number = _number(value)
    return bool(number) if number in (0, 1) else None


def match_result(match, main_player):
    if (
        _boolean(match.get("is_remake")) is True
        or _boolean(match.get("remake")) is True
        or _text(match.get("result")).lower() == "remake"
    ):
        return "remake"
    won = _boolean(main_player.get("win")) if main_player else None
    if won is None:
        won = _boolean(match.get("win"))
    if won is True:
        return "victory"
    if won is False:
        return "defeat"
    return "unknown"


def _played_at(match):
    for field in ("game_end_timestamp", "game_creation"):
        timestamp = _number(match.get(field))
        if not timestamp:
            continue
        seconds = timestamp / 1000 if timestamp >= 100_000_000_000 else timestamp
        try:
            played_at = datetime.fromtimestamp(seconds, UTC)
            return played_at.isoformat(timespec="seconds").replace("+00:00", "Z")
        except (ValueError, OverflowError, OSError):
            continue
    return ""


def _player_row(player, duration, maximum_damage):
    row = dict(player)
    for field in _COUNT_FIELDS:
        row[field] = _count(player.get(field))
    for field in _IMAGE_FIELDS:
        image = _text(player.get(field))
        row[field] = "" if image == "0" or image.endswith("/") else image
    row["name"] = _text(player.get("name")) or _text(player.get("player_name"))
    row["tag"] = _text(player.get("tag")) or _text(player.get("player_tag"))
    row["champ_name"] = _text(player.get("champ_name"), "Unknown champion")
    row["display_name"] = row["name"] or "Unknown player"
    row["riot_id"] = row["display_name"] + (f"#{row['tag']}" if row["tag"] else "")
    row["profile_player_name"] = (
        f"{row['name']}-{row['tag']}" if row["name"] and row["tag"] else ""
    )
    row["win"] = _boolean(player.get("win"))
    position = _text(player.get("position")).upper()
    row["position"] = _ROLE_ALIASES.get(position, position)
    row["role_label"] = _ROLES.get(row["position"], (5, "—"))[1]
    row["cs_per_min"] = (
        round(row["total_minions_killed"] * 60 / duration, 1) if duration else 0.0
    )
    row["kda"] = (
        round((row["kills"] + row["assists"]) / row["deaths"], 2)
        if row["deaths"]
        else None
    )
    row["kda_label"] = f"{row['kda']:.2f}:1" if row["kda"] is not None else "Perfect"
    row["damage_percent"] = (
        round(row["damage"] * 100 / maximum_damage, 1) if maximum_damage else 0.0
    )
    row["gold_label"] = f"{row['gold'] / 1000:.1f}k"
    row["kp"] = None
    return row


def _team_row(players, originals_by_row, team_id, color, result):
    roster = [player for player in players if player["team"] == team_id]
    complete = len(roster) == 5
    outcomes = {player["win"] for player in roster if player["win"] is not None}
    won = next(iter(outcomes)) if len(outcomes) == 1 else None

    if result == "remake":
        won = None
        result_label = "Remake"
    elif won is True:
        result_label = "Victory"
    elif won is False:
        result_label = "Defeat"
    else:
        result_label = "Unknown"

    team = {
        "id": team_id,
        "name": f"{color.capitalize()} team",
        "players": roster,
        "win": won,
        "result_label": result_label,
        "complete": complete,
    }
    for stat in ("kills", "deaths", "assists", "gold"):
        values_known = all(
            _number(originals_by_row[id(player)].get(stat)) is not None
            for player in roster
        )
        team[stat] = (
            sum(player[stat] for player in roster)
            if complete and values_known
            else None
        )

    if team["kills"] is not None:
        for player in roster:
            original = originals_by_row[id(player)]
            values_known = all(
                _number(original.get(stat)) is not None for stat in ("kills", "assists")
            )
            if values_known:
                participation = (
                    (player["kills"] + player["assists"]) * 100 / team["kills"]
                    if team["kills"]
                    else 0.0
                )
                player["kp"] = round(min(100, participation), 1)
    return team


def prepare_match_history(matches, queue_map):
    prepared = []
    for source in matches:
        match = dict(source)
        duration = _count(source.get("game_duration"))
        original_players = list(source.get("players") or [])
        main_player = source.get("main_player")
        main_puuid = _text(main_player.get("puuid")) if main_player else ""
        main_player_index = next(
            (
                index
                for index, player in enumerate(original_players)
                if player is main_player
                or (main_puuid and _text(player.get("puuid")) == main_puuid)
            ),
            None,
        )
        if main_player and main_player_index is None:
            main_player_index = len(original_players)
            original_players.append(main_player)

        maximum_damage = max(
            (_count(player.get("damage")) for player in original_players), default=0
        )
        players = [
            _player_row(player, duration, maximum_damage) for player in original_players
        ]
        match["main_player"] = (
            players[main_player_index] if main_player_index is not None else None
        )
        match["result"] = match_result(source, match["main_player"])
        match["result_label"] = match["result"].capitalize()
        match["win"] = {"victory": True, "defeat": False}.get(match["result"])
        match["game_duration"] = duration
        match["duration_label"] = (
            f"{duration // 60}m {duration % 60:02d}s" if duration else "—"
        )
        match["played_at"] = _played_at(source)
        match["queue_id"] = _count(source.get("queue_id"))
        match["queue_name"] = queue_map.get(
            match["queue_id"], queue_map.get(str(match["queue_id"]))
        ) or (f"Queue {match['queue_id']}" if match["queue_id"] else "Custom game")
        match["max_damage"] = maximum_damage

        originals_by_row = {
            id(row): original for row, original in zip(players, original_players)
        }
        players.sort(
            key=lambda player: (
                player["team"],
                _ROLES.get(player["position"], (5, ""))[0],
            )
        )
        match["players"] = players
        teams = []
        for team_id, color in ((100, "blue"), (200, "red")):
            team = _team_row(players, originals_by_row, team_id, color, match["result"])
            match[f"{color}_players"] = team["players"]
            match[f"{color}_win"] = team["win"]
            match[f"{color}_kills"] = team["kills"]
            match[f"{color}_gold"] = team["gold"]
            teams.append(team)
        match["teams"] = teams
        prepared.append(match)
    return prepared


def summarize_matches(matches):
    games = wins = losses = remakes = 0
    kills = deaths = assists = total_minions = total_duration = 0
    for match in matches:
        main_player = match.get("main_player")
        if not main_player:
            continue
        games += 1
        result = match_result(match, main_player)
        wins += result == "victory"
        losses += result == "defeat"
        remakes += result == "remake"
        kills += _count(main_player.get("kills"))
        deaths += _count(main_player.get("deaths"))
        assists += _count(main_player.get("assists"))
        match_duration = _number(match.get("game_duration"))
        match_minions = _number(main_player.get("total_minions_killed"))
        if match_duration and match_minions is not None:
            total_minions += match_minions
            total_duration += match_duration
    decided_games = wins + losses
    return {
        "games": games,
        "wins": wins,
        "losses": losses,
        "remakes": remakes,
        "win_rate": round(wins * 100 / decided_games, 1) if decided_games else 0.0,
        "avg_kills": round(kills / games, 1) if games else 0.0,
        "avg_deaths": round(deaths / games, 1) if games else 0.0,
        "avg_assists": round(assists / games, 1) if games else 0.0,
        "cs_per_min": (
            round(total_minions * 60 / total_duration, 1) if total_duration else 0.0
        ),
        "avg_kda": round((kills + assists) / deaths, 2) if deaths else None,
    }
