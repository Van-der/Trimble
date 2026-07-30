"""Reservation TTL, driven entirely by FakeClock -- no test may sleep."""
import pytest

from app.config import RESERVATION_TTL_MINUTES
from app.domain.errors import InvalidStateTransition
from app.domain.models import ReservationStatus
from tests.conftest import assert_invariant


def test_reservation_carries_absolute_expiry(service, seeded_product):
    res = service.reserve("c1", "P1", 5)
    assert (res.expires_at - res.created_at).total_seconds() == RESERVATION_TTL_MINUTES * 60


def test_hold_still_valid_just_before_ttl(service, seeded_product, fake_clock):
    res = service.reserve("c1", "P1", 5)
    fake_clock.advance(minutes=RESERVATION_TTL_MINUTES - 1)

    assert service.get_availability("P1").available == 95
    service.confirm_purchase("c1", res.reservation_id)
    assert res.status is ReservationStatus.PURCHASED


def test_expired_hold_returns_stock_on_next_access(service, seeded_product, fake_clock):
    res = service.reserve("c1", "P1", 40)
    assert service.get_availability("P1").available == 60

    fake_clock.advance(minutes=RESERVATION_TTL_MINUTES + 1)

    product = service.get_availability("P1")
    assert product.available == 100, "abandoned hold must not strand stock"
    assert res.status is ReservationStatus.EXPIRED
    assert product.reserved == 0
    assert_invariant(service)


def test_expired_reservation_cannot_be_purchased(service, seeded_product, fake_clock):
    res = service.reserve("c1", "P1", 5)
    fake_clock.advance(minutes=RESERVATION_TTL_MINUTES + 1)

    with pytest.raises(InvalidStateTransition):
        service.confirm_purchase("c1", res.reservation_id)
    assert service.get_availability("P1").sold == 0


def test_expired_stock_is_reservable_by_someone_else(service, seeded_product, fake_clock):
    service.reserve("c1", "P1", 100)
    fake_clock.advance(minutes=RESERVATION_TTL_MINUTES + 1)

    res = service.reserve("c2", "P1", 100)
    assert res.status is ReservationStatus.ACTIVE
    assert service.get_availability("P1").available == 0


def test_purchased_reservations_never_expire(service, seeded_product, fake_clock):
    res = service.reserve("c1", "P1", 10)
    service.confirm_purchase("c1", res.reservation_id)

    fake_clock.advance(minutes=RESERVATION_TTL_MINUTES * 10)

    product = service.get_availability("P1")
    assert res.status is ReservationStatus.PURCHASED
    assert product.sold == 10
    assert product.available == 90, "sold stock must not be handed back"
    assert_invariant(service)
