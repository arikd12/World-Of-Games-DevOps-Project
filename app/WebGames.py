import secrets
from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .CurrencyRouletteGame import is_guess_correct, prepare_round
from .GuessGame import compare_results, generate_number
from .MemoryGame import generate_sequence, is_list_equal
from .ScoreClient import (
    create_game_round,
    finish_game_round,
    get_game_round,
    start_game_round,
)
from .ScoreErrors import ScoreError


games = Blueprint("games", __name__)

GAME_TITLES = {
    "memory": "Memory Game",
    "guess": "Guess Game",
    "currency": "Currency Roulette",
}


def _public_round(game, state):
    public = {
        "difficulty": state["difficulty"],
        "status": state["status"],
    }
    if game == "memory" and state["status"] == "preview":
        public["sequence"] = list(state["sequence"])
    if game == "currency" and state["status"] == "playing":
        public["usd_amount"] = state["usd_amount"]
    if state["status"] == "complete":
        public["won"] = state["won"]
        public["score_saved"] = state.get("score_saved", False)
        if "score_after" in state:
            public["score_after"] = state["score_after"]
    return public


def _get_round_by_id(game, round_id):
    if not round_id:
        return None, None

    state = get_game_round(round_id)
    if state is None or (game is not None and state["game"] != game):
        return None, None
    return round_id, state


def _get_round(game):
    round_id = session.get("round_ids", {}).get(game)
    return _get_round_by_id(game, round_id)


def _create_round(game, difficulty):
    state = {
        "status": "preview" if game == "memory" else "playing",
    }

    if game == "memory":
        state["sequence"] = generate_sequence(difficulty)
    elif game == "guess":
        state["secret_number"] = generate_number(difficulty)
    else:
        usd_amount, lower, upper = prepare_round(difficulty)
        state["usd_amount"] = usd_amount
        state["lower"] = str(lower)
        state["upper"] = str(upper)

    round_id = secrets.token_urlsafe(32)
    game_round = create_game_round(round_id, game, difficulty, state)
    round_ids = dict(session.get("round_ids", {}))
    round_ids[game] = round_id
    session["round_ids"] = round_ids
    return round_id, game_round


def _finish_round(round_id, won):
    return finish_game_round(round_id, won)


def _render_round(game, state, error=None, status=200):
    response = current_app.make_response(
        render_template(
            f"games/{game}.html",
            game=game,
            title=GAME_TITLES[game],
            current_round=_public_round(game, state),
            error=error,
        )
    )
    response.status_code = status
    if game == "memory" and state["status"] == "preview":
        response.headers["Cache-Control"] = "no-store"
    return response


def _redirect_to_selection(message):
    flash(message, "warning")
    return redirect(url_for("games.select_game"))


@games.app_errorhandler(ScoreError)
def game_state_service_error(error):
    current_app.logger.error("Game state service request failed: %s", error)
    return (
        render_template(
            "games/error.html",
            title="Game temporarily unavailable",
            message="The game could not be saved or loaded. Please try again.",
        ),
        503,
    )


@games.route("/games", methods=["GET", "POST"])
def select_game():
    if request.method == "GET":
        return render_template("games/select.html", error=None)

    game = request.form.get("game", "")
    if game not in GAME_TITLES:
        return render_template(
            "games/select.html", error="Choose one of the listed games."
        ), 400

    try:
        difficulty = int(request.form.get("difficulty", ""))
    except ValueError:
        difficulty = 0
    if not 1 <= difficulty <= 5:
        return render_template(
            "games/select.html",
            error="Choose a difficulty from 1 to 5.",
        ), 400

    try:
        round_id, _ = _create_round(game, difficulty)
    except RuntimeError as error:
        current_app.logger.warning("Could not start %s round: %s", game, error)
        return _redirect_to_selection(
            "Currency Roulette could not start because the USD-to-ILS "
            "exchange-rate API is unavailable. Please try again."
        )
    return redirect(url_for(f"games.{game}", round_id=round_id), code=303)


@games.route("/result/<round_id>", methods=["GET"])
def result(round_id):
    _, state = _get_round_by_id(None, round_id)
    if state is None:
        abort(404)
    game = state["game"]
    if state["status"] != "complete":
        return redirect(url_for(f"games.{game}", round_id=round_id))
    return render_template(
        "games/result.html",
        game=game,
        title=GAME_TITLES[game],
        round_id=round_id,
        current_round=_public_round(game, state),
    )


