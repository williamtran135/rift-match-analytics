import copy
import math
import unittest

from rift_analytics.match_history import prepare_match_history, summarize_matches


def player(index, team=100, **overrides):
    return {
        "puuid": f"player-{team}-{index}",
        "name": f"Player {index}",
        "tag": "NA1",
        "team": team,
        "position": ["UTILITY", "BOTTOM", "MIDDLE", "JUNGLE", "TOP"][index],
        "win": team == 100,
        "kills": 2,
        "deaths": 1,
        "assists": 3,
        "gold": 12000,
        "damage": 10000,
        "total_minions_killed": 180,
        **overrides,
    }


def full_match(**overrides):
    players = [player(index, team) for team in (200, 100) for index in range(5)]
    return {
        "match_id": "NA1_123",
        "queue_id": 420,
        "game_duration": 1800,
        "game_end_timestamp": 1_700_000_000_000,
        "players": players,
        "main_player": players[5],
        "win": True,
        **overrides,
    }


class MatchPresentationTests(unittest.TestCase):
    def test_sorts_roles_and_preserves_main_player_identity_without_mutation(self):
        source = full_match()
        original = copy.deepcopy(source)
        match = prepare_match_history([source], {420: "Ranked Solo/Duo"})[0]
        self.assertEqual(source, original)
        self.assertEqual(match["queue_name"], "Ranked Solo/Duo")
        self.assertEqual(match["duration_label"], "30m 00s")
        self.assertEqual(match["played_at"], "2023-11-14T22:13:20Z")
        self.assertEqual(match["result"], "victory")
        self.assertEqual(
            [row["position"] for row in match["blue_players"]],
            ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"],
        )
        self.assertIs(match["main_player"], match["blue_players"][-1])
        self.assertIs(match["teams"][0]["players"], match["blue_players"])
        self.assertEqual(match["main_player"]["riot_id"], "Player 0#NA1")
        self.assertEqual(match["main_player"]["profile_player_name"], "Player 0-NA1")

    def test_complete_team_totals_and_player_rates(self):
        source = full_match()
        source["main_player"]["damage"] = 20000
        match = prepare_match_history([source], {})[0]
        blue = match["teams"][0]
        self.assertEqual(
            (blue["kills"], blue["deaths"], blue["assists"], blue["gold"]),
            (10, 5, 15, 60000),
        )
        self.assertTrue(blue["complete"])
        self.assertEqual(match["main_player"]["kp"], 50.0)
        self.assertEqual(match["main_player"]["cs_per_min"], 6.0)
        self.assertEqual(match["main_player"]["kda_label"], "5.00:1")
        self.assertEqual(match["main_player"]["damage_percent"], 100)
        self.assertEqual(match["red_players"][0]["damage_percent"], 50)
        self.assertEqual(match["main_player"]["gold_label"], "12.0k")

    def test_incomplete_cached_roster_does_not_invent_team_totals_or_kp(self):
        main = player(0)
        source = full_match(players=[main], main_player=main, blue_kills=2, red_kills=0)
        match = prepare_match_history([source], {})[0]
        self.assertIsNone(match["blue_kills"])
        self.assertIsNone(match["red_kills"])
        self.assertIsNone(match["main_player"]["kp"])
        self.assertFalse(match["teams"][0]["complete"])
        self.assertIsNone(match["teams"][1]["win"])

    def test_missing_team_stat_is_unknown_even_with_five_players(self):
        source = full_match()
        source["main_player"]["kills"] = float("nan")
        match = prepare_match_history([source], {})[0]
        self.assertIsNone(match["teams"][0]["kills"])
        self.assertIsNone(match["main_player"]["kp"])
        self.assertEqual(match["teams"][0]["gold"], 60000)

    def test_null_nonfinite_zero_and_empty_images_are_safe(self):
        main = player(
            0,
            kills=None,
            deaths=0,
            assists=float("nan"),
            damage=float("inf"),
            gold="12001",
            total_minions_killed=None,
            champ_img=float("nan"),
            item_0_img="0",
            item_1_img=None,
            keystone_img="nan",
            summoner_1_img="https://example.com/spell/",
            win="false",
        )
        source = full_match(
            players=[main], main_player=main, game_duration=float("nan")
        )
        match = prepare_match_history([source], {})[0]
        row = match["main_player"]
        self.assertEqual(match["result"], "defeat")
        self.assertEqual(match["duration_label"], "—")
        for field in ("kills", "assists", "damage", "cs_per_min", "damage_percent"):
            self.assertEqual(row[field], 0)
            self.assertTrue(math.isfinite(row[field]))
        for field in (
            "champ_img",
            "item_0_img",
            "item_1_img",
            "keystone_img",
            "summoner_1_img",
        ):
            self.assertEqual(row[field], "")
        self.assertEqual(row["kda_label"], "Perfect")
        self.assertEqual(row["gold"], 12001)

    def test_short_games_require_explicit_remake_evidence(self):
        sources = [
            full_match(game_duration=150),
            full_match(game_duration=150, is_remake=True),
        ]
        matches = prepare_match_history(sources, {})
        self.assertEqual([match["result"] for match in matches], ["victory", "remake"])
        self.assertTrue(
            all(team["result_label"] == "Remake" for team in matches[1]["teams"])
        )
        self.assertIsNone(matches[1]["win"])

    def test_absent_main_row_is_added_and_unknown_outcome_is_not_a_loss(self):
        main = player(0, win=None)
        source = full_match(players=[], main_player=main, win=None)
        match = prepare_match_history([source], {})[0]
        self.assertIs(match["main_player"], match["players"][0])
        self.assertEqual(match["result"], "unknown")
        self.assertEqual(summarize_matches([match])["losses"], 0)

    def test_missing_timestamps_and_unknown_queues_have_fallbacks(self):
        source = full_match(
            game_end_timestamp=float("nan"), game_creation=1_700_000_000, queue_id=999
        )
        match = prepare_match_history([source], {})[0]
        self.assertEqual(match["queue_name"], "Queue 999")
        self.assertEqual(match["played_at"], "2023-11-14T22:13:20Z")
        source["game_creation"] = float("inf")
        self.assertEqual(prepare_match_history([source], {})[0]["played_at"], "")


