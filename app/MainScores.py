from flask import Flask, jsonify, request

from .Score import ScoreError, add_score, get_score


app = Flask(__name__)


@app.route("/health", methods=["GET"])
def health():
    return jsonify(status="ok")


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


def score_server():
    app.run(host="0.0.0.0", port=5000, debug=False)


if __name__ == "__main__":
    score_server()
