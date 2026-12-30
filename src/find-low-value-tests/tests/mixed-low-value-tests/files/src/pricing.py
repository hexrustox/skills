def discount(subtotal: int, percent: int) -> int:
    """Return the discount in cents, rounded half up."""
    if subtotal < 0:
        raise ValueError("subtotal must be non-negative")
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return (subtotal * percent + 50) // 100
