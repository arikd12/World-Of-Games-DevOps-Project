import json
import os
import time

import mysql.connector
from mysql.connector.errors import OperationalError

from .ScoreErrors import ScoreError


SHARED_SCORE_ID = 1
MYSQL_CONNECTION_ATTEMPTS = 5
MYSQL_CONNECTION_RETRY_DELAY_SECONDS = 1
ROUND_TTL_SECONDS = 30 * 60


def _connect():
    mysql_user = os.getenv("MYSQL_USER")
    mysql_password = os.getenv("MYSQL_PASSWORD")
    if mysql_user is None or mysql_password is None:
        raise ScoreError("MYSQL_USER and MYSQL_PASSWORD must be configured.")

    try:
        mysql_port = int(os.getenv("MYSQL_PORT", "3306"))
    except ValueError as error:
        raise ScoreError("MYSQL_PORT must be a whole number.") from error

    for attempt in range(MYSQL_CONNECTION_ATTEMPTS):
        try:
            return mysql.connector.connect(
                host=os.getenv("MYSQL_HOST", "127.0.0.1"),
                port=mysql_port,
                database=os.getenv("MYSQL_DATABASE", "games"),
                user=mysql_user,
                password=mysql_password,
                autocommit=False,
                connection_timeout=5,
            )
        except OperationalError as error:
            if attempt == MYSQL_CONNECTION_ATTEMPTS - 1:
                raise ScoreError(f"Could not connect to MySQL: {error}") from error
            time.sleep(MYSQL_CONNECTION_RETRY_DELAY_SECONDS)
        except mysql.connector.Error as error:
            raise ScoreError(f"Could not connect to MySQL: {error}") from error

    raise ScoreError("Could not connect to MySQL after retries.")


def get_score():
    connection = _connect()
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT score FROM users_scores WHERE id = %s",
            (SHARED_SCORE_ID,),
        )
        row = cursor.fetchone()
        if row is None:
            raise ScoreError(
                f"The shared score row with id {SHARED_SCORE_ID} is missing."
            )
        return int(row[0])
    except mysql.connector.Error as error:
        raise ScoreError(f"Could not read the score from MySQL: {error}") from error
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def check_score_service_ready():
    get_score()
    connection = _connect()
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute("SELECT round_id FROM game_rounds LIMIT 0")
        cursor.fetchall()
    except mysql.connector.Error as error:
        raise ScoreError("The game-round database is not ready.") from error
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def add_score(difficulty):
    if type(difficulty) is not int or not 1 <= difficulty <= 5:
        raise ValueError("difficulty must be a whole number between 1 and 5")

    points = (difficulty * 3) + 5
    connection = _connect()
    cursor = None
    try:
        connection.start_transaction()
        cursor = connection.cursor()
        cursor.execute(
            "UPDATE users_scores SET score = score + %s WHERE id = %s",
            (points, SHARED_SCORE_ID),
        )
        if cursor.rowcount != 1:
            raise ScoreError(
                f"The shared score row with id {SHARED_SCORE_ID} "
                "was not updated."
            )

        cursor.execute(
            "SELECT score FROM users_scores WHERE id = %s",
            (SHARED_SCORE_ID,),
        )
        row = cursor.fetchone()
        if row is None:
            raise ScoreError(
                f"The shared score row with id {SHARED_SCORE_ID} is missing."
            )

        connection.commit()
        return int(row[0])
    except mysql.connector.Error as error:
        try:
            connection.rollback()
        except mysql.connector.Error as rollback_error:
            raise ScoreError(
                f"Could not update the score in MySQL: {error}; "
                f"rollback also failed: {rollback_error}"
            ) from error
        raise ScoreError(f"Could not update the score in MySQL: {error}") from error
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def _round_from_row(row):
    if row is None:
        return None
    try:
        state = row[4] if isinstance(row[4], dict) else json.loads(row[4])
    except (TypeError, ValueError) as error:
        raise ScoreError("The saved game round contains invalid state.") from error
    if not isinstance(state, dict):
        raise ScoreError("The saved game round contains invalid state.")

    game_round = {
        **state,
        "round_id": row[0],
        "game": row[1],
        "difficulty": int(row[2]),
        "status": row[3],
        "won": row[5],
        "score_saved": bool(row[6]),
    }
    if row[7] is not None:
        game_round["score_after"] = int(row[7])
    return game_round


def _select_round(cursor, round_id, now):
    cursor.execute(
        """
        SELECT round_id, game, difficulty, status, state_json, won,
               score_saved, score_after
        FROM game_rounds
        WHERE round_id = %s AND last_activity >= %s
        """,
        (round_id, now - ROUND_TTL_SECONDS),
    )
    return _round_from_row(cursor.fetchone())


