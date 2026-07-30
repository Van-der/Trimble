"""Entity arithmetic in isolation -- no service, no locks."""
from datetime import datetime, timedelta, timezone

from app.domain.models import Product, Reservation, ReservationStatus

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_reserved_is_derived_not_stored():
    p = Product("P1", "Widget", total=100, available=70, sold=10)
    assert p.reserved == 20
    assert p.available + p.sold + p.reserved == p.total


def test_product_round_trips_through_dict():
    p = Product("P1", "Widget", total=100, available=70, sold=10)
    assert Product.from_dict(p.to_dict()) == p


def test_active_reservation_expires_at_the_boundary():
    res = _reservation(ReservationStatus.ACTIVE)
    assert not res.is_expired(NOW + timedelta(minutes=19, seconds=59))
    assert res.is_expired(NOW + timedelta(minutes=20))


def test_terminal_reservations_never_expire():
    for status in (ReservationStatus.PURCHASED, ReservationStatus.CANCELLED,
                   ReservationStatus.EXPIRED):
        assert not _reservation(status).is_expired(NOW + timedelta(days=365))


def test_is_terminal_flags_every_settled_state():
    assert not ReservationStatus.ACTIVE.is_terminal
    for status in (ReservationStatus.PURCHASED, ReservationStatus.CANCELLED,
                   ReservationStatus.EXPIRED):
        assert status.is_terminal


def test_reservation_round_trips_with_absolute_expiry():
    res = _reservation(ReservationStatus.ACTIVE)
    restored = Reservation.from_dict(res.to_dict())
    assert restored == res
    assert restored.expires_at == res.expires_at


def _reservation(status: ReservationStatus) -> Reservation:
    return Reservation(
        reservation_id="R-1",
        product_id="P1",
        customer_id="c1",
        quantity=3,
        status=status,
        created_at=NOW,
        expires_at=NOW + timedelta(minutes=20),
    )
