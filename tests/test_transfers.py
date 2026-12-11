import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app.database import connect
from app.main import app

SCHEMA_SQL = Path(__file__).resolve().parents[1] / "schema.sql"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    test_url = os.getenv("TEST_DATABASE_URL")
    if not test_url:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated PostgreSQL test database")

    # Each test owns a new schema. Cleanup never targets an existing schema.
    namespace = f"wiremit_test_{uuid4().hex}"
    with psycopg.connect(test_url, autocommit=True, connect_timeout=3) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(namespace)))
        try:
            monkeypatch.setenv(
                "DATABASE_URL", make_conninfo(test_url, options=f"-c search_path={namespace}")
            )
            with connect() as conn:
                conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
                conn.execute(
                    """
                    INSERT INTO customers (name, email)
                    VALUES ('Nia Vale', 'nia@example.com'), ('Kofi Reed', 'kofi@example.com')
                    """
                )
                conn.execute(
                    "INSERT INTO recipients (customer_id, name) VALUES (1, 'Milo Fern'), (2, 'Eli Birch')"
                )
            with TestClient(app) as test_client:
                yield test_client
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(namespace)))


def create_transfer(client: TestClient, amount: str = "100.50") -> dict:
    response = client.post(
        "/transfers", json={"customerId": 1, "recipientId": 1, "amount": amount}
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unavailable_database(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    unavailable = make_conninfo(os.environ["DATABASE_URL"], dbname=f"missing_{uuid4().hex}")
    monkeypatch.setenv("DATABASE_URL", unavailable)

    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}


def test_create_transfer(client: TestClient) -> None:
    transfer = create_transfer(client)

    assert transfer == {
        "id": 1,
        "customerId": 1,
        "recipientId": 1,
        "amount": "100.50",
        "fee": "3.02",
        "total": "103.52",
        "status": "PENDING",
        "createdAt": transfer["createdAt"],
    }
    assert transfer["createdAt"]


@pytest.mark.parametrize(("amount", "fee"), [(10, "2.00"), (1000, "30.00")])
def test_amount_limits_are_inclusive(client: TestClient, amount: int, fee: str) -> None:
    response = client.post("/transfers", json={"customerId": 1, "recipientId": 1, "amount": amount})
    assert response.status_code == 201
    assert response.json()["fee"] == fee


@pytest.mark.parametrize(
    "amount", ["9.99", "1000.01", "100.501", "10.000", "NaN", "Infinity"]
)
def test_invalid_amount(client: TestClient, amount: str) -> None:
    response = client.post(
        "/transfers", json={"customerId": 1, "recipientId": 1, "amount": amount}
    )
    assert response.status_code == 400


@pytest.mark.parametrize(("amount", "expected_status"), [
    ("100.50", 201),
    ("10.0000000000000001", 400),
    ("10.000", 400),
])
def test_json_number_keeps_decimal_precision(
    client: TestClient, amount: str, expected_status: int
) -> None:
    response = client.post(
        "/transfers",
        content=f'{{"customerId":1,"recipientId":1,"amount":{amount}}}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == expected_status


@pytest.mark.parametrize(("customer_id", "recipient_id"), [
    (1, 2), (999, 1), (1, 999), (0, 1), (True, 1), (1, 2**63),
])
def test_invalid_ids_or_ownership(client: TestClient, customer_id: int, recipient_id: int) -> None:
    response = client.post(
        "/transfers",
        json={"customerId": customer_id, "recipientId": recipient_id, "amount": "50.00"},
    )
    assert response.status_code == 400
    assert client.get("/customers/1/transfers").json() == []


def test_malformed_json(client: TestClient) -> None:
    response = client.post(
        "/transfers", content="{", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400


def test_get_transfer(client: TestClient) -> None:
    transfer = create_transfer(client)
    response = client.get(f"/transfers/{transfer['id']}")
    assert response.status_code == 200
    assert response.json() == transfer


def test_transfer_not_found(client: TestClient) -> None:
    assert client.get("/transfers/999").status_code == 404
    assert client.patch("/transfers/999/cancel").status_code == 404
    assert client.get("/transfers/0").status_code == 400


def test_cancel_pending_transfer(client: TestClient) -> None:
    transfer = create_transfer(client)
    url = f"/transfers/{transfer['id']}/cancel"

    response = client.patch(url)
    assert response.status_code == 200
    assert response.json() == {**transfer, "status": "CANCELLED"}
    assert client.patch(url).status_code == 409


def test_cannot_cancel_paid_transfer(client: TestClient) -> None:
    transfer = create_transfer(client)
    transfer_id = transfer["id"]
    with connect() as conn:
        conn.execute("UPDATE transfers SET status = 'PAID' WHERE id = %s", (transfer_id,))

    assert client.patch(f"/transfers/{transfer_id}/cancel").status_code == 409
    assert client.get(f"/transfers/{transfer_id}").json()["status"] == "PAID"


def test_concurrent_cancellation(client: TestClient) -> None:
    transfer = create_transfer(client)
    url = f"/transfers/{transfer['id']}/cancel"
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.patch, url)
        second = pool.submit(client.patch, url)

    assert sorted([first.result().status_code, second.result().status_code]) == [200, 409]


def test_list_transfers_newest_first_and_filter_by_status(client: TestClient) -> None:
    first, second, third = [create_transfer(client) for _ in range(3)]
    with connect() as conn:
        conn.execute(
            "UPDATE transfers SET created_at = CURRENT_TIMESTAMP WHERE id IN (%s, %s)",
            (first["id"], second["id"]),
        )
        conn.execute(
            "UPDATE transfers SET created_at = CURRENT_TIMESTAMP - INTERVAL '1 day' WHERE id = %s",
            (third["id"],),
        )
    assert client.patch(f"/transfers/{first['id']}/cancel").status_code == 200

    response = client.get("/customers/1/transfers")
    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [second["id"], first["id"], third["id"]]

    filtered = client.get("/customers/1/transfers", params={"status": "CANCELLED"})
    assert filtered.status_code == 200
    assert [row["id"] for row in filtered.json()] == [first["id"]]
    assert client.get("/customers/1/transfers", params={"status": "paid"}).status_code == 400


def test_empty_or_missing_customer(client: TestClient) -> None:
    create_transfer(client)
    assert client.get("/customers/2/transfers").status_code == 200
    assert client.get("/customers/2/transfers").json() == []
    assert client.get("/customers/1/transfers", params={"status": "PAID"}).json() == []
    assert client.get("/customers/999/transfers").status_code == 404


def test_swagger_and_openapi() -> None:
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 200
        response = client.get("/openapi.json")
    assert response.status_code == 200
    spec = response.json()
    create = spec["paths"]["/transfers"]["post"]
    assert set(create["responses"]) >= {"201", "400"}
    assert "422" not in create["responses"]
    assert spec["components"]["schemas"]["Transfer"]["properties"]["fee"]["type"] == "string"
