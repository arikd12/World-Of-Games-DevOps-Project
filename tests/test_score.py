import unittest
from unittest.mock import Mock, patch

import mysql.connector
from mysql.connector.errors import OperationalError

from app.Score import (
    ScoreError,
    _connect,
    add_score,
    check_score_service_ready,
    finish_game_round,
)


class AddScoreTests(unittest.TestCase):
    @patch("app.Score._connect")
    def test_write_failure_rolls_back_and_raises(self, connect):
        connection = Mock()
        cursor = Mock()
        connection.cursor.return_value = cursor
        cursor.execute.side_effect = mysql.connector.Error("write failed")
        connect.return_value = connection

        with self.assertRaisesRegex(ScoreError, "Could not update the score"):
            add_score(2)

        connection.start_transaction.assert_called_once_with()
        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()


class FinishGameRoundTests(unittest.TestCase):
    class Connection:
        def __init__(self):
            self.score = 100
            self.round_row = (
                "opaque-id",
                "guess",
                5,
                "playing",
                '{"status":"playing","secret_number":4}',
                None,
                0,
                None,
            )
            self.score_updates = 0
            self.commits = 0
            self.statements = []

        def cursor(self):
            return FinishGameRoundTests.Cursor(self)

        def start_transaction(self):
            pass

        def commit(self):
            self.commits += 1

        def rollback(self):
            pass

        def close(self):
            pass

    class Cursor:
        def __init__(self, connection):
            self.connection = connection
            self.rowcount = 0
            self.result = None

        def execute(self, query, params=()):
            normalized = " ".join(query.split())
            self.connection.statements.append(normalized)
            if normalized.startswith("SELECT round_id"):
                self.result = self.connection.round_row
            elif normalized.startswith("UPDATE users_scores"):
                self.connection.score += params[0]
                self.connection.score_updates += 1
                self.rowcount = 1
            elif normalized.startswith("SELECT score"):
                self.result = (self.connection.score,)
            elif normalized.startswith("UPDATE game_rounds SET status"):
                won, score_saved, score_after, _, _ = params
                row = list(self.connection.round_row)
                row[3] = "complete"
                row[5] = won
                row[6] = score_saved
                row[7] = score_after
                self.connection.round_row = tuple(row)

        def fetchone(self):
            return self.result

        def close(self):
            pass

    @patch("app.Score._connect")
    def test_repeated_finish_only_awards_score_once(self, connect):
        connection = self.Connection()
        connect.return_value = connection

        first_result = finish_game_round("opaque-id", True)
        retry_result = finish_game_round("opaque-id", True)

        self.assertEqual(first_result["status"], "complete")
        self.assertEqual(first_result["score_after"], 120)
        self.assertEqual(retry_result["score_after"], 120)
        self.assertEqual(connection.score, 120)
        self.assertEqual(connection.score_updates, 1)
        self.assertEqual(connection.commits, 2)
        self.assertTrue(
            any("FOR UPDATE" in statement for statement in connection.statements)
        )


class DatabaseConnectionTests(unittest.TestCase):
    @patch.dict(
        "os.environ",
        {"MYSQL_USER": "test-user", "MYSQL_PASSWORD": "test-password"},
        clear=True,
    )
    @patch("app.Score.time.sleep")
    @patch("app.Score.mysql.connector.connect")
    def test_connection_retries_until_mysql_is_ready(self, connect, sleep):
        connection = Mock()
        connect.side_effect = [
            OperationalError("MySQL is starting"),
            connection,
        ]

        self.assertIs(_connect(), connection)
        self.assertEqual(connect.call_count, 2)
        sleep.assert_called_once_with(1)

    @patch.dict(
        "os.environ",
        {"MYSQL_USER": "test-user", "MYSQL_PASSWORD": "test-password"},
        clear=True,
    )
    @patch("app.Score.time.sleep")
    @patch("app.Score.mysql.connector.connect")
    def test_connection_failure_is_reported_after_retries(self, connect, sleep):
        connect.side_effect = OperationalError("MySQL is unavailable")

        with self.assertRaisesRegex(ScoreError, "Could not connect to MySQL"):
            _connect()

        self.assertEqual(connect.call_count, 5)
        self.assertEqual(sleep.call_count, 4)


class ReadinessTests(unittest.TestCase):
    @patch("app.Score.get_score")
    @patch("app.Score._connect")
    def test_readiness_consumes_game_round_probe_result(self, connect, get_score):
        connection = Mock()
        cursor = Mock()
        connection.cursor.return_value = cursor
        connect.return_value = connection

        check_score_service_ready()

        cursor.execute.assert_called_once_with(
            "SELECT round_id FROM game_rounds LIMIT 0"
        )
        cursor.fetchall.assert_called_once_with()
        cursor.close.assert_called_once_with()
        connection.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
