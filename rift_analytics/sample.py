from flask import Blueprint, abort, redirect, render_template, request, url_for

from . import database
from .analytics import build_dashboard_stats
from .identity import parse_riot_id
from .league_data import QUEUE_MAP
from .match_history import prepare_match_history, summarize_matches
from .repository import (
    PLAYER_MATCH_FIELDS,
    get_cached_player_name,
    load_from_db,
    save_to_db,
)

sample = Blueprint("sample", __name__, url_prefix="/demo")
ROSTER = (
    ("Northstar", "Ahri"),
    ("Kestrel", "Vi"),
    ("Beacon", "Garen"),
    ("Glasswing", "Jinx"),
    ("Vesper", "Leona"),
    ("Lantern", "Lux"),
    ("Cobalt", "Ekko"),
    ("Cirrus", "Shen"),
    ("Copper", "Ashe"),
    ("Orbit", "Braum"),
)
ROLES = ("MIDDLE", "JUNGLE", "TOP", "BOTTOM", "UTILITY")
FEATURED = "Northstar#DEMO"
GAMES = (
    (420, True, "Ahri"),
    (440, False, "Lux"),
    (420, True, "Ahri"),
    (400, True, "Orianna"),
)


def _records():
    players = [
        {
            "puuid": f"sample_{i}",
            "name": name,
            "tag": "DEMO",
            "level": 100 + i,
            "name_updated_at": 0,
        }
        for i, (name, _) in enumerate(ROSTER)
    ]
    matches, rows = [], []
    for game, (queue, blue_win, featured_champion) in enumerate(GAMES):
        start = 1764504000000 + game * 86400000
        duration = 1580 + game * 144
        match_id = f"DEMO_{game + 1}"
        matches.append(
            {
                "match_id": match_id,
                "queue_id": queue,
                "game_duration": duration,
                "game_creation": start,
                "game_start_timestamp": start,
                "game_end_timestamp": start + duration * 1000,
            }
        )
        for i, (_, champion) in enumerate(ROSTER):
            champ = featured_champion if i == 0 else champion
            row = dict.fromkeys(PLAYER_MATCH_FIELDS)
            row.update(
                puuid=players[i]["puuid"],
                match_id=match_id,
                champ_name=champ,
                champ_img=f"/static/sample/champion/{champ}.png",
                win=(i < 5) == blue_win,
                kills=2 + (i + game) % 8,
                deaths=1 + (2 * i + game) % 6,
                assists=3 + (i + 2 * game) % 11,
                gold=9100 + i * 350 + game * 420,
                damage=13700 + i * 900 + game * 1300,
                vision=12 + i * 3,
                wards_placed=5 + i,
                wards_killed=i % 4,
                team=100 if i < 5 else 200,
                position=ROLES[i % 5],
                total_minions_killed=35 if i % 5 == 4 else 142 + i * 4 + game * 12,
                champ_level=14 + game,
                summoner_1_id=4,
                summoner_2_id=12,
                summoner_1_img="/static/sample/spell/SummonerFlash.png",
                summoner_2_img="/static/sample/spell/SummonerTeleport.png",
                keystone=8005,
                tree_2=8200,
                keystone_img="/static/sample/rune/precision.png",
                tree_2_img="/static/sample/rune/sorcery.png",
                trinket=3340,
                trinket_img="/static/sample/item/3340.png",
            )
            for slot, item in enumerate(
                (1056, 3020, 3157) if i % 5 == 0 else (1054, 1001, 1028)
            ):
                row[f"item_{slot}"] = item
                row[f"item_{slot}_img"] = f"/static/sample/item/{item}.png"
            rows.append(row)
    return {"players": players, "matches": matches, "player_matches": rows}


def _history():
    try:
        name, tag = parse_riot_id(request.args.get("player_name", FEATURED))
    except ValueError:
        abort(404)
    names = {name.casefold(): name for name, _ in ROSTER}
    if name.casefold() not in names or tag.upper() != "DEMO":
        abort(404)
    identifier = f"{names[name.casefold()]}#DEMO"
    with database.use_database(database.DATABASE_PATH.with_suffix(".sample.db")):
        database.init_db()
        if not get_cached_player_name("sample_0"):
            save_to_db(_records(), FEATURED)
        return identifier, load_from_db(identifier)["matches"]


@sample.get("")
@sample.get("/dashboard")
def dashboard():
    name, history = _history()
    return render_template(
        "dashboard.html",
        player_name=name,
        player_display_name=name,
        player_level=history[0]["main_player"]["level"],
        player_rank="Sample profile",
        dashboard_stats=build_dashboard_stats(history),
    )


@sample.get("/matches")
def matches():
    name, history = _history()
    prepared = prepare_match_history(history, QUEUE_MAP)
    return render_template(
        "match_history.html",
        player_name=name,
        player_display_name=name,
        matches=prepared,
        queue_map=QUEUE_MAP,
        has_player=True,
        has_more=False,
        history_stats=summarize_matches(prepared),
    )


@sample.get("/players/<puuid>")
def player_matches_by_puuid(puuid):
    identifiers = {f"sample_{i}": name for i, (name, _) in enumerate(ROSTER)}
    if puuid not in identifiers:
        abort(404)
    return redirect(url_for("sample.matches", player_name=f"{identifiers[puuid]}#DEMO"))
