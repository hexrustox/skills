from datetime import date

from src.report import summarize


def _rows():
    return [
        {"posted_on": date(2026, 1, 2), "amount_cents": 1200},
        {"posted_on": date(2026, 1, 15), "amount_cents": 800},
        {"posted_on": date(2026, 2, 1), "amount_cents": 500},
    ]


def test_report():
    actual = summarize(_rows(), today=date.today())
    assert actual
