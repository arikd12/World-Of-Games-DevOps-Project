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


if __name__ == "__main__":
    unittest.main()
