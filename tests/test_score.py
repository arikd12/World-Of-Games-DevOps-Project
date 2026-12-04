import unittest
from unittest.mock import Mock, patch

import mysql.connector

from app.Score import ScoreError, add_score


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


if __name__ == "__main__":
    unittest.main()
