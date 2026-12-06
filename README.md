# World of Games

A Python games and scoring system with a Flask web interface, a MySQL-backed
score API, and browser-based end-to-end tests.

## System components

| Component | Responsibility |
| --- | --- |
| Games service (`app/MainGames.py`, `app/WebGames.py`) | Serves the game UI, validates answers, and calls the score service. Game answers stay server-side; the browser session contains only opaque round IDs. |
| Score service (`app/MainScores.py`, `app/Score.py`) | Reads and updates the shared score in MySQL and stores active rounds. It exposes `/api/score` and internal round-state endpoints. |
| MySQL 8.4 | Source of truth for the shared score and active game rounds. The database is `games`; score row `id = 1` is the shared total. |
| Migration job/service | Runs `alembic upgrade head` to create or update the database schema. It runs once per deployment, not in every application replica. |
| Score initialization | Inserts the shared score row if it does not exist; it does not reset an existing score. |
| Selenium tests | Exercise game selection, outcomes, score persistence, and result-refresh idempotency against an isolated test stack. |

Game rounds and their secret answers are stored in MySQL, not process memory or
browser storage. Awarding points and completing a round happen in one database
transaction, so retrying a submission or replacing a game container does not
award points twice. The Memory Game sequence is shown only during its preview;
Guess and Currency Roulette answers are not sent to the browser.

## Settings and database initialization

Install dependencies for local Python tests with:

```powershell
py -m pip install -r requirements.txt
```

Docker Compose reads these settings from a project-root `.env` file:

| Setting | Required | Default / purpose |
| --- | --- | --- |
| `MYSQL_ROOT_PASSWORD` | Yes | MySQL root password. |
| `MYSQL_PASSWORD` | Yes | Password for the application user. |
| `MYSQL_USER` | No | Application user; defaults to `games_app`. |
| `SCORE_INITIAL_VALUE` | No | Initial shared score; defaults to `0`. |
| `GAMES_HOST_PORT` | No | Host port for the games UI; defaults to `8777`. |
| `SCORES_HOST_PORT` | No | Loopback-only host port for the score API; defaults to `5001`. |

Use strong local credentials, keep `.env` out of source control, and do not
put passwords in application code or image definitions. Compose supplies the
internal service settings: games uses `SCORE_SERVICE_URL=http://scores:5000`,
and scores connects to MySQL using `MYSQL_HOST=mysql`, `MYSQL_PORT=3306`,
`MYSQL_DATABASE=games`, `MYSQL_USER`, and `MYSQL_PASSWORD`. The application
ports default to `5000`. `GAMES_PORT` and `SCORES_PORT` override the listen
ports when running the applications directly; if changing them in containers,
update the container ports and service mappings as well.

On a fresh MySQL volume, MySQL creates the `games` database. Startup then
waits for MySQL, runs the `migrate` service (`alembic upgrade head`), and runs
`initialize-score` to insert score row `id = 1` if missing. The score service
starts after initialization, and the games service starts after the score
service health check succeeds. Alembic manages both the score table and the
`game_rounds` table.

## Start locally and view the score

Create a project-root `.env` with strong database credentials (replace the
placeholders; do not include angle brackets), then start the complete stack:

```dotenv
MYSQL_ROOT_PASSWORD=replace-with-a-strong-root-password
MYSQL_PASSWORD=replace-with-a-strong-app-password
```

```powershell
docker compose up --build -d
docker compose ps
```

Open `http://localhost:8777/` to play. The current score appears on the home
page and game result page. To read the score API directly from the host:

```powershell
Invoke-RestMethod http://127.0.0.1:5001/api/score
```

The score API is bound to host loopback only; service-to-service traffic uses
the private Compose network. For local application development, the games
service can be run directly with `SCORE_SERVICE_URL` set to the host score API,
and `GAMES_PORT`/`SCORES_PORT` configure the Flask listen ports.

## Tests

Run the unit and API tests from the project root:

```powershell
py -m unittest discover -s tests -p "test_*.py"
```

The browser test uses deterministic test images, a fresh MySQL volume seeded
to `100`, and a Selenium container. Docker Compose cleans up only the uniquely
named test stack in the following PowerShell workflow; the normal development
database is not touched:

```powershell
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
    docker compose @composeArgs exec -T `
      -e APPLICATION_URL=http://games:5000 `
      -e SCORE_SERVICE_URL=http://scores:5000 `
      -e SELENIUM_REMOTE_URL=http://selenium:4444/wd/hub `
      games python /service/tests/e2e.py
    $testExitCode = $LASTEXITCODE
  }
} finally {
  docker compose @composeArgs down --volumes --remove-orphans
  if ($testExitCode -eq 0 -and $LASTEXITCODE -ne 0) {
    $testExitCode = $LASTEXITCODE
  }
}
if ($testExitCode -ne 0) { exit $testExitCode }
```

## Diagnose and stop the local environment

Check service health and recent logs:

```powershell
docker compose ps -a
docker compose logs --tail=100 mysql migrate initialize-score
docker compose logs --tail=100 scores
docker compose logs --tail=100 games
```

The `migrate` and `initialize-score` containers normally exit successfully
after setup. A nonzero exit indicates startup failed; inspect those logs
before restarting. The score service exposes `/health` for process health and
`/ready` for database/schema readiness. A `503` from the games home page
usually means the score service is unavailable or not ready. Check
`docker compose ps`, the score and migration logs, and then retry
`Invoke-RestMethod http://127.0.0.1:5001/api/score`.

To pause the containers while keeping them, use `docker compose stop`; resume
with `docker compose start`. To remove the containers and network while
preserving scores, use:

```powershell
docker compose down
```

Only use `docker compose down --volumes` when you intentionally want to delete
the MySQL data.

## Jenkins pipeline

The Jenkins agent needs Docker Engine and Docker Compose v2. Configure the
Docker Hub username/password credential with ID `dockerhub-credentials`.
The pipeline uses a unique Compose project and random test database
credentials for each build.

1. **Build** creates the games and score images, plus separate deterministic
   test images, using a build-number/commit tag.
2. **Run** starts MySQL, migrations, score initialization, both services, and
   Selenium; it waits for readiness.
3. **Test** runs `tests/e2e.py` against Compose service names
   (`games`, `scores`, and `selenium`). The `FORCE_TEST_FAILURE` parameter is
   only for checking failure reporting and publish gating.
4. **Publish** logs in with the Jenkins credential and pushes the two normal
   images only after tests pass.
5. **Cleanup** collects logs on failures and removes only that build's
   containers, network, and test volume.

## Kubernetes deployment with Helm

The chart at `helm/world-of-games` deploys the games service, internal score
service, and (by default) MySQL 8.4. MySQL uses a single-replica StatefulSet
and persistent volume claim (8 GiB by default); a cluster StorageClass that
supports `ReadWriteOnce` is required. A revision-scoped migration Job applies
Alembic migrations and initializes the score. Score readiness checks the
migrated database, and games readiness checks the score API before serving
traffic.

Before install, create the database Secret and shared Flask session-key Secret
in the target namespace. Load these environment variables from a secure secret
store; use a stable, randomly generated Flask key so sessions remain valid
across replicas and pod replacements:

```powershell
kubectl create namespace world-of-games
kubectl -n world-of-games create secret generic world-of-games-db `
  --from-literal=mysql-root-password="$env:MYSQL_ROOT_PASSWORD" `
  --from-literal=mysql-password="$env:MYSQL_PASSWORD"
kubectl -n world-of-games create secret generic world-of-games-app `
  --from-literal=flask-secret-key="$env:FLASK_SECRET_KEY"
```

Install and check the resources:

```powershell
helm upgrade --install world-of-games .\helm\world-of-games `
  --namespace world-of-games --wait --timeout 10m
kubectl -n world-of-games get pods,jobs,pvc,services
kubectl -n world-of-games port-forward service/world-of-games-games 8777:80
```

Then open `http://127.0.0.1:8777/`. To query the score API separately, run in
another terminal:

```powershell
kubectl -n world-of-games port-forward service/world-of-games-scores 5001:5000
Invoke-RestMethod http://127.0.0.1:5001/api/score
```

Image repositories/tags, container and Service ports, database connection
settings, score-service URL, and persistence size/storage class are
configurable in `values.yaml`. For an existing MySQL instance, set
`mysql.enabled=false` and `database.host` to its address; the migration Job
uses the configured database port and Secret. The game Service defaults to
`ClusterIP`; use `games.service.type=LoadBalancer` only when the cluster
provides an external load balancer.

For diagnosis, use `kubectl -n world-of-games get pods,jobs,pvc,services`,
`kubectl -n world-of-games describe pod <pod-name>`, and
`kubectl -n world-of-games logs job/<migration-job-name>`. A pending MySQL
pod usually points to a missing/unprovisionable PVC; a failed migration job
usually indicates database connectivity, Secret, or schema permissions.

To stop the release while preserving MySQL data:

```powershell
helm uninstall world-of-games --namespace world-of-games
```

The MySQL PVC is retained when the release is removed. Delete it only when
you intentionally want to permanently remove the stored scores and rounds.
