from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Invoice:
    invoice_id: str
    customer_name: str
    status: str
    subtotal_cents: int
    issued_on: date


def tax_cents(invoice: Invoice) -> int:
    raise NotImplementedError
