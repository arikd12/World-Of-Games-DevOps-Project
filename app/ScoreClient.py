import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .ScoreErrors import ScoreError


def _request_score_service(method, payload=None):
    base_url = os.getenv("SCORE_SERVICE_URL", "http://127.0.0.1:5001").rstrip("/")
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        f"{base_url}/api/score",
        data=body,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with urlopen(request, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise ScoreError(
            f"Score service returned HTTP status {error.code}."
        ) from error
    except (URLError, TimeoutError, OSError, ValueError, UnicodeDecodeError) as error:
        raise ScoreError(
            f"Could not communicate with the score service: {error}"
        ) from error

    if not isinstance(result, dict):
        raise ScoreError("Score service returned an invalid response.")
    score = result.get("score")
    if type(score) is not int:
        raise ScoreError("Score service returned an invalid score.")
    return score


def get_score():
    return _request_score_service("GET")


def add_score(difficulty):
    return _request_score_service("POST", {"difficulty": difficulty})
