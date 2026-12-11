from decimal import Decimal

import pytest

from app.fees import calculate_fee


@pytest.mark.parametrize(
    ("amount", "expected_fee"),
    [
        ("10.00", "2.00"),
        ("50.00", "2.00"),
        ("66.66", "2.00"),
        ("66.67", "2.00"),
        ("66.68", "2.00"),
        ("66.83", "2.00"),
        ("66.84", "2.01"),
        ("100.00", "3.00"),
        ("100.50", "3.02"),
        ("101.50", "3.05"),
        ("1000.00", "30.00"),
    ],
)
def test_calculate_fee(amount: str, expected_fee: str) -> None:
    fee = calculate_fee(Decimal(amount))

    assert isinstance(fee, Decimal)
    assert fee == Decimal(expected_fee)
    assert fee.as_tuple().exponent == -2
