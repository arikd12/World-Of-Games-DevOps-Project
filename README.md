# World of Games

A Python game collection with a command-line interface, a Flask web interface,
and a Selenium end-to-end browser test.

## Components

- `app/MainGame.py` and `app/Live.py` start the console game flow and dispatch
  to the games.
- `app/MemoryGame.py`, `app/GuessGame.py`, and
  `app/CurrencyRouletteGame.py` implement the games.
- `app/WebGames.py` handles game selection, server-side rounds, validation,
  results, and score updates.
- `app/Score.py` reads and updates the shared score in MySQL.
- `app/MainGames.py` serves the introduction, game selection, and three game
  pages. It reads and updates the shared score through the score service API.
- `app/MainScores.py` exposes the internal score API backed by MySQL.
- `tests/e2e.py` uses Selenium to exercise game selection, game outcomes, and
  score persistence in an isolated test stack.

## Dependencies

- Python 3.8 or later.
- Flask (`Flask>=2.3`) for the game and score services.
- Alembic (`alembic>=1.13`) and SQLAlchemy (`SQLAlchemy>=2.0,<3`) for schema
  migrations.
- MySQL Connector/Python (`mysql-connector-python>=8.4`) for score persistence.
- Selenium (`selenium>=4.0`) for the browser test; Chrome must be installed.
- Currency Roulette may require internet access.

Install the Python dependencies from the project root:

```powershell
py -m pip install -r requirements.txt
```

The games otherwise use Python's standard library.

## Configuration and score storage

MySQL is the only source of truth for scores. Docker Compose starts separate
games and score services alongside MySQL 8.4. The games image serves the web
interface; the score service alone connects to MySQL and exposes an internal
HTTP API on the Compose network. MySQL stores the score in schema `games` and
table `users_scores`. The table's `id` primary key identifies the shared total
row (`id = 1`); `score` stores its non-negative
total. Wins use an atomic increment in a transaction so concurrent updates are
not lost. MySQL's `MYSQL_DATABASE` setting creates the empty `games` schema;
no manual database or table setup is required.

On a fresh volume, MySQL creates the empty `games` schema from
`MYSQL_DATABASE`; its health check verifies that schema is accessible.
Initialization then runs in order: database readiness and schema preparation,
the `migrate` service runs `alembic upgrade head`, `initialize-score` inserts
the shared row at `0` only if it is missing, and finally the score application
starts. Test data is seeded separately after migrations.

Create a `.env` file in the project root with local development credentials
(the file is ignored by Git):

```text
MYSQL_ROOT_PASSWORD=replace_with_a_local_root_password
MYSQL_PASSWORD=replace_with_a_local_app_password
```

The application user defaults to `games_app`; set `MYSQL_USER` in `.env` if you
want a different name. The database data is stored in the `mysql-data` named
volume and survives image rebuilds and normal container recreation. Use
`docker compose down -v` only when you intend to delete that database data.
The score service connects to the database using service hostname `mysql`.
Compose waits for the database health check before migrating and initializing
the score, then waits for the score API health check before starting the games
service. The games service contacts the score API at `http://scores:5000`.

## Start the console game

Start the database, migrations, and shared-score initialization from the
project root, then configure the host process to connect to MySQL:

```powershell
docker compose up -d initialize-score
$env:MYSQL_HOST = "127.0.0.1"
$env:MYSQL_PORT = "3306"
$env:MYSQL_DATABASE = "games"
$env:MYSQL_USER = "games_app"
$env:MYSQL_PASSWORD = "<the MYSQL_PASSWORD value from .env>"
py -m app.MainGame
```

The games web interface can also be run directly on the host while Compose is
running its score service:

```powershell
docker compose up --build -d scores
$env:SCORE_SERVICE_URL = "http://127.0.0.1:5001"
py -m app.MainGames
```

The score API is exposed only on host loopback port `5001` for local
development; service-to-service traffic uses the Compose network. Open
`http://127.0.0.1:5000/` for the introduction page, then choose a game and
difficulty. Each game has its own page, followed by a result page that reports
the outcome and the persisted shared score. Memory Game shows its sequence for
0.7 seconds, removes the preview from the page, and then presents the answer
form. The server keeps the authoritative round state and validates every
answer. Active rounds and their secrets are stored server-side in MySQL, not in
process memory or the browser session. Each round has an opaque ID, and
finishing a round and updating its score happen in one database transaction;
refreshing the result or resubmitting its answer cannot award points twice,
even if a game container is replaced.
Currency Roulette reports an exchange-rate API failure and cancels the round if
it cannot retrieve a current rate.

## Start the Docker service

After creating `.env`, run:

```powershell
docker compose up --build -d
```

Open `http://localhost:8777/` for the introduction page. Use the game-selection
page to choose one of the three games and a difficulty. Compose waits for MySQL
readiness, completes the migration and score initialization, and then starts
the games service after the score API is healthy. Stop the containers while
preserving the database with:

```powershell
docker compose down
```

The score image is tagged `docker.io/arikd12/world-of-games-scores:latest` and
the games image is tagged `docker.io/arikd12/world-of-games-games:latest` for
publishing to Docker Hub. Use Docker Compose to run the services together; the
startup command is recorded in `docker-run-command.txt`.

## Kubernetes deployment with Helm

