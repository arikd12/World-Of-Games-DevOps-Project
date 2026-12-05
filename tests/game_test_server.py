from decimal import Decimal

from flask import jsonify

from app import CurrencyRouletteGame, WebGames
from app.MainGames import app


def memory_sequence(difficulty):
    return [7, 11, 13, 17, 19][:difficulty]


def guess_number(difficulty):
    return min(3, difficulty)


def usd_amount():
    return 10


def exchange_rate():
    return Decimal("2.00")


WebGames.generate_sequence = memory_sequence
WebGames.generate_number = guess_number
CurrencyRouletteGame.generate_usd_amount = usd_amount
CurrencyRouletteGame.get_exchange_rate = exchange_rate


@app.route("/__test__/ready", methods=["GET"])
def test_ready():
    return jsonify(environment="isolated-game-test")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
