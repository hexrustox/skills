from src.discounts import discount_cents


def test_discount():
    subtotal = 10000
    discount = discount_cents(subtotal, tier="gold")
    amount = discount["amount"]
    assert amount == 1000
