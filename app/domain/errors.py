"""Domain error hierarchy.

Every failure the system can produce carries a stable machine-readable ``code``
and the HTTP status it maps to. The domain raises these; the API layer has a
single handler that renders them. Nothing here imports a web framework, which
is what keeps the domain testable without HTTP.
"""


class DomainError(Exception):
    code = "DOMAIN_ERROR"
    http_status = 400

    def __init__(self, message: str | None = None):
        self.message = message or self.code
        super().__init__(self.message)

    def as_payload(self) -> dict:
        return {"error": {"code": self.code, "message": self.message}}


# --- identity / access ------------------------------------------------------

class UnknownUser(DomainError):
    code = "UNKNOWN_USER"
    http_status = 401


class RoleMismatch(DomainError):
    """Claimed X-Role does not match the server-side registry."""
    code = "ROLE_MISMATCH"
    http_status = 403


class Forbidden(DomainError):
    code = "FORBIDDEN"
    http_status = 403


class NotReservationOwner(DomainError):
    code = "NOT_RESERVATION_OWNER"
    http_status = 403


# --- lookup -----------------------------------------------------------------

class ProductNotFound(DomainError):
    code = "PRODUCT_NOT_FOUND"
    http_status = 404


class ReservationNotFound(DomainError):
    code = "RESERVATION_NOT_FOUND"
    http_status = 404


# --- business rules ---------------------------------------------------------

class InvalidQuantity(DomainError):
    code = "INVALID_QUANTITY"
    http_status = 400


class DuplicateProduct(DomainError):
    code = "DUPLICATE_PRODUCT"
    http_status = 409


class InsufficientStock(DomainError):
    code = "INSUFFICIENT_STOCK"
    http_status = 409


class InvalidStateTransition(DomainError):
    code = "INVALID_STATE_TRANSITION"
    http_status = 409
