import os
import secrets

from flask import Flask, render_template

from .ScoreClient import get_score
from .ScoreErrors import ScoreError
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
        ), 503

    return render_template(
        "index.html",
        score=score,
        score_error=None,
    )


def games_server():
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("GAMES_PORT", "5000")),
        debug=False,
    )


if __name__ == "__main__":
    games_server()
