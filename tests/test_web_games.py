import unittest
from decimal import Decimal
from unittest.mock import patch

from app import MainScores
from app import WebGames
from app.Score import ScoreError


class WebGameTests(unittest.TestCase):
    def setUp(self):
        MainScores.app.config.update(TESTING=True)
        self.client = MainScores.app.test_client()
        with WebGames.ROUND_LOCK:
            WebGames.ROUND_STORE.clear()

    def _game_path(self, game):
        with self.client.session_transaction() as browser_session:
            round_id = browser_session["round_ids"][game]
        return f"/games/{game}/{round_id}"

    @patch("app.MainScores.get_score", return_value=42)
    def test_introduction_displays_score_and_links_to_game_selection(self, get_score):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Welcome to the World of Games", response.data)
        self.assertIn(b'<span id="score" class="score">42</span>', response.data)
        self.assertIn(b'href="/games"', response.data)
        get_score.assert_called_once_with()

    @patch("app.WebGames.add_score", return_value=57)
    @patch("app.WebGames.generate_number", return_value=4)
    def test_guess_uses_server_secret_and_awards_score_only_once(
        self, generate_number, add_score
    ):
        response = self.client.post(
            "/games",
            data={"game": "guess", "difficulty": "5"},
        )
        self.assertEqual(response.status_code, 303)
        game_path = self._game_path("guess")

        with self.client.session_transaction() as browser_session:
            round_id = browser_session["round_ids"]["guess"]
            self.assertNotIn("secret_number", browser_session)
        self.assertEqual(WebGames.ROUND_STORE[round_id]["secret_number"], 4)

        page = self.client.get(game_path)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(b"secret_number", page.data)

        response = self.client.post(
            game_path,
            data={"answer": "4", "secret_number": "1"},
            follow_redirects=True,
        )
        self.assertIn(b"Correct guess!", response.data)
        result_path = response.request.path
        self.assertEqual(result_path, f"/result/{round_id}")
        self.assertIn(b"The shared score is now", response.data)
        self.assertIn(b">57</strong>", response.data)
        self.assertIn(b"Play again", response.data)

        refreshed_result = self.client.get(result_path)
        self.assertIn(b"Correct guess!", refreshed_result.data)
        self.assertIn(b">57</strong>", refreshed_result.data)
        add_score.assert_called_once_with(5)

        duplicate_submission = self.client.post(
            game_path,
            data={"answer": "4"},
            follow_redirects=True,
        )
        self.assertEqual(duplicate_submission.request.path, result_path)
        self.assertIn(b">57</strong>", duplicate_submission.data)

        self.client.post("/games", data={"game": "guess", "difficulty": "5"})
        old_round_result = self.client.get(result_path)
        self.assertIn(b"Correct guess!", old_round_result.data)
        self.assertIn(b">57</strong>", old_round_result.data)

        self.assertEqual(generate_number.call_count, 2)
        generate_number.assert_called_with(5)
        add_score.assert_called_once_with(5)

    @patch("app.WebGames.add_score")
    @patch("app.WebGames.generate_number", return_value=4)
    def test_client_cannot_replace_guess_secret(self, generate_number, add_score):
        self.client.post("/games", data={"game": "guess", "difficulty": "5"})
        game_path = self._game_path("guess")

        response = self.client.post(
            game_path,
            data={"answer": "1", "secret_number": "1"},
            follow_redirects=True,
        )

        self.assertIn(b"That was not the right number", response.data)
        result_path = response.request.path
        round_id = game_path.rsplit("/", 1)[1]
        self.assertEqual(result_path, f"/result/{round_id}")
        self.assertIn(b"No score was added.", response.data)

        refreshed_result = self.client.get(result_path)
        self.assertIn(b"That was not the right number", refreshed_result.data)
        duplicate_submission = self.client.post(
            game_path,
            data={"answer": "1"},
            follow_redirects=True,
        )
        self.assertEqual(duplicate_submission.request.path, result_path)
        self.assertIn(b"No score was added.", duplicate_submission.data)
        add_score.assert_not_called()
        generate_number.assert_called_once_with(5)

    @patch("app.WebGames.add_score")
    @patch("app.WebGames.generate_sequence", return_value=[7, 11])
    def test_memory_sequence_is_server_held_and_compared_after_preview(
        self, generate_sequence, add_score
    ):
        response = self.client.post(
            "/games",
            data={"game": "memory", "difficulty": "2"},
            follow_redirects=True,
        )
        self.assertIn(b">7 11</p>", response.data)
        self.assertIn(b"memory-ready", response.data)

        with self.client.session_transaction() as browser_session:
            round_id = browser_session["round_ids"]["memory"]
            self.assertNotIn("sequence", browser_session)
        self.assertEqual(WebGames.ROUND_STORE[round_id]["sequence"], [7, 11])
        game_path = self._game_path("memory")

        response = self.client.post(
            game_path,
            data={"action": "ready"},
            follow_redirects=True,
        )
        self.assertNotIn(b">7 11</p>", response.data)

        response = self.client.post(
            game_path,
            data={"answer": "7 11"},
            follow_redirects=True,
        )
        self.assertIn(b"You remembered the sequence!", response.data)
        add_score.assert_called_once_with(2)
        generate_sequence.assert_called_once_with(2)

    @patch("app.WebGames.add_score")
    @patch(
        "app.WebGames.prepare_round",
        return_value=(10, Decimal("11.00"), Decimal("13.00")),
    )
    def test_currency_answer_uses_server_interval(self, prepare_round, add_score):
        response = self.client.post(
            "/games",
            data={"game": "currency", "difficulty": "2"},
            follow_redirects=True,
        )
        self.assertIn(b"How much is $10 in ILS?", response.data)
        self.assertNotIn(b"11.00", response.data)
        self.assertNotIn(b"13.00", response.data)

        response = self.client.post(
            self._game_path("currency"),
            data={"answer": "12.5", "lower": "0", "upper": "999"},
            follow_redirects=True,
        )

        self.assertIn(b"Your estimate was within the allowed range!", response.data)
        add_score.assert_called_once_with(2)
        prepare_round.assert_called_once_with(2)

    @patch("app.WebGames.add_score")
    @patch(
        "app.WebGames.prepare_round",
        return_value=(10, Decimal("11.00"), Decimal("13.00")),
    )
    def test_currency_submission_cannot_override_server_interval(
        self, prepare_round, add_score
    ):
        self.client.post(
            "/games",
            data={"game": "currency", "difficulty": "2"},
        )

        response = self.client.post(
            self._game_path("currency"),
            data={"answer": "100", "lower": "0", "upper": "1000"},
            follow_redirects=True,
        )

        self.assertIn(b"Your estimate was outside the allowed range", response.data)
        add_score.assert_not_called()
        prepare_round.assert_called_once_with(2)

    @patch(
        "app.WebGames.prepare_round",
        side_effect=RuntimeError("exchange rate request failed"),
    )
    def test_currency_api_failure_is_explained(self, prepare_round):
        response = self.client.post(
            "/games",
            data={"game": "currency", "difficulty": "2"},
            follow_redirects=True,
        )

        self.assertIn(b"USD-to-ILS exchange-rate API is unavailable", response.data)
        self.assertIn(b"Please try again.", response.data)
        prepare_round.assert_called_once_with(2)

    @patch("app.WebGames.add_score")
    @patch("app.WebGames.generate_number", return_value=1)
    def test_guess_rejects_out_of_range_input_on_server(
        self, generate_number, add_score
    ):
        self.client.post("/games", data={"game": "guess", "difficulty": "2"})
        game_path = self._game_path("guess")

        response = self.client.post(
            game_path,
            data={"answer": "3"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Enter a number between 1 and 2", response.data)
        add_score.assert_not_called()
        generate_number.assert_called_once_with(2)

    @patch("app.WebGames.add_score", side_effect=ScoreError("database unavailable"))
    @patch("app.WebGames.generate_number", return_value=1)
    def test_score_write_failure_is_not_reported_as_saved(
        self, generate_number, add_score
    ):
        self.client.post("/games", data={"game": "guess", "difficulty": "1"})
        game_path = self._game_path("guess")

        response = self.client.post(
            game_path,
            data={"answer": "1"},
            follow_redirects=True,
        )

        self.assertIn(b"Correct guess!", response.data)
        self.assertIn(b"your score could not be saved", response.data)
        self.assertNotIn(b"Your score has been updated.", response.data)
        add_score.assert_called_once_with(1)


if __name__ == "__main__":
    unittest.main()
