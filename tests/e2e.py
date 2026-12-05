import json
import os
import sys
import time
import unittest
from urllib.parse import urlsplit
from urllib.request import urlopen

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.select import Select
from selenium.webdriver.support.ui import WebDriverWait


APPLICATION_URL = os.getenv("APPLICATION_URL", "http://127.0.0.1:8777").rstrip("/")
SCORE_SERVICE_URL = os.getenv("SCORE_SERVICE_URL", "http://127.0.0.1:5001").rstrip("/")
SCORE_API_URL = f"{SCORE_SERVICE_URL}/api/score"
ELEMENT_WAIT_SECONDS = 10
INITIAL_SCORE = 100
SELENIUM_REMOTE_URL = os.getenv("SELENIUM_REMOTE_URL")


def _read_json(url):
    with urlopen(url, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def _assert_test_service_url(test_case, url):
    hostname = urlsplit(url).hostname
    test_case.assertIn(
        hostname,
        ("127.0.0.1", "localhost", "::1", "games", "scores"),
        f"Refusing to run browser game tests against untrusted host {hostname!r}.",
    )


def _create_browser():
    if not SELENIUM_REMOTE_URL:
        return webdriver.Chrome()

    status_url = SELENIUM_REMOTE_URL.split("/wd/hub", 1)[0].rstrip("/") + "/status"
    deadline = time.monotonic() + 120
    last_error = None
    while time.monotonic() < deadline:
        try:
            status = _read_json(status_url)
        except OSError as error:
            last_error = error
        else:
            if status.get("value", {}).get("ready") is True:
                break
        time.sleep(1)
    else:
        raise RuntimeError(
            "Selenium browser service did not become ready."
        ) from last_error

    options = webdriver.ChromeOptions()
    return webdriver.Remote(
        command_executor=SELENIUM_REMOTE_URL,
        options=options,
    )


class SeleniumGameFlowTests(unittest.TestCase):
    def setUp(self):
        self.browser = _create_browser()
        self.wait = WebDriverWait(self.browser, ELEMENT_WAIT_SECONDS)
        self.application_url = APPLICATION_URL

    def tearDown(self):
        if hasattr(self, "browser"):
            self.browser.quit()

    def _stored_score(self):
        score = _read_json(SCORE_API_URL).get("score")
        self.assertIs(type(score), int, "Score API did not return an integer score.")
        return score

    def _assert_home_score(self, expected):
        self.browser.get(f"{self.application_url}/")
        displayed_score = self.wait.until(
            EC.visibility_of_element_located((By.ID, "score"))
        ).text.strip()
        self.assertTrue(displayed_score.isdecimal(), displayed_score)
        self.assertEqual(int(displayed_score), expected)
        self.assertEqual(self._stored_score(), expected)

    def _assert_result_score(self, expected):
        displayed_score = self.wait.until(
            EC.visibility_of_element_located((By.ID, "score"))
        ).text.strip()
        self.assertEqual(displayed_score, str(expected))
        self.assertEqual(self._stored_score(), expected)

    def _start_game(self, game, difficulty, title):
        self.browser.find_element(
            By.CSS_SELECTOR, 'nav a[href="/games"]'
        ).click()
        self.wait.until(
            lambda browser: urlsplit(browser.current_url).path.rstrip("/").endswith(
                "/games"
            )
        )
        self.browser.find_element(
            By.CSS_SELECTOR, f'input[name="game"][value="{game}"]'
        ).click()
        Select(self.browser.find_element(By.ID, "difficulty")).select_by_value(
            str(difficulty)
        )
        self.browser.find_element(
            By.CSS_SELECTOR, 'form button[type="submit"]'
        ).click()
        self.wait.until(EC.url_contains(f"/games/{game}/"))
        self.wait.until(
            EC.text_to_be_present_in_element((By.TAG_NAME, "h1"), title)
        )

    def _wait_for_result(self):
        self.wait.until(EC.url_contains("/result/"))
        self.wait.until(EC.visibility_of_element_located((By.TAG_NAME, "h1")))

    def test_isolated_game_scenarios(self):
        _assert_test_service_url(self, self.application_url)
        _assert_test_service_url(self, SCORE_SERVICE_URL)
        self.assertEqual(
            _read_json(f"{self.application_url}/__test__/ready").get("environment"),
            "isolated-game-test",
        )
        self.assertEqual(
            _read_json(f"{SCORE_SERVICE_URL}/__test__/ready").get("environment"),
            "isolated-score-test",
        )
        self.assertEqual(
            self._stored_score(),
            INITIAL_SCORE,
            "The isolated test database must start with the seeded score of 100.",
        )

        self._assert_home_score(INITIAL_SCORE)

        memory_difficulty = 2
        self._start_game("memory", memory_difficulty, "Memory Game")
        self.wait.until(
            lambda browser: browser.find_element(By.ID, "answer").is_enabled()
        )
        self.browser.find_element(By.ID, "answer").send_keys("7 11")
        self.browser.find_element(
            By.CSS_SELECTOR, "#answer-form button[type='submit']"
        ).click()
        self._wait_for_result()
        memory_score = INITIAL_SCORE + memory_difficulty * 3 + 5
        self.assertIn("You remembered the sequence!", self.browser.page_source)
        self._assert_result_score(memory_score)

        result_url = self.browser.current_url
        self.browser.refresh()
        self._wait_for_result()
        self.assertEqual(self.browser.current_url, result_url)
        self._assert_result_score(memory_score)
        self._assert_home_score(memory_score)

        guess_difficulty = 5
        self._start_game("guess", guess_difficulty, "Guess Game")
        answer = self.browser.find_element(By.ID, "answer")
        answer.clear()
        answer.send_keys("0")
        self.browser.execute_script(
            "arguments[0].form.submit();",
            answer,
        )
        invalid_message = self.wait.until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, '[role="alert"]'))
        ).text
        self.assertIn("Enter a number between 1 and 5.", invalid_message)
        self.assertEqual(self._stored_score(), memory_score)

        answer = self.browser.find_element(By.ID, "answer")
        answer.clear()
        answer.send_keys("4")
        self.browser.find_element(
            By.CSS_SELECTOR, 'form button[type="submit"]'
        ).click()
        self._wait_for_result()
        self.assertIn("That was not the right number", self.browser.page_source)
        self.assertIn("No score was added.", self.browser.page_source)
        self.assertEqual(self._stored_score(), memory_score)

        self._start_game("guess", guess_difficulty, "Guess Game")
        self.browser.find_element(By.ID, "answer").send_keys("3")
        self.browser.find_element(
            By.CSS_SELECTOR, 'form button[type="submit"]'
        ).click()
        self._wait_for_result()
        guess_score = memory_score + guess_difficulty * 3 + 5
        self.assertIn("Correct guess!", self.browser.page_source)
        self._assert_result_score(guess_score)

        result_url = self.browser.current_url
        self.browser.refresh()
        self._wait_for_result()
        self.assertEqual(self.browser.current_url, result_url)
        self._assert_result_score(guess_score)

        currency_difficulty = 4
        self._start_game("currency", currency_difficulty, "Currency Roulette")
        self.assertIn("How much is $10 in ILS?", self.browser.page_source)
        self.browser.find_element(By.ID, "answer").send_keys("20.00")
        self.browser.find_element(
            By.CSS_SELECTOR, 'form button[type="submit"]'
        ).click()
        self._wait_for_result()
        final_score = guess_score + currency_difficulty * 3 + 5
        self.assertIn(
            "Your estimate was within the allowed range!",
            self.browser.page_source,
        )
        self._assert_result_score(final_score)
        self._assert_home_score(final_score)


def main_function():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SeleniumGameFlowTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main_function()
