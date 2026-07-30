"""Spec 3: customers must not act on another customer's reservation.

Ownership is enforced in the domain rather than the route, which is exactly why
it can be tested here without going through HTTP.
"""
import pytest

from app.domain.errors import NotReservationOwner
from app.domain.models import ReservationStatus
from tests.conftest import assert_invariant


def test_other_customer_cannot_purchase(service, seeded_product):
    res = service.reserve("c1", "P1", 5)
    with pytest.raises(NotReservationOwner):
        service.confirm_purchase("c2", res.reservation_id)
    assert res.status is ReservationStatus.ACTIVE
    assert service.get_availability("P1").sold == 0


def test_other_customer_cannot_cancel(service, seeded_product):
    res = service.reserve("c1", "P1", 5)
    with pytest.raises(NotReservationOwner):
        service.cancel("c2", res.reservation_id)
    assert res.status is ReservationStatus.ACTIVE
    assert service.get_availability("P1").available == 95
    assert_invariant(service)


def test_owner_can_still_act_after_a_rejected_attempt(service, seeded_product):
    res = service.reserve("c1", "P1", 5)
    with pytest.raises(NotReservationOwner):
        service.cancel("c2", res.reservation_id)
    service.cancel("c1", res.reservation_id)
    assert res.status is ReservationStatus.CANCELLED