def create_game_round(round_id, game, difficulty, state):
    connection = _connect()
    cursor = None
    now = int(time.time())
    try:
        cursor = connection.cursor()
        cursor.execute(
            "DELETE FROM game_rounds WHERE last_activity < %s",
            (now - ROUND_TTL_SECONDS,),
        )
        cursor.execute(
            """
            INSERT INTO game_rounds
                (round_id, game, difficulty, status, state_json, won,
                 score_saved, score_after, last_activity)
            VALUES (%s, %s, %s, %s, %s, NULL, 0, NULL, %s)
            """,
            (
                round_id,
                game,
                difficulty,
                state["status"],
                json.dumps(state, separators=(",", ":"), allow_nan=False),
                now,
            ),
        )
        connection.commit()
        game_round = dict(state)
        game_round.update(
            round_id=round_id,
            game=game,
            difficulty=difficulty,
            won=None,
            score_saved=False,
        )
        return game_round
    except (TypeError, ValueError) as error:
        connection.rollback()
        raise ScoreError("The game round state could not be stored.") from error
    except mysql.connector.Error as error:
        try:
            connection.rollback()
        except mysql.connector.Error as rollback_error:
            raise ScoreError(
                f"Could not create game round: {error}; "
                f"rollback also failed: {rollback_error}"
            ) from error
        raise ScoreError(f"Could not create game round: {error}") from error
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def get_game_round(round_id):
    connection = _connect()
    cursor = None
    now = int(time.time())
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            UPDATE game_rounds
            SET last_activity = %s
            WHERE round_id = %s AND last_activity >= %s
            """,
            (now, round_id, now - ROUND_TTL_SECONDS),
        )
        game_round = _select_round(cursor, round_id, now)
        connection.commit()
        return game_round
    except mysql.connector.Error as error:
        try:
            connection.rollback()
        except mysql.connector.Error as rollback_error:
            raise ScoreError(
                f"Could not load game round: {error}; "
                f"rollback also failed: {rollback_error}"
            ) from error
        raise ScoreError(f"Could not load game round: {error}") from error
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def start_game_round(round_id):
    connection = _connect()
    cursor = None
    now = int(time.time())
    try:
        connection.start_transaction()
        cursor = connection.cursor()
        game_round = _select_round(cursor, round_id, now)
        if game_round is None:
            connection.commit()
            return None
        if game_round["status"] == "preview":
            cursor.execute(
                """
                UPDATE game_rounds
                SET status = 'playing', last_activity = %s
                WHERE round_id = %s AND status = 'preview'
                """,
                (now, round_id),
            )
            game_round["status"] = "playing"
        else:
            cursor.execute(
                "UPDATE game_rounds SET last_activity = %s WHERE round_id = %s",
                (now, round_id),
            )
        connection.commit()
        return game_round
    except mysql.connector.Error as error:
        try:
            connection.rollback()
        except mysql.connector.Error as rollback_error:
            raise ScoreError(
                f"Could not start game round: {error}; "
                f"rollback also failed: {rollback_error}"
            ) from error
        raise ScoreError(f"Could not start game round: {error}") from error
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def finish_game_round(round_id, won):
    connection = _connect()
    cursor = None
    now = int(time.time())
    try:
        connection.start_transaction()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT round_id, game, difficulty, status, state_json, won,
                   score_saved, score_after
            FROM game_rounds
            WHERE round_id = %s AND last_activity >= %s
            FOR UPDATE
            """,
            (round_id, now - ROUND_TTL_SECONDS),
        )
        game_round = _round_from_row(cursor.fetchone())
        if game_round is None:
            connection.commit()
            return None
        cursor.execute(
            "UPDATE game_rounds SET last_activity = %s WHERE round_id = %s",
            (now, round_id),
        )
        if game_round["status"] != "playing":
            connection.commit()
            return game_round

        score_after = None
        score_saved = False
        if won:
            points = (game_round["difficulty"] * 3) + 5
            cursor.execute(
                "UPDATE users_scores SET score = score + %s WHERE id = %s",
                (points, SHARED_SCORE_ID),
            )
            if cursor.rowcount != 1:
                raise ScoreError(
                    f"The shared score row with id {SHARED_SCORE_ID} "
                    "was not updated."
                )
            cursor.execute(
                "SELECT score FROM users_scores WHERE id = %s",
                (SHARED_SCORE_ID,),
            )
            score_row = cursor.fetchone()
            if score_row is None:
                raise ScoreError(
                    f"The shared score row with id {SHARED_SCORE_ID} is missing."
                )
            score_after = int(score_row[0])
            score_saved = True

        cursor.execute(
            """
            UPDATE game_rounds
            SET status = 'complete', won = %s, score_saved = %s,
                score_after = %s, last_activity = %s
            WHERE round_id = %s
            """,
            (won, score_saved, score_after, now, round_id),
        )
        connection.commit()
        game_round.update(
            status="complete",
            won=won,
            score_saved=score_saved,
            last_activity=now,
        )
        if score_saved:
            game_round["score_after"] = score_after
        return game_round
    except ScoreError:
        connection.rollback()
        raise
    except mysql.connector.Error as error:
        try:
            connection.rollback()
        except mysql.connector.Error as rollback_error:
            raise ScoreError(
                f"Could not finish game round: {error}; "
                f"rollback also failed: {rollback_error}"
            ) from error
        raise ScoreError(f"Could not finish game round: {error}") from error
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()
