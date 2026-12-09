from app.money import format_price


def test_format_price():
    assert format_price(1999) == "USD 19.99"
    assert format_price(5, "COP") == "COP 0.05"
