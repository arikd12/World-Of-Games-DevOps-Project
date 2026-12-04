from flask import Flask

from .Score import ScoreError, get_score, initialize_score_file


app = Flask(__name__)


def _score_page(body):
    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        "  <title>Scores Game</title>\n"
        "</head>\n"
        "<body>\n"
        f"  {body}\n"
        "</body>\n"
        "</html>\n"
    )


@app.route("/", methods=["GET"])
def index():
    try:
        score = get_score()
    except ScoreError as error:
        app.logger.error("Could not load the score: %s", error)
        error_message = (
            '<h1>The score is '
            '<span id="score" style="color: red;">Score could not be loaded.</span>'
            "</h1>"
        )
        return _score_page(error_message), 500

    return _score_page(f'<h1>The score is <span id="score">{score}</span></h1>')


def score_server():
    initialize_score_file()
    app.run(host="0.0.0.0", port=5000, debug=False)


if __name__ == "__main__":
    score_server()
