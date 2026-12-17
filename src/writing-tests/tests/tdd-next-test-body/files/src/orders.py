from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Order:
    order_id: str
    customer_id: str
    subtotal_cents: int
    placed_on: date


class OrderRepository:
    def loyalty_tier(self, customer_id: str) -> str:
        raise NotImplementedError

    def save(self, order: Order) -> None:
        raise NotImplementedError


class OrderService:
    def __init__(self, repository: OrderRepository, clock) -> None:
        self.repository = repository
        self.clock = clock

    def checkout(self, order: Order) -> Order:
        raise NotImplementedError
