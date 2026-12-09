import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lemon import database
from lemon import match_stats


def player_match(puuid, match_id, team, win, champion):
    row = {field: None for field in match_stats.PLAYER_MATCH_FIELDS}
    row.update(
        puuid=puuid,
        match_id=match_id,
        champ_name=champion,
        champ_img=f"https://example.com/{champion}.png",
        win=int(win),
        kills=8,
        assists=6,
        deaths=2,
        gold=12000,
        damage=24000,
        vision=20,
        wards_placed=8,
        wards_killed=2,
        team=team,
        position="MIDDLE",
        total_minions_killed=180,
        champ_level=16,
        kda=7.0,
    )
    for slot in range(6):
        row[f"item_{slot}"] = 3000 + slot
        row[f"item_{slot}_img"] = f"https://example.com/{3000 + slot}.png"
    row["trinket"] = 3340
    row["trinket_img"] = "https://example.com/3340.png"
    return row


def sample_data():
    return {
        "players": [
            {
                "puuid": "player-one",
                "name": "Alpha",
                "tag": "NA1",
                "level": 100,
                "name_updated_at": 2000,
            },
            {
                "puuid": "player-two",
                "name": "Beta",
                "tag": "NA1",
                "level": 90,
                "name_updated_at": 2000,
            },
        ],
        "matches": [
            {
                "match_id": "NA1_1",
                "game_duration": 1800,
                "game_creation": 1000,
                "game_start_timestamp": 1000,
                "game_end_timestamp": 1801000,
                "queue_id": 420,
            }
        ],
        "player_matches": [
            player_match("player-one", "NA1_1", 100, True, "Ahri"),
            player_match("player-two", "NA1_1", 200, False, "Lux"),
        ],
    }


class StatsTests(unittest.TestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.database_patch = patch.object(
            database,
            "DATABASE_PATH",
            Path(self.temp_directory.name) / "test.db",
        )
        self.database_patch.start()
        database.init_db()

    def tearDown(self):
        self.database_patch.stop()
        self.temp_directory.cleanup()

    def test_save_and_load_match_history_without_pandas(self):
        result = match_stats.save_to_db(sample_data(), "Alpha#NA1")

        self.assertEqual(len(result["matches"]), 1)
        match = result["matches"][0]
        self.assertEqual(match["main_player"]["puuid"], "player-one")
        self.assertTrue(match["win"])
        self.assertEqual(len(match["players"]), 2)
        self.assertEqual(match_stats.get_latest_game_time("Alpha#NA1"), 1000)

    def test_player_names_update_case_insensitively(self):
        match_stats.save_to_db(sample_data(), "Alpha#NA1")
        match_stats.update_cached_player_name(
            "player-one",
            "Current Name",
            "LIVE",
            200,
        )

        self.assertEqual(
            match_stats.get_cached_player_name("player-one"),
            ("Current Name", "LIVE"),
        )
        loaded = match_stats.load_from_db("current name#live")
        self.assertEqual(len(loaded["matches"]), 1)

    def test_rank_is_cached_and_formatted(self):
        entries = [
            {
                "queueType": "RANKED_SOLO_5x5",
                "tier": "DIAMOND",
                "rank": "II",
                "leaguePoints": 74,
                "wins": 55,
                "losses": 45,
            }
        ]
        with (
            patch.object(match_stats, "get_api_key", return_value="key"),
            patch.object(match_stats, "get_ranked_stats", return_value=entries) as fetch,
        ):
            first = match_stats.get_player_rank("player-one")
            second = match_stats.get_player_rank("player-one")

        self.assertEqual(first["label"], "Diamond II · 74 LP")
        self.assertEqual(first["record"], "55W 45L · 55%")
        self.assertEqual(second, first)
        fetch.assert_called_once()

    def test_dashboard_summary_uses_cached_matches(self):
        matches = match_stats.save_to_db(sample_data(), "Alpha#NA1")["matches"]
        summary = match_stats.build_dashboard_stats(matches)

        self.assertEqual(summary["games"], 1)
        self.assertEqual(summary["wins"], 1)
        self.assertEqual(summary["top_champion"]["champ_name"], "Ahri")

    def test_reset_clears_runtime_data(self):
        match_stats.save_to_db(sample_data(), "Alpha#NA1")
        database.reset_db()

        self.assertEqual(match_stats.load_from_db("Alpha#NA1"), {"matches": []})


if __name__ == "__main__":
    unittest.main()
