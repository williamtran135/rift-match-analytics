import os
from pathlib import Path
from urllib.parse import quote

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
_SESSION = requests.Session()


class RiotAPIError(RuntimeError):
    def __init__(self, request_name, status_code=None, retry_after=None):
        self.status_code = status_code
        self.retry_after = retry_after
        status = f" (HTTP {status_code})" if status_code is not None else ""
        super().__init__(f"Riot API request failed for {request_name}{status}")


def get_api_key():
    return os.environ.get("RIOT_API_KEY", "").strip()


def _get(url, request_name, api_key, params=None):
    try:
        response = _SESSION.get(
            url,
            params=params,
            headers={"X-Riot-Token": api_key},
            timeout=15,
        )
        response.raise_for_status()
    except requests.RequestException as error:
        response = error.response
        retry_after = None
        if response is not None:
            try:
                retry_after = max(int(response.headers.get("Retry-After", "0")), 0)
            except (TypeError, ValueError):
                pass
        raise RiotAPIError(
            request_name,
            response.status_code if response is not None else None,
            retry_after,
        ) from None
    return response.json()


def get_account(game_name, tag_line, api_key, region="americas"):
    return _get(
        f"https://{region}.api.riotgames.com/riot/account/v1/accounts/by-riot-id/"
        f"{quote(game_name, safe='')}/{quote(tag_line, safe='')}",
        "account",
        api_key,
    )


def get_account_by_puuid(puuid, api_key, region="americas"):
    return _get(
        f"https://{region}.api.riotgames.com/riot/account/v1/accounts/by-puuid/"
        f"{quote(puuid, safe='')}",
        "account",
        api_key,
    )


def get_puuid(game_name, tag_line, api_key, region="americas"):
    return get_account(game_name, tag_line, api_key, region)["puuid"]


def get_match_ids(
    puuid, api_key, start_time=None, region="americas", start=0, count=20
):
    params = {"start": start, "count": count}
    if start_time is not None:
        params["startTime"] = int(start_time) // 1000
    return _get(
        f"https://{region}.api.riotgames.com/lol/match/v5/matches/by-puuid/"
        f"{quote(puuid, safe='')}/ids",
        "match history",
        api_key,
        params,
    )


def get_match_dto(match_id, api_key, region="americas"):
    return _get(
        f"https://{region}.api.riotgames.com/lol/match/v5/matches/"
        f"{quote(match_id, safe='')}",
        "match",
        api_key,
    )


def get_ranked_stats(puuid, api_key, platform="na1"):
    return _get(
        f"https://{platform}.api.riotgames.com/lol/league/v4/entries/by-puuid/"
        f"{quote(puuid, safe='')}",
        "rank",
        api_key,
    )


def get_player_info(puuid, api_key, platform="na1"):
    return _get(
        f"https://{platform}.api.riotgames.com/lol/summoner/v4/summoners/by-puuid/"
        f"{quote(puuid, safe='')}",
        "summoner",
        api_key,
    )
