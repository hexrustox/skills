import pytest
from pricing import discount


def test_discount_rounds_half_up():
    assert discount(5, 10) == 1, "discount(5, 10) must be 1 cent"


def test_discount_small_amount():
    assert discount(5, 10) == 1


def test_discount_rejects_negative_subtotal():
    with pytest.raises(ValueError):
        discount(-1, 10)


def test_always_passes():
    assert True


def test_integer_division_truncates():
    assert 5 // 2 == 2
