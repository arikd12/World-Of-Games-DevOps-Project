import unittest
from copy import deepcopy
from decimal import Decimal
from unittest.mock import Mock, patch

from app import MainGames
from app.Score import ScoreError


class WebGameTests(unittest.TestCase):
    def setUp(self):
        MainGames.app.config.update(TESTING=True)
        self.client = MainGames.app.test_client()
        self.rounds = {}
        self.score = 37
        self.create_round_service = Mock(side_effect=self._create_round)
        self.get_round_service = Mock(side_effect=self._get_round)
        self.start_round_service = Mock(side_effect=self._start_round)
        self.finish_round_service = Mock(side_effect=self._finish_round)
        for name, service in (
            ("create_game_round", self.create_round_service),
            ("get_game_round", self.get_round_service),
            ("start_game_round", self.start_round_service),
            ("finish_game_round", self.finish_round_service),
        ):
            patcher = patch(f"app.WebGames.{name}", service)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _create_round(self, round_id, game, difficulty, state):
        stored = {
            **deepcopy(state),
            "round_id": round_id,
            "game": game,
            "difficulty": difficulty,
            "won": None,
            "score_saved": False,
        }
        self.rounds[round_id] = stored
        return deepcopy(stored)

    def _get_round(self, round_id):
        return deepcopy(self.rounds.get(round_id))

    def _start_round(self, round_id):
        state = self.rounds.get(round_id)
        if state is not None and state["status"] == "preview":
            state["status"] = "playing"
        return deepcopy(state)

    def _finish_round(self, round_id, won):
        state = self.rounds.get(round_id)
        if state is None:
            return None
        if state["status"] != "complete":
            state.update(status="complete", won=won, score_saved=False)
            if won:
                self.score += (state["difficulty"] * 3) + 5
                state.update(score_saved=True, score_after=self.score)
        return deepcopy(state)

    def _game_path(self, game):
        with self.client.session_transaction() as browser_session:
            round_id = browser_session["round_ids"][game]
        return f"/games/{game}/{round_id}"

    @patch("app.MainGames.get_score", return_value=42)
    def test_introduction_displays_score_and_links_to_game_selection(self, get_score):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Welcome to the World of Games", response.data)
        self.assertIn(b'<span id="score" class="score">42</span>', response.data)
        self.assertIn(b'href="/games"', response.data)
        get_score.assert_called_once_with()

    @patch("app.WebGames.generate_number", return_value=4)
    def test_guess_uses_server_secret_and_awards_score_only_once(
        self, generate_number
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
        self.assertEqual(self.rounds[round_id]["secret_number"], 4)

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
        self.finish_round_service.assert_called_once_with(round_id, True)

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
        self.finish_round_service.assert_called_once_with(round_id, True)

    @patch("app.WebGames.generate_number", return_value=4)
    def test_client_cannot_replace_guess_secret(self, generate_number):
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
        self.finish_round_service.assert_called_once_with(round_id, False)
        generate_number.assert_called_once_with(5)

    @patch("app.WebGames.generate_number", return_value=4)
    def test_round_can_be_resumed_by_another_game_instance(self, generate_number):
        self.client.post("/games", data={"game": "guess", "difficulty": "5"})
        game_path = self._game_path("guess")
        round_id = game_path.rsplit("/", 1)[-1]
        another_instance = MainGames.app.test_client()

        page = another_instance.get(game_path)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(b"secret_number", page.data)

        response = another_instance.post(
            game_path,
            data={"answer": "4"},
            follow_redirects=True,
        )

        self.assertIn(b"Correct guess!", response.data)
        self.assertEqual(response.request.path, f"/result/{round_id}")
        self.finish_round_service.assert_called_once_with(round_id, True)
        generate_number.assert_called_once_with(5)

    @patch("app.WebGames.generate_sequence", return_value=[7, 11])
    def test_memory_sequence_is_server_held_and_compared_after_preview(
        self, generate_sequence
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
        self.assertEqual(self.rounds[round_id]["sequence"], [7, 11])
        game_path = self._game_path("memory")

        response = self.client.post(
            game_path,
            data={"action": "ready"},
            follow_redirects=True,
        )
        self.assertNotIn(b">7 11</p>", response.data)
        self.assertNotIn(b"7 11", response.data)

        response = self.client.post(
            game_path,
            data={"answer": "7 11"},
            follow_redirects=True,
        )
        self.assertIn(b"You remembered the sequence!", response.data)
        self.finish_round_service.assert_called_once_with(round_id, True)
        generate_sequence.assert_called_once_with(2)

    @patch(
        "app.WebGames.prepare_round",
        return_value=(10, Decimal("11.00"), Decimal("13.00")),
    )
    def test_currency_answer_uses_server_interval(self, prepare_round):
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
        round_id = response.request.path.rsplit("/", 1)[-1]
        self.finish_round_service.assert_called_once_with(round_id, True)
        prepare_round.assert_called_once_with(2)

    @patch(
        "app.WebGames.prepare_round",
        return_value=(10, Decimal("11.00"), Decimal("13.00")),
    )
    def test_currency_submission_cannot_override_server_interval(
        self, prepare_round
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
        self.finish_round_service.assert_called_once_with(
            self._game_path("currency").rsplit("/", 1)[-1],
            False,
        )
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

    @patch("app.WebGames.generate_number", return_value=1)
    def test_guess_rejects_out_of_range_input_on_server(self, generate_number):
        self.client.post("/games", data={"game": "guess", "difficulty": "2"})
        game_path = self._game_path("guess")

        response = self.client.post(
            game_path,
            data={"answer": "3"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Enter a number between 1 and 2", response.data)
        self.finish_round_service.assert_not_called()
        generate_number.assert_called_once_with(2)

    @patch("app.WebGames.generate_number", return_value=1)
    def test_score_write_failure_leaves_round_retryable(self, generate_number):
        self.client.post("/games", data={"game": "guess", "difficulty": "1"})
        game_path = self._game_path("guess")
        round_id = game_path.rsplit("/", 1)[-1]
        self.finish_round_service.side_effect = ScoreError("database unavailable")

        response = self.client.post(
            game_path,
            data={"answer": "1"},
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 503)
        self.assertIn(b"Return to your round", response.data)
        self.assertEqual(self.rounds[round_id]["status"], "playing")
        generate_number.assert_called_once_with(1)


if __name__ == "__main__":
    unittest.main()
