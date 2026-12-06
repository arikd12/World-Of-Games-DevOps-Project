import os

from flask import Flask, jsonify, request

from .Score import (
    ScoreError,
    add_score,
    check_score_service_ready,
    create_game_round,
    finish_game_round,
    get_game_round,
    get_score,
    start_game_round,
)


app = Flask(__name__)


@app.route("/health", methods=["GET"])
def health():
    return jsonify(status="ok")


@app.route("/ready", methods=["GET"])
def ready():
    try:
        check_score_service_ready()
    except ScoreError as error:
        app.logger.error("Score service is not ready: %s", error)
        return jsonify(error="Score service is not ready."), 503
    return jsonify(status="ready")


@app.route("/api/score", methods=["GET", "POST"])
def score():
    if request.method == "GET":
        try:
            current_score = get_score()
        except ScoreError as error:
            app.logger.error("Could not load the score: %s", error)
            return jsonify(error="Score could not be loaded."), 503
        return jsonify(score=current_score)

    payload = request.get_json(silent=True)
    difficulty = payload.get("difficulty") if isinstance(payload, dict) else None
    if type(difficulty) is not int or not 1 <= difficulty <= 5:
        return jsonify(error="Difficulty must be a whole number from 1 to 5."), 400

    try:
        current_score = add_score(difficulty)
    except ScoreError as error:
        app.logger.error("Could not save the score: %s", error)
        return jsonify(error="Score could not be saved."), 503
    return jsonify(score=current_score)


@app.route("/api/rounds", methods=["POST"])
def create_round():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="A game round is required."), 400

    round_id = payload.get("round_id")
    game = payload.get("game")
    difficulty = payload.get("difficulty")
    state = payload.get("state")
    if (
        not isinstance(round_id, str)
        or not 1 <= len(round_id) <= 64
        or not isinstance(game, str)
        or game not in {"memory", "guess", "currency"}
        or type(difficulty) is not int
        or not 1 <= difficulty <= 5
        or not isinstance(state, dict)
        or state.get("status") != ("preview" if game == "memory" else "playing")
    ):
        return jsonify(error="The game round is invalid."), 400

    try:
        game_round = create_game_round(round_id, game, difficulty, state)
    except ScoreError as error:
        app.logger.error("Could not create game round: %s", error)
        return jsonify(error="Game round could not be created."), 503
    return jsonify(round=game_round), 201


@app.route("/api/rounds/<round_id>", methods=["GET"])
def game_round(round_id):
    try:
        state = get_game_round(round_id)
    except ScoreError as error:
        app.logger.error("Could not load game round: %s", error)
        return jsonify(error="Game round could not be loaded."), 503
    if state is None:
        return jsonify(error="Game round was not found."), 404
    return jsonify(round=state)


@app.route("/api/rounds/<round_id>/start", methods=["POST"])
def start_round(round_id):
    try:
        state = start_game_round(round_id)
    except ScoreError as error:
        app.logger.error("Could not start game round: %s", error)
        return jsonify(error="Game round could not be started."), 503
    if state is None:
        return jsonify(error="Game round was not found."), 404
    return jsonify(round=state)


@app.route("/api/rounds/<round_id>/finish", methods=["POST"])
def finish_round(round_id):
    payload = request.get_json(silent=True)
    won = payload.get("won") if isinstance(payload, dict) else None
    if type(won) is not bool:
        return jsonify(error="A valid round outcome is required."), 400

    try:
        state = finish_game_round(round_id, won)
    except ScoreError as error:
        app.logger.error("Could not finish game round: %s", error)
        return jsonify(error="Game round could not be finished."), 503
    if state is None:
        return jsonify(error="Game round was not found."), 404
    return jsonify(round=state)


def score_server():
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("SCORES_PORT", "5000")),
        debug=False,
    )


if __name__ == "__main__":
    score_server()