class MatchSummaryTests(unittest.TestCase):
    def test_uses_aggregate_kda_and_duration_weighted_cs(self):
        first = full_match()
        first["main_player"].update(
            kills=8, deaths=2, assists=4, total_minions_killed=120
        )
        second = full_match(game_duration=600)
        second["main_player"].update(
            kills=2, deaths=3, assists=6, total_minions_killed=80, win=False
        )
        summary = summarize_matches(prepare_match_history([first, second], {}))
        self.assertEqual(
            (summary["games"], summary["wins"], summary["losses"]), (2, 1, 1)
        )
        self.assertEqual(summary["win_rate"], 50)
        self.assertEqual(
            (summary["avg_kills"], summary["avg_deaths"], summary["avg_assists"]),
            (5.0, 2.5, 5.0),
        )
        self.assertEqual(summary["avg_kda"], 4.0)
        self.assertEqual(summary["cs_per_min"], 5.0)

    def test_remakes_do_not_count_as_losses_or_reduce_win_rate(self):
        sources = [full_match(), full_match(is_remake=True)]
        summary = summarize_matches(prepare_match_history(sources, {}))
        self.assertEqual(
            (summary["games"], summary["wins"], summary["losses"], summary["remakes"]),
            (2, 1, 0, 1),
        )
        self.assertEqual(summary["win_rate"], 100)

    def test_empty_history_and_zero_deaths_do_not_divide_by_zero(self):
        summary = summarize_matches([])
        self.assertEqual(summary["games"], 0)
        self.assertEqual(summary["cs_per_min"], 0)
        self.assertIsNone(summary["avg_kda"])
        source = full_match(game_duration=0)
        source["main_player"]["deaths"] = 0
        summary = summarize_matches([source])
        self.assertIsNone(summary["avg_kda"])
        self.assertEqual(summary["cs_per_min"], 0)


if __name__ == "__main__":
    unittest.main()
