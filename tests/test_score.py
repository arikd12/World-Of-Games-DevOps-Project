import unittest
from unittest.mock import Mock, patch

import mysql.connector
from mysql.connector.errors import OperationalError

from app.Score import ScoreError, _connect, add_score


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


if __name__ == "__main__":
    unittest.main()
