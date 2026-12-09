import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_match_stats import sample_data

from lemon import database
from lemon import app
from lemon import match_stats


class AppTests(unittest.TestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.database_patch = patch.object(
            database,
            "DATABASE_PATH",
            Path(self.temp_directory.name) / "test.db",
        )
        self.database_patch.start()
        database.init_db()
        app.app.config["TESTING"] = True
        self.client = app.app.test_client()

    def tearDown(self):
        self.database_patch.stop()
        self.temp_directory.cleanup()

    def identity(self):
        return {
            "game_name": "Alpha",
            "tag_line": "NA1",
            "puuid": "player-one",
            "player_level": 100,
            "profile_icon_url": "https://example.com/profile.png",
            "profile_error": None,
        }

    def test_home_and_empty_history_render(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        response = self.client.get("/matches")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Your next insight starts here", response.get_data(as_text=True))

    def test_match_history_keeps_core_opgg_content(self):
        match_stats.save_to_db(sample_data(), "Alpha#NA1")
        with (
            patch.object(
                app,
                "fetch_recent_games",
                return_value={
                    "players": [],
                    "matches": [],
                    "player_matches": [],
                },
            ),
            patch.object(app, "_load_identity", return_value=self.identity()),
        ):
            response = self.client.get(
                "/matches",
                query_string={"player_name": "Alpha#NA1"},
            )

        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Alpha#NA1", html)
        self.assertIn("Ranked Solo/Duo", html)
        self.assertIn("Ahri", html)
        self.assertIn("Full match scoreboard", html)
        self.assertNotIn("TIER AVERAGE", html)
        self.assertNotIn("quest", html.lower())

    def test_dashboard_displays_current_rank_and_cached_stats(self):
        match_stats.save_to_db(sample_data(), "Alpha#NA1")
        with (
            patch.object(app, "_load_identity", return_value=self.identity()),
            patch.object(
                app,
                "get_player_rank",
                return_value={
                    "label": "Diamond II · 74 LP",
                    "tier": "DIAMOND",
                    "record": "55W 45L · 55%",
                },
            ),
        ):
            response = self.client.get(
                "/dashboard",
                query_string={"player_name": "Alpha#NA1"},
            )

        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Diamond II · 74 LP", html)
        self.assertIn("Ahri", html)
        self.assertIn("/static/rank_icons/diamond.png", html)

    def test_invalid_riot_id_shows_clear_error(self):
        response = self.client.get(
            "/matches",
            query_string={"player_name": "invalid"},
        )

        self.assertIn(
            "Enter a Riot ID in the format Game Name#TAG.",
            response.get_data(as_text=True),
        )

    def test_reset_clears_cache(self):
        match_stats.save_to_db(sample_data(), "Alpha#NA1")
        response = self.client.post("/reset")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(match_stats.load_from_db("Alpha#NA1"), {"matches": []})


class TimeAgoTests(unittest.TestCase):
    def test_invalid_timestamp_is_unknown(self):
        self.assertEqual(app.time_ago(None), "unknown")
        self.assertEqual(app.time_ago(float("nan")), "unknown")


if __name__ == "__main__":
    unittest.main()
