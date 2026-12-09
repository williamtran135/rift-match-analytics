import math
from collections import Counter, defaultdict
from math import isfinite

from .match_history import match_result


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
        "decided": 0,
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
                "win_rate": _rate(champion["wins"], champion["decided"]),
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
    games = wins = losses = ally_appearances = enemy_appearances = 0
    kills = assists = deaths = minions = duration = damage = vision = 0.0
    latest_game_end = 0.0

    for match in matches:
        main_player = match.get("main_player")
        if not main_player:
            continue
        games += 1
        result = match_result(match, main_player)
        won = result == "victory"
        decided = result in {"victory", "defeat"}
        losses += int(result == "defeat")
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
        champion["decided"] += int(decided)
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
            row["decided"] += int(decided)
            if is_ally:
                ally_appearances += 1
            else:
                enemy_appearances += 1

    champion_rows = _champion_rows(champions, limit)
    return {
        "games": games,
        "wins": wins,
        "losses": losses,
        "win_rate": _rate(wins, wins + losses),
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
