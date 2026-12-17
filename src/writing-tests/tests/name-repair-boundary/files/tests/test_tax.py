from src.tax import tax_cents


def test_draft_invoice_under_100_is_tax_exempt():
    assert tax_cents(5000, status="draft") == 0
