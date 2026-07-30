"""Reserve rules: quantity validation, availability maths, no partial accept."""
import pytest

from app.domain.errors import InsufficientStock, InvalidQuantity, ProductNotFound
from app.domain.models import ReservationStatus
from tests.conftest import assert_invariant


@pytest.mark.parametrize("bad", [0, -1, -100])
def test_non_positive_quantity_rejected(service, seeded_product, bad):
    with pytest.raises(InvalidQuantity):
        service.reserve("c1", "P1", bad)
    assert_invariant(service)


def test_bool_is_not_a_valid_quantity(service, seeded_product):
    # bool subclasses int; True would otherwise slip through as quantity 1.
    with pytest.raises(InvalidQuantity):
        service.reserve("c1", "P1", True)


def test_unknown_product_rejected(service):
    with pytest.raises(ProductNotFound):
        service.reserve("c1", "nope", 1)


def test_successful_reserve_holds_stock(service, seeded_product):
    res = service.reserve("c1", "P1", 7)

    assert res.status is ReservationStatus.ACTIVE
    assert res.customer_id == "c1"
    product = service.get_availability("P1")
    assert product.available == 93
    assert product.reserved == 7
    assert product.sold == 0, "reserving must not count as committed"
    assert_invariant(service)


def test_reserve_beyond_availability_rejected(service, seeded_product):
    service.reserve("c1", "P1", 95)
    with pytest.raises(InsufficientStock):
        service.reserve("c2", "P1", 6)
    # Rejection must not have consumed anything.
    assert service.get_availability("P1").available == 5
    assert_invariant(service)


def test_no_partial_acceptance(service, seeded_product):
    """Spec 5: partial acceptance is not allowed -- all or nothing."""
    service.reserve("c1", "P1", 98)
    with pytest.raises(InsufficientStock):
        service.reserve("c2", "P1", 5)
    assert service.get_availability("P1").available == 2


def test_reserving_exact_remainder_succeeds(service, seeded_product):
    service.reserve("c1", "P1", 60)
    service.reserve("c2", "P1", 40)
    assert service.get_availability("P1").available == 0
    with pytest.raises(InsufficientStock):
        service.reserve("c3", "P1", 1)
    assert_invariant(service)


def test_holds_reduce_availability_for_other_customers(service, seeded_product):
    """Spec 5: accepted reservations reduce availability until settled."""
    before = service.get_availability("P1").available
    service.reserve("c1", "P1", 30)
    assert service.get_availability("P1").available == before - 30
