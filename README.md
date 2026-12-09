# Rift Match Analytics

A Python and SQLite application that turns League of Legends match records into player dashboards and ten-player scoreboards. Compare wins and losses, filter by queue, or select another participant to see the same game from their perspective.

**[Explore the interactive sample](https://williamtran135.github.io/rift-match-analytics/)** · [Data pipeline](#data-pipeline) · [Run locally](#run-locally)

![Northstar’s sample dashboard with four matches and a 75% win rate](docs/sample-dashboard.png)

The sample contains four fictional matches and ten invented players. It uses the same SQLite schema, aggregation functions, and Flask templates as real lookups. GitHub Pages serves a pre-rendered copy of those results: filters and scoreboards work in the browser, but the preview does not contact Riot or run a Python server.

## Data pipeline

1. **Resolve a player.** The API client resolves a Riot ID to a persistent player identifier. Requests carry the token in a server-side header, use timeouts, and keep rate-limit information separate from the user-facing message.
2. **Normalize and cache.** The ingestion layer converts match payloads into players, matches, and participant rows. SQLite upserts use `match_id` and the composite key `(puuid, match_id)`, so refreshing a match does not duplicate observations. Rank data is cached separately for five minutes; an upstream failure can fall back to a cached rank.
3. **Aggregate and present.** The dashboard and match history share an outcome rule: only decided games enter the win-rate denominator. Aggregate KDA uses total kills, assists, and deaths rather than averaging per-game ratios. A partial roster does not produce an invented team total. The sample’s SQLite file is separate from the live cache.

| Responsibility | Source |
| --- | --- |
| HTTP routes and sample profiles | [`app.py`](rift_analytics/app.py), [`sample.py`](rift_analytics/sample.py) |
| Riot requests and normalization | [`riot_api.py`](rift_analytics/riot_api.py), [`ingestion.py`](rift_analytics/ingestion.py) |
| Database schema and SQL queries | [`database.py`](rift_analytics/database.py), [`repository.py`](rift_analytics/repository.py) |
| Rank cache and statistics | [`ranking.py`](rift_analytics/ranking.py), [`analytics.py`](rift_analytics/analytics.py), [`match_history.py`](rift_analytics/match_history.py) |

## Run locally

Install [uv](https://docs.astral.sh/uv/) and run from the repository root:

```bash
uv sync --locked
uv run --locked python -m rift_analytics.app
```

Open `http://127.0.0.1:5000` and choose **Explore sample player**. No account, key, or external assets are required at runtime for the sample.

**Optional live mode:** Copy `.env.example` to `.env` at the repository root and set `RIOT_API_KEY` for local use. Live match lookups use the Americas routing region and default to NA1 for platform lookups when no matches are cached. Pages show 20 matches at a time, up to 100 displayed records. The cache defaults to `instance/matches.db`; export `DATABASE_PATH` before starting the process to override it. No database, player records from real accounts, or credentials are distributed in this repository.

## Verify

```bash
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m unittest discover -s tests -v
node tests/match_history.test.js
```

The tests use temporary SQLite files and mocked requests. They cover idempotent sample seeding, retention of unknown outcomes and remakes, rank-cache reuse, per-request fetch bounds, filtering, and scoreboard expansion. CI also exports all sample profiles and checks that their links and assets exist.

## Deployment

- **Static preview:** GitHub Actions renders the sample with Flask and publishes it to GitHub Pages. To reproduce the export locally, leave `RIOT_API_KEY` unset and run `uv run --locked python -m tools.export_preview dist/preview` with a new output directory.
- **Flask service:** [Deploy the free Render blueprint](https://render.com/deploy?repo=https://github.com/williamtran135/rift-match-analytics). It runs Gunicorn, checks `/healthz`, requests one free web service, and creates no paid disk or database. Free instances can sleep and lose their local cache; the sample rebuilds from fictional records. See [Render’s free-tier limitations](https://render.com/docs/free). Keep the API key unset for a sample-only deployment. For public real-player search, obtain an approved [Riot production key](https://developer.riotgames.com/docs/portal) and configure it as a server-side secret.

## Assets and attribution

League of Legends game art and rank emblems belong to Riot Games. The sample bundles a small selection of champion, spell, rune, and item icons from [Riot Data Dragon](https://developer.riotgames.com/docs/lol#data-dragon), using version `15.24.1` for versioned icons. Player identities and statistics in the sample are fictional. Rift Match Analytics is not endorsed by Riot Games.
