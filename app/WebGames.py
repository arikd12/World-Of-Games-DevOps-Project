import secrets
import threading
import time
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
from .ScoreClient import add_score
from .ScoreErrors import ScoreError


games = Blueprint("games", __name__)
ROUND_TTL_SECONDS = 30 * 60
ROUND_LOCK = threading.RLock()
ROUND_STORE = {}

GAME_TITLES = {
    "memory": "Memory Game",
    "guess": "Guess Game",
    "currency": "Currency Roulette",
}


def _purge_expired_rounds(now):
    expired_ids = [
        round_id
        for round_id, state in ROUND_STORE.items()
        if now - state["last_activity"] > ROUND_TTL_SECONDS
    ]
    for round_id in expired_ids:
        del ROUND_STORE[round_id]


def _copy_round(state):
    copied = dict(state)
    if "sequence" in copied:
        copied["sequence"] = list(copied["sequence"])
    return copied


def _public_round(game, state):
    public = {
        "difficulty": state["difficulty"],
        "status": state["status"],
    }
    if game == "memory" and state["status"] == "preview":
        public["sequence"] = list(state["sequence"])
    if game == "currency" and state["status"] == "playing":
        public["usd_amount"] = state["usd_amount"]
    if "won" in state:
        public["won"] = state["won"]
        public["score_saved"] = state.get("score_saved", False)
        if "score_after" in state:
            public["score_after"] = state["score_after"]
    return public


def _get_round_by_id(game, round_id):
    if not round_id:
        return None, None

    now = time.monotonic()
    with ROUND_LOCK:
        _purge_expired_rounds(now)
        state = ROUND_STORE.get(round_id)
        if state is None or (game is not None and state["game"] != game):
            return None, None
        state["last_activity"] = now
        return round_id, _copy_round(state)


def _get_round(game):
    round_id = session.get("round_ids", {}).get(game)
    return _get_round_by_id(game, round_id)


def _create_round(game, difficulty):
    state = {
        "game": game,
        "difficulty": difficulty,
        "status": "preview" if game == "memory" else "playing",
        "last_activity": time.monotonic(),
    }

    if game == "memory":
        state["sequence"] = generate_sequence(difficulty)
    elif game == "guess":
        state["secret_number"] = generate_number(difficulty)
    else:
        usd_amount, lower, upper = prepare_round(difficulty)
        state["usd_amount"] = usd_amount
        state["lower"] = lower
        state["upper"] = upper

    round_id = secrets.token_urlsafe(32)
    now = time.monotonic()
    round_ids = dict(session.get("round_ids", {}))
    previous_round_id = round_ids.get(game)
    with ROUND_LOCK:
        _purge_expired_rounds(now)
        if previous_round_id:
            previous_state = ROUND_STORE.get(previous_round_id)
            if previous_state and previous_state["status"] not in (
                "scoring",
                "complete",
            ):
                del ROUND_STORE[previous_round_id]
        ROUND_STORE[round_id] = state

    round_ids[game] = round_id
    session["round_ids"] = round_ids
    return round_id


def _finish_round(round_id, won):
    now = time.monotonic()
    with ROUND_LOCK:
        _purge_expired_rounds(now)
        state = ROUND_STORE.get(round_id)
        if state is None:
            return None
        if state["status"] in ("complete", "scoring"):
            return _copy_round(state)
        state["last_activity"] = now
        if not won:
            state["status"] = "complete"
            state["won"] = False
            return _copy_round(state)

        state["status"] = "scoring"
        difficulty = state["difficulty"]

    try:
        score_after = add_score(difficulty)
    except ScoreError as error:
        current_app.logger.error("Could not save a web game score: %s", error)
        score_saved = False
        score_after = None
    else:
        score_saved = True

    with ROUND_LOCK:
        state = ROUND_STORE.get(round_id)
        if state is None:
            return None
        state["status"] = "complete"
        state["won"] = True
        state["score_saved"] = score_saved
        if score_saved:
            state["score_after"] = score_after
        state["last_activity"] = time.monotonic()
        return _copy_round(state)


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
        round_id = _create_round(game, difficulty)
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
    if state["status"] not in ("scoring", "complete"):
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
        if state["status"] in ("scoring", "complete"):
            return redirect(url_for("games.result", round_id=round_id))
        return _render_round("memory", state)

    if state["status"] == "preview":
        if request.form.get("action") != "ready":
            return _render_round(
                "memory", state, "Select when you are ready to enter the sequence.", 400
            )
        with ROUND_LOCK:
            stored_state = ROUND_STORE.get(round_id)
            if stored_state is not None and stored_state["status"] == "preview":
                stored_state["status"] = "playing"
                stored_state["last_activity"] = time.monotonic()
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
        if state["status"] in ("scoring", "complete"):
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
        if state["status"] in ("scoring", "complete"):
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

    won = is_guess_correct(answer, state["lower"], state["upper"])
    _finish_round(round_id, won)
    return redirect(url_for("games.result", round_id=round_id), code=303)
