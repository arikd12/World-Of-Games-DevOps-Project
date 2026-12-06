import unittest
from unittest.mock import patch

from app import MainScores
from app.ScoreErrors import ScoreError


class ScoreApiTests(unittest.TestCase):
    def setUp(self):
        MainScores.app.config.update(TESTING=True)
        self.client = MainScores.app.test_client()

    @patch("app.MainScores.get_score", return_value=42)
    def test_get_score_returns_current_score(self, get_score):
        response = self.client.get("/api/score")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"score": 42})
        get_score.assert_called_once_with()

    @patch("app.MainScores.add_score", return_value=57)
    def test_post_score_awards_valid_difficulty(self, add_score):
        response = self.client.post("/api/score", json={"difficulty": 5})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"score": 57})
        add_score.assert_called_once_with(5)

    @patch("app.MainScores.add_score")
    def test_post_score_rejects_invalid_difficulty(self, add_score):
        for difficulty in (True, 0, 6, "3", None):
            with self.subTest(difficulty=difficulty):
                response = self.client.post(
                    "/api/score", json={"difficulty": difficulty}
                )
                self.assertEqual(response.status_code, 400)
        add_score.assert_not_called()

    @patch(
        "app.MainScores.get_score",
        side_effect=ScoreError("database unavailable"),
    )
    def test_database_failure_is_reported_as_unavailable(self, get_score):
        response = self.client.get("/api/score")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json(), {"error": "Score could not be loaded."})
        get_score.assert_called_once_with()

    @patch("app.MainScores.check_score_service_ready")
    def test_readiness_checks_database_and_game_round_schema(self, check_ready):
        response = self.client.get("/ready")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ready"})
        check_ready.assert_called_once_with()

    @patch(
        "app.MainScores.check_score_service_ready",
        side_effect=ScoreError("round table is missing"),
    )
    def test_readiness_is_unavailable_until_database_is_migrated(self, check_ready):
        response = self.client.get("/ready")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.get_json(),
            {"error": "Score service is not ready."},
        )
        check_ready.assert_called_once_with()

    @patch(
        "app.MainScores.create_game_round",
        return_value={"round_id": "opaque-id", "game": "guess"},
    )
    def test_create_round_persists_server_generated_state(self, create_round):
        payload = {
            "round_id": "opaque-id",
            "game": "guess",
            "difficulty": 3,
            "state": {"status": "playing", "secret_number": 2},
        }

        response = self.client.post("/api/rounds", json=payload)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.get_json(),
            {"round": {"round_id": "opaque-id", "game": "guess"}},
        )
        create_round.assert_called_once_with(
            "opaque-id",
            "guess",
            3,
            {"status": "playing", "secret_number": 2},
        )

    @patch("app.MainScores.finish_game_round")
    def test_finish_round_requires_a_boolean_outcome(self, finish_round):
        for outcome in ("true", 1, None):
            with self.subTest(outcome=outcome):
                response = self.client.post(
                    "/api/rounds/opaque-id/finish",
                    json={"won": outcome},
                )
                self.assertEqual(response.status_code, 400)
        finish_round.assert_not_called()

    @patch(
        "app.MainScores.finish_game_round",
        return_value={"round_id": "opaque-id", "status": "complete"},
    )
    def test_finish_round_returns_persisted_completion(self, finish_round):
        response = self.client.post(
            "/api/rounds/opaque-id/finish",
            json={"won": True},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {"round": {"round_id": "opaque-id", "status": "complete"}},
        )
        finish_round.assert_called_once_with("opaque-id", True)


if __name__ == "__main__":
    unittest.main()
