import json
import time
from contextlib import closing

from .database import connect
from .riot_api import get_api_key, get_ranked_stats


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
