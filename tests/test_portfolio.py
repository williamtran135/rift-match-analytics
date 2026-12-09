import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from rift_analytics import app, database, repository
from rift_analytics.analytics import build_dashboard_stats
from rift_analytics.match_history import prepare_match_history, summarize_matches
from rift_analytics.sample import FEATURED, _records


class Resources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        src = values.get("href") if tag == "link" else values.get("src")
        if src:
            self.sources.add(src)


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "live.db"
        self.enterContext(patch.object(database, "DATABASE_PATH", self.path))
        self.enterContext(
            patch(
                "requests.sessions.Session.request",
                side_effect=AssertionError("unexpected outbound HTTP"),
            )
        )
        self.client = app.app.test_client()

    def test_sample_journey_is_local_even_with_a_live_key(self):
        resources = Resources()
        with patch.object(app, "get_api_key", return_value="configured"):
            for route, marker in (
                ("/", "Explore sample player"),
                ("/demo", "75.0%"),
                ("/demo/matches", "Full match scoreboard"),
                ("/demo/players/sample_5", "Lantern#DEMO"),
            ):
                response = self.client.get(route, follow_redirects=True)
                self.assertEqual(response.status_code, 200, route)
                self.assertIn(marker, response.text)
                resources.feed(response.text)
        self.assertFalse(self.path.exists())
        self.assertTrue(self.path.with_suffix(".sample.db").exists())
        for url in resources.sources:
            self.assertTrue(url.startswith("/static/"), url)
            with self.client.get(url) as response:
                self.assertEqual(response.status_code, 200, url)

    def test_sample_seed_is_idempotent_and_separate(self):
        for _ in range(2):
            self.assertEqual(self.client.get("/demo/matches").status_code, 200)
        with database.use_database(self.path.with_suffix(".sample.db")):
            matches = repository.load_from_db(FEATURED)["matches"]
        self.assertEqual(len(matches), 4)
        self.assertTrue(all(len(match["players"]) == 10 for match in matches))
        self.assertEqual(
            self.client.get("/demo/matches?player_name=Other%23NA1").status_code, 404
        )

    def test_offline_live_search_and_request_bounds(self):
        with patch.object(app, "get_api_key", return_value=""):
            self.assertIn(
                "Live lookups are disabled",
                self.client.get("/matches?player_name=Real%23NA1").text,
            )
            self.assertEqual(self.client.post("/update").status_code, 403)
        for offset in (1, -20, 100, 2000):
            self.assertEqual(
                self.client.get(f"/matches?offset={offset}").status_code, 400
            )
        self.assertEqual(self.client.get("/healthz").json, {"status": "ok"})

    def test_cold_deep_page_cannot_trigger_unbounded_upstream_fetches(self):
        database.init_db()
        with (
            patch.object(app, "get_api_key", return_value="configured"),
            patch.object(
                app, "fetch_recent_games", return_value={"matches": []}
            ) as fetch,
        ):
            app._load_match_history("Example#NA1", 100)
        fetch.assert_called_once_with("Example#NA1", start=0, count=21)

    def test_sql_round_trip_preserves_remakes_and_unknown_results(self):
        data = _records()
        data["matches"][0]["is_remake"] = True
        for row in data["player_matches"]:
            if row["match_id"] == data["matches"][1]["match_id"]:
                row["win"] = None
        database.init_db()
        matches = repository.save_to_db(data, FEATURED)["matches"]
        dashboard = build_dashboard_stats(matches)
        history = summarize_matches(prepare_match_history(matches, {}))
        for key in ("games", "wins", "losses", "win_rate"):
            self.assertEqual(dashboard[key], history[key], key)
        self.assertEqual(
            (
                history["games"],
                history["wins"],
                history["losses"],
                history["remakes"],
                history["win_rate"],
            ),
            (4, 2, 0, 1, 100.0),
        )
