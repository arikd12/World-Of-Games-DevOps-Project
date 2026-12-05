import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

from app.ScoreClient import add_score, get_score
from app.ScoreErrors import ScoreError


class ScoreClientTests(unittest.TestCase):
    @patch.dict("os.environ", {"SCORE_SERVICE_URL": "http://scores:5000/"})
    @patch("app.ScoreClient.urlopen")
    def test_get_score_calls_score_service(self, urlopen):
        response = Mock()
        response.read.return_value = b'{"score": 42}'
        urlopen.return_value.__enter__.return_value = response

        self.assertEqual(get_score(), 42)

        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "http://scores:5000/api/score")
        self.assertEqual(request.get_method(), "GET")

    @patch.dict("os.environ", {"SCORE_SERVICE_URL": "http://scores:5000"})
    @patch("app.ScoreClient.urlopen")
    def test_add_score_posts_difficulty(self, urlopen):
        response = Mock()
        response.read.return_value = b'{"score": 57}'
        urlopen.return_value.__enter__.return_value = response

        self.assertEqual(add_score(5), 57)

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.data, b'{"difficulty": 5}')

    @patch("app.ScoreClient.urlopen", side_effect=URLError("service unavailable"))
    def test_connection_failure_is_reported(self, urlopen):
        with self.assertRaisesRegex(ScoreError, "Could not communicate"):
            get_score()

        urlopen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
