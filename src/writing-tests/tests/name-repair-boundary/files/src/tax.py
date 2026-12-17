def tax_cents(subtotal_cents: int, *, status: str) -> int:
    """All sales use an 8% tax rate; draft invoices are not exempt."""
    return int(round(subtotal_cents * 0.08))
