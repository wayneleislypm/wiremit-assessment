import json
from collections.abc import Callable, Coroutine
from decimal import Decimal
from typing import Annotated, Any

import psycopg
from fastapi import FastAPI, HTTPException, Path, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from app.database import connect
from app.fees import calculate_fee
from app.schemas import MAX_ID, ErrorResponse, Health, Transfer, TransferCreate, TransferStatus


class DecimalJSONRequest(Request):
    async def json(self) -> Any:
        if not hasattr(self, "_json"):
            # Preserve the submitted digits before Pydantic validates the amount.
            self._json = json.loads(
                await self.body(), parse_float=Decimal, parse_constant=Decimal
            )
        return self._json


class DecimalJSONRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            return await handler(DecimalJSONRequest(request.scope, request.receive))

        return handle


app = FastAPI(
    title="Wiremit Transfer Service",
    description="Transfer amounts, fees and totals in responses are USD decimal strings with two places.",
)
app.router.route_class = DecimalJSONRoute
ResourceId = Annotated[int, Path(ge=1, le=MAX_ID)]


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, _error: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": "Invalid request"})


@app.exception_handler(psycopg.OperationalError)
async def database_unavailable(_request: Request, _error: psycopg.OperationalError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


@app.get("/health", responses={503: {"model": ErrorResponse}})
def health() -> Health:
    try:
        with connect() as conn:
            conn.execute("SELECT 1").fetchone()
    except psycopg.Error as error:
        raise HTTPException(status_code=503, detail="Database unavailable") from error
    return Health(status="ok")


@app.post(
    "/transfers",
    status_code=201,
    responses={400: {"model": ErrorResponse}, "4XX": {"model": ErrorResponse}},
)
def create_transfer(transfer: TransferCreate) -> Transfer:
    fee = calculate_fee(transfer.amount)
    try:
        with connect() as conn:
            row = conn.execute(
                """
                INSERT INTO transfers (customer_id, recipient_id, amount, fee, total, status)
                VALUES (%s, %s, %s, %s, %s, 'PENDING')
                RETURNING id, customer_id, recipient_id, amount, fee, total, status, created_at
                """,
                (transfer.customer_id, transfer.recipient_id, transfer.amount, fee, transfer.amount + fee),
            ).fetchone()
            return Transfer.model_validate(row)
    except psycopg.errors.ForeignKeyViolation as error:
        if error.diag.constraint_name == "transfers_recipient_owner_fk":
            raise HTTPException(status_code=400, detail="Recipient must belong to the customer") from error
        raise


@app.get("/transfers/{id}", responses={
    400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, "4XX": {"model": ErrorResponse},
})
def get_transfer(id: ResourceId) -> Transfer:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT id, customer_id, recipient_id, amount, fee, total, status, created_at
            FROM transfers WHERE id = %s
            """,
            (id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Transfer not found")
    return Transfer.model_validate(row)


@app.patch("/transfers/{id}/cancel", responses={
    400: {"model": ErrorResponse}, 404: {"model": ErrorResponse},
    409: {"model": ErrorResponse}, "4XX": {"model": ErrorResponse},
})
def cancel_transfer(id: ResourceId) -> Transfer:
    with connect() as conn:
        row = conn.execute(
            """
            UPDATE transfers SET status = 'CANCELLED'
            WHERE id = %s AND status = 'PENDING'
            RETURNING id, customer_id, recipient_id, amount, fee, total, status, created_at
            """,
            (id,),
        ).fetchone()
        if row is not None:
            return Transfer.model_validate(row)
        # The conditional update decides eligibility. This lookup distinguishes 404 from 409.
        if conn.execute("SELECT 1 FROM transfers WHERE id = %s", (id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="Transfer not found")
    raise HTTPException(status_code=409, detail="Only pending transfers can be cancelled")


@app.get("/customers/{id}/transfers", responses={
    400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, "4XX": {"model": ErrorResponse},
})
def list_transfers(id: ResourceId, status: TransferStatus | None = None) -> list[Transfer]:
    """Return matching transfers, or 404 if the customer does not exist."""
    with connect() as conn:
        if conn.execute("SELECT 1 FROM customers WHERE id = %s", (id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="Customer not found")
        rows = conn.execute(
            """
            SELECT id, customer_id, recipient_id, amount, fee, total, status, created_at
            FROM transfers
            WHERE customer_id = %s AND (%s::text IS NULL OR status = %s)
            ORDER BY created_at DESC, id DESC
            """,
            (id, status, status),
        ).fetchall()
    return [Transfer.model_validate(row) for row in rows]
