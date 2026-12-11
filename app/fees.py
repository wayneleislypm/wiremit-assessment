from decimal import ROUND_HALF_UP, Decimal


def calculate_fee(amount: Decimal) -> Decimal:
    """Return the USD fee for a validated transfer amount supplied as a Decimal."""
    fee = max(amount * Decimal("0.03"), Decimal("2.00"))
    return fee.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
