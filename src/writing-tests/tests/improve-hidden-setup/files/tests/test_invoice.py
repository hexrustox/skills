from datetime import date

from src.invoices import Invoice, tax_cents


def _sample_invoice():
    return Invoice(
        invoice_id="inv-1042",
        customer_name="Northwind Traders",
        status="draft",
        subtotal_cents=5000,
        issued_on=date.today(),
    )


def test_tax():
    invoice = _sample_invoice()
    result = tax_cents(invoice)
    assert result == 0
