from flask import jsonify

from app.MainScores import app


@app.route("/__test__/ready", methods=["GET"])
def test_ready():
    return jsonify(environment="isolated-score-test")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
