import os
import time

import mysql.connector
from mysql.connector.errors import OperationalError


SHARED_SCORE_ID = 1
MYSQL_CONNECTION_ATTEMPTS = 5
MYSQL_CONNECTION_RETRY_DELAY_SECONDS = 1


class ScoreError(Exception):
    """Raised when the saved score cannot be read or updated."""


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
