from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

MAX_ID = 2**63 - 1
TransferStatus = Literal["PENDING", "PAID", "FAILED", "CANCELLED"]
JsonId = Annotated[int, Field(strict=True, ge=1, le=MAX_ID)]


class TransferCreate(BaseModel):
    customer_id: JsonId = Field(alias="customerId")
    recipient_id: JsonId = Field(alias="recipientId")
    amount: Decimal = Field(
        ge=Decimal("10.00"),
        le=Decimal("1000.00"),
        allow_inf_nan=False,
        description="USD amount as a JSON number or decimal string, with up to two decimal places.",
    )

    @field_validator("amount")
    @classmethod
    def validate_precision(cls, amount: Decimal) -> Decimal:
        if amount.as_tuple().exponent < -2:
            raise ValueError("Amount must have no more than two decimal places")
        return amount


class Transfer(BaseModel):
    id: int
    customer_id: int = Field(serialization_alias="customerId")
    recipient_id: int = Field(serialization_alias="recipientId")
    amount: Decimal = Field(description="USD amount as a string with two decimal places.")
    fee: Decimal = Field(description="USD fee as a string with two decimal places.")
    total: Decimal = Field(description="USD total as a string with two decimal places.")
    status: TransferStatus
    created_at: datetime = Field(serialization_alias="createdAt")


class Health(BaseModel):
    status: Literal["ok"]


class ErrorResponse(BaseModel):
    detail: str
