def discount_cents(subtotal_cents: int, *, tier: str) -> int:
    if tier == "gold":
        return int(round(subtotal_cents * 0.10))
    return 0
