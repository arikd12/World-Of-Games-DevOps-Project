import os
import secrets

from flask import Flask, render_template

from .Score import ScoreError, get_score
from .WebGames import games


app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.register_blueprint(games)


@app.route("/", methods=["GET"])
def index():
    try:
        score = get_score()
    except ScoreError as error:
        app.logger.error("Could not load the score: %s", error)
        return render_template(
            "index.html",
            score=None,
            score_error="Score could not be loaded.",
        ), 500

    return render_template(
        "index.html",
        score=score,
        score_error=None,
    )


def score_server():
    app.run(host="0.0.0.0", port=5000, debug=False)


if __name__ == "__main__":
    score_server()
