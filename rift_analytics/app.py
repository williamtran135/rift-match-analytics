import re
import sqlite3
from datetime import UTC, datetime
from math import isfinite

from flask import Flask, abort, redirect, render_template, request, url_for

from .analytics import build_dashboard_stats
from .database import init_db
from .identity import parse_riot_id
from .ingestion import fetch_recent_games, get_patch
from .league_data import QUEUE_MAP
from .match_history import prepare_match_history, summarize_matches
from .ranking import get_player_rank
from .repository import (
    get_cached_player_name,
    get_latest_game_time,
    load_from_db,
    save_to_db,
    update_cached_player_name,
)
from .riot_api import get_account, get_account_by_puuid, get_api_key, get_player_info
from .sample import sample

PAGE_SIZE = 20
MAX_HISTORY = 100
RANK_TIERS = frozenset(
    {
        "IRON",
        "BRONZE",
        "SILVER",
        "GOLD",
        "PLATINUM",
        "EMERALD",
        "DIAMOND",
        "MASTER",
        "GRANDMASTER",
        "CHALLENGER",
    }
)


class AnalyticsApp(Flask):
    def get_send_file_max_age(self, filename):
        if filename and filename.replace("\\", "/").startswith("rank_icons/"):
            return 30 * 24 * 60 * 60
        return super().get_send_file_max_age(filename)


app = AnalyticsApp(__name__)
app.register_blueprint(sample)


@app.context_processor
def navigation():
    in_sample = request.blueprint == "sample"

    def profile_url(endpoint, **values):
        return url_for(f"sample.{endpoint}" if in_sample else endpoint, **values)

    return {
        "profile_url": profile_url,
        "in_sample": in_sample,
        "live_enabled": bool(get_api_key()),
    }


@app.get("/healthz")
def health():
    return {"status": "ok"}


def _canonical_riot_id(riot_id):
    game_name, tag_line = parse_riot_id(riot_id)
    return f"{game_name}#{tag_line}"


def _refresh_error_code(error):
    if isinstance(error, ValueError):
        return "invalid_player"
    status_code = getattr(error, "status_code", None)
    if status_code is None:
        match = re.search(r"\b(?:401|403|404|429)\b", str(error))
        status_code = int(match.group()) if match else None
    return {
        401: "invalid_key",
        403: "invalid_key",
        404: "player_not_found",
        429: "rate_limited",
    }.get(status_code, "request_failed")


def _platform_from_matches(matches):
    if not matches:
        return "na1"
    match_id = matches[0].get("match_id", "")
    return match_id.partition("_")[0].lower() or "na1"


def _load_identity(game_name, tag_line, cached_player=None, platform="na1"):
    identity = {
        "game_name": cached_player.get("name") if cached_player else game_name,
        "tag_line": cached_player.get("tag") if cached_player else tag_line,
        "puuid": cached_player.get("puuid") if cached_player else None,
        "player_level": cached_player.get("level") if cached_player else None,
        "profile_icon_url": None,
        "profile_error": None,
    }
    api_key = get_api_key()
    if not api_key:
        identity["profile_error"] = "request_failed"
        return identity

    try:
        if not identity["puuid"]:
            account = get_account(game_name, tag_line, api_key)
            identity.update(
                game_name=account.get("gameName") or game_name,
                tag_line=account.get("tagLine") or tag_line,
                puuid=account["puuid"],
            )
        player_info = get_player_info(identity["puuid"], api_key, platform)
        identity["player_level"] = player_info.get("summonerLevel")
        update_cached_player_name(
            identity["puuid"],
            identity["game_name"],
            identity["tag_line"],
            identity["player_level"],
        )
        profile_icon_id = player_info.get("profileIconId")
        if profile_icon_id is not None:
            identity["profile_icon_url"] = (
                "https://ddragon.leagueoflegends.com/cdn/"
                f"{get_patch()}/img/profileicon/{profile_icon_id}.png"
            )
    except (RuntimeError, KeyError, TypeError, ValueError, sqlite3.Error) as error:
        identity["profile_error"] = _refresh_error_code(error)
    return identity


def _load_player_profile(identity, platform):
    try:
        rank = get_player_rank(identity.get("puuid"), platform)
    except (RuntimeError, sqlite3.Error):
        rank = {"label": "Rank unavailable", "tier": None, "record": None}
    tier = rank.get("tier")
    return {
        "player_level": identity.get("player_level"),
        "player_rank": rank.get("label", "Rank unavailable"),
        "ranked_record": rank.get("record"),
        "profile_icon_url": identity.get("profile_icon_url"),
        "profile_error": identity.get("profile_error"),
        "rank_tier": (
            tier.lower()
            if isinstance(tier, str) and tier.upper() in RANK_TIERS
            else None
        ),
    }


def _render_empty_history(player_name="", refresh_error=None):
    return render_template(
        "match_history.html",
        matches=[],
        queue_map=QUEUE_MAP,
        player_name=player_name,
        player_display_name=player_name,
        offset=0,
        has_more=False,
        next_offset=0,
        has_player=False,
        refresh_error=refresh_error,
        history_stats=summarize_matches([]),
    )


def _load_match_history(riot_id, match_count):
    matches = load_from_db(riot_id)["matches"]
    refresh_error = None
    if len(matches) < min(match_count + 1, MAX_HISTORY) and get_api_key():
        requested = min(
            match_count + 1 - len(matches), PAGE_SIZE + 1, MAX_HISTORY - len(matches)
        )
        try:
            fetched = fetch_recent_games(
                riot_id,
                start=len(matches),
                count=requested,
            )
            fetched_count = len(fetched["matches"])
            if fetched_count:
                matches = save_to_db(fetched, riot_id)["matches"]
        except (RuntimeError, ValueError) as error:
            refresh_error = _refresh_error_code(error)
    elif not matches and not get_api_key():
        refresh_error = "live_disabled"

    return matches, refresh_error


