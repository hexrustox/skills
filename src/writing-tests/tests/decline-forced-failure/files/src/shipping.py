class RateTable:
    def rate_cents(self, zone: str, weight_kg: int) -> int:
        raise NotImplementedError


def shipping_cents(weight_kg: int, zone: str, rates: RateTable) -> int:
    raise NotImplementedError