The chart in `helm/world-of-games` deploys the games web application, the
internal score API, and MySQL 8.4 in the cluster. MySQL runs as a single-replica
StatefulSet with a persistent volume claim (8 GiB by default); its data is
preserved across pod restarts and normal Helm upgrades. A dedicated, release-
revision-scoped Job runs Alembic migrations and initializes the shared score;
the score service readiness check includes the migrated round table, and the
games readiness check requires the score API, so traffic is not served before
the database is ready. Migrations do not run in application replicas. A
cluster StorageClass capable of provisioning `ReadWriteOnce` volumes is
required.

Active game state, including answers, is kept in MySQL and is never placed in
the browser session. The memory sequence is shown only during its preview;
guess and currency answers remain server-side. Score updates and round
completion use a single transaction with a row lock, making retries safe across
game-pod replacements.

Database passwords are not stored in the chart. Before installing, provision
the Secret `world-of-games-db` in the release namespace with the keys
`mysql-root-password` and `mysql-password`, and `world-of-games-app` with the
key `flask-secret-key`. Use a stable, randomly generated Flask key from your
secret store so browser sessions remain valid across game-pod replacements.
For example, after loading the three environment variables from your secured
secret store:

```powershell
kubectl create namespace world-of-games
kubectl -n world-of-games create secret generic world-of-games-db `
  --from-literal=mysql-root-password="$env:MYSQL_ROOT_PASSWORD" `
  --from-literal=mysql-password="$env:MYSQL_PASSWORD"
kubectl -n world-of-games create secret generic world-of-games-app `
  --from-literal=flask-secret-key="$env:FLASK_SECRET_KEY"
```

The Secret name and key names can be changed through the `database` values.
Do not put password values in `values.yaml` or commit them to source control.
Install and wait for the full player flow to become available:

```powershell
helm upgrade --install world-of-games .\helm\world-of-games `
  --namespace world-of-games --wait --timeout 10m
kubectl -n world-of-games get pods,pvc,services
kubectl -n world-of-games port-forward service/world-of-games-games 8777:80
```

Open `http://127.0.0.1:8777/` to play. The games service defaults to internal
`ClusterIP`; set `games.service.type=LoadBalancer` at install time if the
cluster provides external load balancers. The score API and MySQL remain
cluster-internal. Configure `mysql.persistence.storageClass` and
`mysql.persistence.size` to match the target cluster. The MySQL PVC is
intentionally retained when the Helm release is removed; delete it only when
you intend to permanently remove the stored scores.

Image repositories and tags, container and Service ports, and database/score
service endpoints are configurable in `values.yaml`. For example, set
`games.image.repository`, `games.image.tag`, `games.containerPort`,
`games.service.port`, `scores.image.repository`, `scores.image.tag`,
`scores.containerPort`, `scores.service.port`, and `database.host` when
installing or upgrading. To use an existing MySQL instance instead of the
bundled StatefulSet, set `mysql.enabled=false` and `database.host` to its
address; the migration Job will use the configured database port and Secret.

## Jenkins pipeline

`Jenkinsfile` builds both images with a build-number/commit tag, starts a
uniquely named test stack, and pushes images only after the Selenium tests
pass. The build agent needs Docker Engine with Docker Compose v2. Test fixtures
are copied into separate test-only images, so the daemon does not need bind
mount access to the Jenkins workspace. Configure a Jenkins
username/password credential with ID `dockerhub-credentials` for Docker Hub.
Set the optional `FORCE_TEST_FAILURE` build parameter only when verifying that
a failed test blocks publication and still runs cleanup.
The pipeline uses Compose service addresses (`games`, `scores`, and `selenium`)
inside the test network rather than container-local `localhost`. In the CI
stack, the score API is published on host port `8777` and the games interface
on `8778`; cleanup removes only that build's test volume and containers.

## Run the isolated browser test

The test Compose override uses a fresh, uniquely named project and MySQL
volume, then seeds the score row to `100`. Test-only game and score server
images expose markers that the Selenium test checks before playing. The game
image supplies deterministic random values and a fixed exchange rate; the
normal game image and Compose configuration continue to use normal randomness
and the live exchange-rate API. The browser test checks game/difficulty
selection, all three game pages, wins, a loss, invalid input, score updates,
result refresh idempotence, and that the browser score matches the score
service's value from MySQL.

With Chrome installed, run these commands from the project root in
PowerShell:

```powershell
py -m pip install -r requirements.txt
$testProject = "world-of-games-test-$PID-$([guid]::NewGuid().ToString('N'))"
$composeArgs = @("-p", $testProject, "-f", "docker-compose.yml", "-f", "docker-compose.test.yml")
$testExitCode = 0
try {
  docker compose -f docker-compose.yml build games scores
  if ($LASTEXITCODE -ne 0) { $testExitCode = $LASTEXITCODE }

  if ($testExitCode -eq 0) {
    docker compose @composeArgs build games scores
    if ($LASTEXITCODE -ne 0) { $testExitCode = $LASTEXITCODE }
  }

  if ($testExitCode -eq 0) {
    docker compose @composeArgs up --detach --no-build --wait --wait-timeout 180 games scores selenium
    if ($LASTEXITCODE -ne 0) { $testExitCode = $LASTEXITCODE }
  }

  if ($testExitCode -eq 0) {
    py tests\e2e.py
    $testExitCode = $LASTEXITCODE
  }
} finally {
  docker compose @composeArgs down -v
  if ($testExitCode -eq 0 -and $LASTEXITCODE -ne 0) {
    $testExitCode = $LASTEXITCODE
  }
}
if ($testExitCode -ne 0) { exit $testExitCode }
```

This only removes the unique test project and its volume; it does not touch
the normal Compose database. The test requires Chrome/ChromeDriver and exits
with status `0` on success or nonzero on failure.