@app.get("/")
def index():
    return render_template(
        "home.html",
        search_error=request.args.get("search_error"),
    )


@app.get("/players/<puuid>")
def player_matches_by_puuid(puuid):
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,120}", puuid):
        abort(404)
    init_db()
    name = get_cached_player_name(puuid)
    api_key = get_api_key()
    if api_key:
        try:
            account = get_account_by_puuid(puuid, api_key)
            if account.get("puuid") == puuid:
                game_name = account.get("gameName")
                tag_line = account.get("tagLine")
                if game_name and tag_line:
                    update_cached_player_name(puuid, game_name, tag_line)
                    name = game_name, tag_line
        except (RuntimeError, TypeError, ValueError, sqlite3.Error):
            pass
    if not name:
        abort(404)
    return redirect(url_for("matches", player_name=f"{name[0]}#{name[1]}"))


@app.get("/dashboard")
def dashboard():
    requested = request.args.get("player_name", "").strip()
    if not requested:
        return redirect(url_for("index"))
    try:
        riot_id = _canonical_riot_id(requested)
        game_name, tag_line = parse_riot_id(riot_id)
    except ValueError as error:
        return redirect(url_for("index", search_error=_refresh_error_code(error)))

    init_db()
    match_history = load_from_db(riot_id)["matches"]
    cached_player = match_history[0].get("main_player") if match_history else None
    platform = _platform_from_matches(match_history)
    identity = _load_identity(
        game_name,
        tag_line,
        cached_player,
        platform,
    )
    riot_id = f"{identity['game_name']}#{identity['tag_line']}"
    return render_template(
        "dashboard.html",
        player_name=riot_id,
        player_display_name=riot_id,
        dashboard_stats=build_dashboard_stats(match_history),
        **_load_player_profile(identity, platform),
    )


@app.get("/matches")
def matches():
    init_db()
    requested = request.args.get("player_name", "").strip()
    offset = request.args.get("offset", 0, type=int)
    if offset not in range(0, MAX_HISTORY, PAGE_SIZE):
        abort(400)
    if not requested:
        return _render_empty_history()

    try:
        riot_id = _canonical_riot_id(requested)
    except ValueError as error:
        return _render_empty_history(
            requested,
            _refresh_error_code(error),
        )

    match_count = PAGE_SIZE + offset
    matches_found, refresh_error = _load_match_history(riot_id, match_count)
    cached_player = matches_found[0].get("main_player") if matches_found else None
    game_name, tag_line = parse_riot_id(riot_id)
    platform = _platform_from_matches(matches_found)
    identity = _load_identity(
        game_name,
        tag_line,
        cached_player,
        platform,
    )
    riot_id = f"{identity['game_name']}#{identity['tag_line']}"
    displayed = prepare_match_history(
        matches_found[:match_count],
        QUEUE_MAP,
    )
    for match in displayed:
        main_player = match.get("main_player")
        if main_player and (
            not identity.get("puuid") or main_player.get("puuid") == identity["puuid"]
        ):
            main_player.update(
                name=identity["game_name"],
                tag=identity["tag_line"],
                display_name=identity["game_name"],
                riot_id=riot_id,
                profile_player_name=riot_id,
            )

    return render_template(
        "match_history.html",
        matches=displayed,
        queue_map=QUEUE_MAP,
        player_name=riot_id,
        player_display_name=riot_id,
        profile_icon_url=identity.get("profile_icon_url"),
        offset=offset,
        has_more=match_count < MAX_HISTORY
        and (
            len(matches_found) > match_count
            or (refresh_error is not None and bool(get_api_key()))
        ),
        next_offset=offset if refresh_error else offset + PAGE_SIZE,
        refresh_error=refresh_error,
        has_player=True,
        history_stats=summarize_matches(displayed),
    )


@app.post("/update")
def update():
    if not get_api_key():
        abort(403)
    init_db()
    try:
        riot_id = _canonical_riot_id(request.args.get("player_name", ""))
    except ValueError as error:
        return redirect(url_for("matches", refresh_error=_refresh_error_code(error)))

    try:
        fetched = fetch_recent_games(
            riot_id,
            start_time=get_latest_game_time(riot_id),
        )
        save_to_db(fetched, riot_id)
    except (RuntimeError, ValueError) as error:
        return redirect(
            url_for(
                "matches",
                player_name=riot_id,
                refresh_error=_refresh_error_code(error),
            )
        )
    return redirect(url_for("matches", player_name=riot_id, refreshed=1))


def time_ago(value):
    try:
        timestamp = float(value)
    except (TypeError, ValueError):
        return "unknown"
    if not isfinite(timestamp) or timestamp <= 0:
        return "unknown"

    elapsed = max(
        int(datetime.now(UTC).timestamp() - timestamp / 1000),
        0,
    )
    for ceiling, unit_seconds, unit in (
        (60, 1, "second"),
        (3600, 60, "minute"),
        (86400, 3600, "hour"),
        (604800, 86400, "day"),
        (2592000, 604800, "week"),
        (float("inf"), 2592000, "month"),
    ):
        if elapsed < ceiling:
            count = elapsed // unit_seconds
            suffix = "" if count == 1 else "s"
            return f"{count} {unit}{suffix} ago"


app.jinja_env.filters["timeago"] = time_ago


if __name__ == "__main__":
    init_db()
    app.run()
