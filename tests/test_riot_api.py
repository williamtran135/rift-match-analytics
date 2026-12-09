import os
import unittest
from unittest.mock import Mock, patch

import requests

from lemon import riot_api
from lemon import app


class RiotApiTests(unittest.TestCase):
    def test_api_key_comes_from_environment(self):
        with patch.dict(os.environ, {"API_KEY": "test-key"}):
            self.assertEqual(riot_api.get_api_key(), "test-key")

    def test_account_request_uses_header_and_url_encoding(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"puuid": "player-one"}

        with patch.object(riot_api._SESSION, "get", return_value=response) as request:
            result = riot_api.get_account("Game Name", "N A", "secret")

        self.assertEqual(result["puuid"], "player-one")
        url = request.call_args.args[0]
        self.assertIn("Game%20Name/N%20A", url)
        self.assertEqual(
            request.call_args.kwargs["headers"],
            {"X-Riot-Token": "secret"},
        )
        self.assertNotIn("secret", url)

    def test_rate_limit_error_preserves_status_and_retry_delay(self):
        response = requests.Response()
        response.status_code = 429
        response.headers["Retry-After"] = "12"
        error = requests.HTTPError(response=response)

        with (
            patch.object(riot_api._SESSION, "get", side_effect=error),
            self.assertRaises(riot_api.RiotAPIError) as caught,
        ):
            riot_api.get_match_dto("NA1_1", "secret")

        self.assertEqual(caught.exception.status_code, 429)
        self.assertEqual(caught.exception.retry_after, 12)
        self.assertNotIn("secret", str(caught.exception))
        self.assertEqual(
            app._refresh_error_code(caught.exception),
            "rate_limited",
        )

    def test_rank_endpoint_uses_requested_platform(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = []

        with patch.object(riot_api._SESSION, "get", return_value=response) as request:
            result = riot_api.get_ranked_stats("player/id", "key", "euw1")

        self.assertEqual(result, [])
        self.assertIn("euw1.api.riotgames.com", request.call_args.args[0])
        self.assertIn("player%2Fid", request.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
