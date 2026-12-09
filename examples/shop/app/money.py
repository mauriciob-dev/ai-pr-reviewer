from decimal import ROUND_HALF_UP, Decimal


def format_price(cents: int, currency: str = "USD") -> str:
    """Format an integer amount of cents, e.g. 1999 -> 'USD 19.99'."""
    amount = (Decimal(cents) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{currency} {amount}"