@games.route("/games/memory", defaults={"round_id": None}, methods=["GET", "POST"])
@games.route("/games/memory/<round_id>", methods=["GET", "POST"])
def memory(round_id):
    if round_id is None:
        round_id, state = _get_round("memory")
        if state is None:
            return _redirect_to_selection("Choose a game to start a new round.")
        return redirect(url_for("games.memory", round_id=round_id), code=303)

    round_id, state = _get_round_by_id("memory", round_id)
    if state is None:
        return _redirect_to_selection("Choose a game to start a new round.")
    if request.method == "GET":
        if state["status"] == "complete":
            return redirect(url_for("games.result", round_id=round_id))
        return _render_round("memory", state)

    if state["status"] == "preview":
        if request.form.get("action") != "ready":
            return _render_round(
                "memory", state, "Select when you are ready to enter the sequence.", 400
            )
        start_game_round(round_id)
        return redirect(url_for("games.memory", round_id=round_id), code=303)

    if request.form.get("action") == "ready":
        return redirect(url_for("games.memory", round_id=round_id), code=303)
    if state["status"] != "playing":
        return redirect(url_for("games.result", round_id=round_id), code=303)

    raw_answer = request.form.get("answer", "")
    values = raw_answer.split()
    if len(values) != state["difficulty"]:
        return _render_round(
            "memory",
            state,
            f"Enter exactly {state['difficulty']} whole numbers.",
            400,
        )
    try:
        answer = [int(value) for value in values]
    except ValueError:
        return _render_round(
            "memory", state, "Enter whole numbers separated by spaces.", 400
        )

    _finish_round(round_id, is_list_equal(state["sequence"], answer))
    return redirect(url_for("games.result", round_id=round_id), code=303)


@games.route("/games/guess", defaults={"round_id": None}, methods=["GET", "POST"])
@games.route("/games/guess/<round_id>", methods=["GET", "POST"])
def guess(round_id):
    if round_id is None:
        round_id, state = _get_round("guess")
        if state is None:
            return _redirect_to_selection("Choose a game to start a new round.")
        return redirect(url_for("games.guess", round_id=round_id), code=303)

    round_id, state = _get_round_by_id("guess", round_id)
    if state is None:
        return _redirect_to_selection("Choose a game to start a new round.")
    if request.method == "GET":
        if state["status"] == "complete":
            return redirect(url_for("games.result", round_id=round_id))
        return _render_round("guess", state)
    if state["status"] != "playing":
        return redirect(url_for("games.result", round_id=round_id), code=303)

    try:
        answer = int(request.form.get("answer", ""))
    except ValueError:
        return _render_round("guess", state, "Enter a whole number.", 400)
    if not 1 <= answer <= state["difficulty"]:
        return _render_round(
            "guess",
            state,
            f"Enter a number between 1 and {state['difficulty']}.",
            400,
        )

    _finish_round(round_id, compare_results(answer, state["secret_number"]))
    return redirect(url_for("games.result", round_id=round_id), code=303)


@games.route("/games/currency", defaults={"round_id": None}, methods=["GET", "POST"])
@games.route("/games/currency/<round_id>", methods=["GET", "POST"])
def currency(round_id):
    if round_id is None:
        round_id, state = _get_round("currency")
        if state is None:
            return _redirect_to_selection("Choose a game to start a new round.")
        return redirect(url_for("games.currency", round_id=round_id), code=303)

    round_id, state = _get_round_by_id("currency", round_id)
    if state is None:
        return _redirect_to_selection("Choose a game to start a new round.")
    if request.method == "GET":
        if state["status"] == "complete":
            return redirect(url_for("games.result", round_id=round_id))
        return _render_round("currency", state)
    if state["status"] != "playing":
        return redirect(url_for("games.result", round_id=round_id), code=303)

    try:
        answer = Decimal(request.form.get("answer", ""))
    except InvalidOperation:
        return _render_round("currency", state, "Enter a decimal amount.", 400)
    if not answer.is_finite() or answer < 0:
        return _render_round(
            "currency", state, "Enter a valid non-negative amount.", 400
        )

    won = is_guess_correct(
        answer,
        Decimal(state["lower"]),
        Decimal(state["upper"]),
    )
    _finish_round(round_id, won)
    return redirect(url_for("games.result", round_id=round_id), code=303)
