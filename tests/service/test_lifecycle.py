"""Reservation lifecycle and the valid-state-transitions rule (spec 5)."""
import pytest

from app.domain.errors import InvalidStateTransition, ReservationNotFound
from app.domain.models import ReservationStatus
from tests.conftest import assert_invariant


def test_purchase_commits_stock_without_touching_availability(service, seeded_product):
    res = service.reserve("c1", "P1", 10)
    before = service.get_availability("P1").available

    service.confirm_purchase("c1", res.reservation_id)

    product = service.get_availability("P1")
    assert res.status is ReservationStatus.PURCHASED
    assert product.sold == 10
    assert product.available == before, "reserve already took these units"
    assert product.reserved == 0
    assert_invariant(service)


def test_cancel_returns_stock_to_availability(service, seeded_product):
    res = service.reserve("c1", "P1", 10)
    service.cancel("c1", res.reservation_id)

    product = service.get_availability("P1")
    assert res.status is ReservationStatus.CANCELLED
    assert product.available == 100
    assert product.sold == 0
    assert product.reserved == 0
    assert_invariant(service)


def test_double_purchase_rejected(service, seeded_product):
    res = service.reserve("c1", "P1", 5)
    service.confirm_purchase("c1", res.reservation_id)
    with pytest.raises(InvalidStateTransition):
        service.confirm_purchase("c1", res.reservation_id)
    assert service.get_availability("P1").sold == 5, "no double-commit"


def test_double_cancel_rejected(service, seeded_product):
    res = service.reserve("c1", "P1", 5)
    service.cancel("c1", res.reservation_id)
    with pytest.raises(InvalidStateTransition):
        service.cancel("c1", res.reservation_id)
    assert service.get_availability("P1").available == 100, "no double-refund"


def test_cancel_after_purchase_rejected(service, seeded_product):
    res = service.reserve("c1", "P1", 5)
    service.confirm_purchase("c1", res.reservation_id)
    with pytest.raises(InvalidStateTransition):
        service.cancel("c1", res.reservation_id)
    assert_invariant(service)


def test_purchase_after_cancel_rejected(service, seeded_product):
    res = service.reserve("c1", "P1", 5)
    service.cancel("c1", res.reservation_id)
    with pytest.raises(InvalidStateTransition):
        service.confirm_purchase("c1", res.reservation_id)
    assert_invariant(service)


def test_unknown_reservation_rejected(service, seeded_product):
    with pytest.raises(ReservationNotFound):
        service.confirm_purchase("c1", "R-nope")


def test_full_flow_keeps_invariant(service, seeded_product):
    bought = service.reserve("c1", "P1", 20)
    dropped = service.reserve("c2", "P1", 30)
    held = service.reserve("c3", "P1", 25)

    service.confirm_purchase("c1", bought.reservation_id)
    service.cancel("c2", dropped.reservation_id)

    product = service.get_availability("P1")
    assert product.sold == 20
    assert product.reserved == 25
    assert product.available == 55
    assert_invariant(service)
    assert held.status is ReservationStatus.ACTIVE
