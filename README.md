# Lemon

Lemon is a focused, OP.GG-style League of Legends profile viewer. It searches Riot IDs, caches match history, displays current Solo/Duo or Flex rank, and provides match and champion summaries.

## Setup

Create `lemon/.env` with a Riot development API key:

```text
API_KEY=RGAPI-your-key
```

Install dependencies and start the app:

```bash
uv sync
uv run python -m lemon.app
```

Open `http://127.0.0.1:5000` and search with a Riot ID such as `Game Name#TAG`.

The SQLite cache is created automatically at `lemon/lemon.db`. Use the reset action in the interface to clear cached players and matches.

## Project layout

- `lemon/app.py`: Flask routes and application startup.
- `lemon/riot_api.py`: Riot API requests and error handling.
- `lemon/database.py`: SQLite schema and connections.
- `lemon/match_stats.py`: Cached match data, player ranks, and statistics.
- `lemon/match_history.py`: Match history presentation and summaries.
- `lemon/league_data.py`: League queue, rune, and summoner spell definitions.
- `lemon/templates/` and `lemon/static/`: Pages, styles, scripts, and rank icons.
- `tests/`: Python and JavaScript checks.

## Tests

```bash
uv run python -m unittest discover -s tests -q
node tests/match_history.test.js
```
