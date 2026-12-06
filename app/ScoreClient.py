import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .ScoreErrors import ScoreError


def _request_score_service(method, path, payload=None, allow_not_found=False):
    base_url = os.getenv("SCORE_SERVICE_URL", "http://127.0.0.1:5001").rstrip("/")
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        f"{base_url}{path}",
        data=body,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with urlopen(request, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        if allow_not_found and error.code == 404:
            return None
        raise ScoreError(
            f"Score service returned HTTP status {error.code}."
        ) from error
    except (URLError, TimeoutError, OSError, ValueError, UnicodeDecodeError) as error:
        raise ScoreError(
            f"Could not communicate with the score service: {error}"
        ) from error

    if not isinstance(result, dict):
        raise ScoreError("Score service returned an invalid response.")
    return result


def get_score():
    result = _request_score_service("GET", "/api/score")
    score = result.get("score")
    if type(score) is not int:
        raise ScoreError("Score service returned an invalid score.")
    return score


def add_score(difficulty):
    result = _request_score_service("POST", "/api/score", {"difficulty": difficulty})
    score = result.get("score")
    if type(score) is not int:
        raise ScoreError("Score service returned an invalid score.")
    return score


def _round_from_response(result):
    if not isinstance(result, dict) or not isinstance(result.get("round"), dict):
        raise ScoreError("Score service returned an invalid game round.")
    return result["round"]


def create_game_round(round_id, game, difficulty, state):
    result = _request_score_service(
        "POST",
        "/api/rounds",
        {
            "round_id": round_id,
            "game": game,
            "difficulty": difficulty,
            "state": state,
        },
    )
    return _round_from_response(result)


def get_game_round(round_id):
    result = _request_score_service(
        "GET", f"/api/rounds/{round_id}", allow_not_found=True
    )
    if result is None:
        return None
    return _round_from_response(result)


def start_game_round(round_id):
    result = _request_score_service("POST", f"/api/rounds/{round_id}/start", {})
    return _round_from_response(result)


def finish_game_round(round_id, won):
    result = _request_score_service(
        "POST", f"/api/rounds/{round_id}/finish", {"won": won}
    )
    return _round_from_response(result)
