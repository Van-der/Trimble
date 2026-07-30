"""Every domain error carries a stable code and the right HTTP status."""
import pytest

from app.domain import errors

EXPECTED = {
    errors.UnknownUser: ("UNKNOWN_USER", 401),
    errors.RoleMismatch: ("ROLE_MISMATCH", 403),
    errors.Forbidden: ("FORBIDDEN", 403),
    errors.NotReservationOwner: ("NOT_RESERVATION_OWNER", 403),
    errors.ProductNotFound: ("PRODUCT_NOT_FOUND", 404),
    errors.ReservationNotFound: ("RESERVATION_NOT_FOUND", 404),
    errors.InvalidQuantity: ("INVALID_QUANTITY", 400),
    errors.DuplicateProduct: ("DUPLICATE_PRODUCT", 409),
    errors.InsufficientStock: ("INSUFFICIENT_STOCK", 409),
    errors.InvalidStateTransition: ("INVALID_STATE_TRANSITION", 409),
}


@pytest.mark.parametrize("cls,expected", EXPECTED.items())
def test_code_and_status(cls, expected):
    err = cls("boom")
    assert (err.code, err.http_status) == expected


def test_payload_shape_is_consistent():
    assert errors.InsufficientStock("only 2 left").as_payload() == {
        "error": {"code": "INSUFFICIENT_STOCK", "message": "only 2 left"}
    }


def test_codes_are_unique():
    codes = [code for code, _ in EXPECTED.values()]
    assert len(codes) == len(set(codes))


def test_all_are_domain_errors():
    # The single FastAPI handler catches DomainError; anything outside that
    # hierarchy would leak as a 500.
    for cls in EXPECTED:
        assert issubclass(cls, errors.DomainError)
