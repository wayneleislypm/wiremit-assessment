# Wiremit Transfer Service

Graduate Trainee Engineering Practical Assessment. The service records USD transfers to registered recipients, retrieves and lists transfers, and cancels pending transfers. PostgreSQL also supports three operational reports.

FastAPI runs on Python 3.11 with Uvicorn. It validates requests, calculates fees with `Decimal`, and uses parameterized SQL through Psycopg 3. PostgreSQL 16 stores the data and enforces ownership and monetary constraints. Docker Compose runs both services and publishes only the API on the host loopback interface.

## Prerequisites and quick start

Install Git and start Docker Desktop with Docker Compose v2. Run the following commands in PowerShell 7. The application and tests can run in containers, so host Python is optional.

```powershell
git clone https://github.com/wayneleislypm/wiremit-assessment.git
cd wiremit-assessment
Copy-Item .env.example .env
docker compose up --build
```

Open [Swagger UI](http://localhost:8000/docs) or check [API health](http://localhost:8000/health). The API starts after PostgreSQL becomes healthy. The example environment values are for local development.

## Engineering priorities

The service prioritizes financial correctness through exact decimal arithmetic and explicit rounding. PostgreSQL enforces recipient ownership and monetary constraints, and a single conditional update makes cancellation atomic. Automated tests exercise both fee calculation and PostgreSQL-backed API behavior. Pinned dependencies, Compose initialization, and a dedicated CI database make setup and verification repeatable.

## API

The base URL is `http://localhost:8000`. Use `Content-Type: application/json` for the POST request.

| Endpoint | Example request | Main responses |
| --- | --- | --- |
| `GET /health` | `GET /health`, no body | `200` with `{"status":"ok"}` when PostgreSQL answers `SELECT 1`, or `503` when unavailable |
| `POST /transfers` | `{"customerId":1,"recipientId":1,"amount":"100.50"}` | `201` with the new `PENDING` transfer, or `400` for invalid input, a missing customer or recipient, or a recipient owned by another customer |
| `GET /transfers/{id}` | `GET /transfers/11` | `200` with the transfer, `404` for an unknown transfer, or `400` for an invalid ID |
| `PATCH /transfers/{id}/cancel` | `PATCH /transfers/11/cancel`, no body | `200` with the cancelled transfer, `409` if the transfer is no longer pending, `404` for an unknown transfer, or `400` for an invalid ID |
| `GET /customers/{id}/transfers` | `GET /customers/1/transfers?status=PENDING` | `200` with an array, including `[]` when no transfers match, `404` for an unknown customer, or `400` for an invalid ID or status |

The list endpoint accepts optional, case-sensitive statuses `PENDING`, `PAID`, `FAILED`, and `CANCELLED`. It sorts by `createdAt` descending, then by ID descending. POST IDs must be positive JSON integers. Example IDs assume matching records exist. The demo below looks up a seeded recipient and captures the new transfer ID.

## Money and transfer rules

- The amount must be finite, between USD 10.00 and USD 1,000.00 inclusive, and have at most two decimal places. The API accepts a JSON number or a decimal string.
- The fee is 3% of the amount with a USD 2.00 minimum, rounded to two decimal places with `ROUND_HALF_UP`. The total is the amount plus the rounded fee. For USD 100.50, the fee is USD 3.02 and the total is USD 103.52.
- Python uses `Decimal` from request parsing through calculation. PostgreSQL uses `NUMERIC(6, 2)`. The API returns `amount`, `fee`, and `total` as two-decimal JSON strings, such as `"103.52"`.
- A composite foreign key on `(customer_id, recipient_id)` guarantees recipient ownership. Cancellation uses one conditional update that changes only a `PENDING` transfer, so concurrent cancellation requests cannot both succeed.

## Database and reports

[schema.sql](schema.sql) defines `customers`, `recipients`, and `transfers`. Each recipient belongs to one customer. A transfer references that customer-recipient pair and stores money, status, and a timezone-aware `created_at`. The database checks the amount range, fee, total, and valid statuses.

[seed.sql](seed.sql) adds 3 fictional customers, 4 recipients, and 10 transfers with mixed statuses and relative dates. An empty database volume runs the schema first and the seed second. With the stack running, use the database service's configured credentials to run all three reports.

```powershell
Get-Content -Raw queries.sql | docker compose exec -T db sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -'
```

[queries.sql](queries.sql) lists pending transfers older than one hour, ranks customers by monthly transfer amount and shows their total fees, and lists customers who have never sent a transfer. Monthly reporting includes only `PAID` transfers whose `created_at` falls within the current UTC calendar month. Customers with no qualifying paid transfers are omitted from that report.

## Tests and CI

Run this block from the repository root with Compose running and the default development values from `.env.example`. It creates the dedicated `wiremit_test` database if needed and reuses it on later runs. Each database-backed case creates and removes its own schema. The one-off API container mounts the tests and schema from the checkout.

```powershell
$testDbExists = docker compose exec -T db sh -c 'psql -XAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -c "SELECT 1 FROM pg_database WHERE datname = ''wiremit_test''"'
if ($LASTEXITCODE -ne 0) { throw 'Could not check the test database.' }
if ($testDbExists -ne '1') {
    docker compose exec -T db sh -c 'createdb -U "$POSTGRES_USER" wiremit_test'
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the test database.' }
}
$testUrl = 'postgresql://wiremit:wiremit_local_only@db:5432/wiremit_test'
docker compose run --rm -T -e "TEST_DATABASE_URL=$testUrl" -v "${PWD}/tests:/app/tests:ro" -v "${PWD}/schema.sql:/app/schema.sql:ro" api python -m pytest -p no:cacheprovider
```

If you changed the local database credentials, update the test URL to match. Database-backed tests skip when `TEST_DATABASE_URL` is unset. The full local verification run passed all 40 cases against PostgreSQL 16, with one Starlette warning about its HTTPX TestClient integration.

[GitHub Actions](.github/workflows/ci.yml) runs the full suite on pushes and pull requests with Ubuntu, Python 3.11, and a dedicated PostgreSQL 16 service database. CI explicitly sets `TEST_DATABASE_URL` and fails before pytest if it is missing or empty. The workflow passed local validation with actionlint. The [GitHub-hosted Tests workflow](https://github.com/wayneleislypm/wiremit-assessment/actions/runs/48788142150) completed successfully for commit `e25e685`.

## Persistence

`docker compose down` removes the project containers and keeps the named PostgreSQL volume. `docker compose down -v` also deletes the volume and all databases in it. Use `-v` only to intentionally reset disposable local data. The next startup recreates the schema and seed data. Local verification confirmed that recreating the containers with the volume kept preserved a cancelled transfer without duplicating the seed.

## Assessment status and production work

All four implementation tasks are complete, and the Task 5 presentation walkthrough is documented below. Local verification covered Docker Compose startup, database persistence, API behavior, SQL reports, and all 40 automated tests. The GitHub Actions Tests workflow also completed successfully.

Future production work includes authentication and authorization, pagination, connection pooling, idempotent creation, payment execution and reconciliation for `PAID` and `FAILED` transitions, versioned migrations, and observability through logs, metrics, and traces.

## Presentation walkthrough

Complete the `.env` setup above first. If the quick-start stack is using port 8000, stop it with `docker compose down`. The walkthrough uses a unique Compose project name and a fresh volume.

```powershell
$demoProject = 'wiremit-demo-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
docker compose -p $demoProject up --build -d --wait
if ($LASTEXITCODE -ne 0) { throw 'Compose startup failed.' }
$api = 'http://localhost:8000'
$health = $null
for ($attempt = 0; $attempt -lt 15; $attempt++) {
    try {
        $health = Invoke-RestMethod "$api/health" -NoProxy -TimeoutSec 3
        break
    } catch {
        Start-Sleep -Seconds 2
    }
}
if ($health.status -ne 'ok') { throw 'The API did not become healthy.' }
$health

$pair = docker compose -p $demoProject exec -T db sh -c 'psql -XAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT customer_id, id FROM recipients ORDER BY id LIMIT 1"'
if ($LASTEXITCODE -ne 0 -or -not $pair) { throw 'Could not find a seeded recipient.' }
$customerId, $recipientId = $pair -split '\|'
$request = @{ customerId = [int]$customerId; recipientId = [int]$recipientId; amount = '100.50' }
$transfer = Invoke-RestMethod "$api/transfers" -NoProxy -Method Post -ContentType 'application/json' -Body ($request | ConvertTo-Json)
$transfer
Invoke-RestMethod "$api/transfers/$($transfer.id)" -NoProxy

$request.amount = '9.99'
(Invoke-WebRequest "$api/transfers" -NoProxy -Method Post -ContentType 'application/json' -Body ($request | ConvertTo-Json) -SkipHttpErrorCheck).StatusCode

Invoke-RestMethod "$api/transfers/$($transfer.id)/cancel" -NoProxy -Method Patch
(Invoke-WebRequest "$api/transfers/$($transfer.id)/cancel" -NoProxy -Method Patch -SkipHttpErrorCheck).StatusCode

Get-Content -Raw queries.sql | docker compose -p $demoProject exec -T db sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -'
docker compose -p $demoProject down
```

The invalid amount returns `400`. The first cancellation returns a `CANCELLED` transfer and the second returns `409`. The final `down` keeps the demo data in the named volume.
