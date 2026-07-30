"""Customer and public surface."""
from fastapi import APIRouter, Depends, status

from app.api.auth import Caller, Role, get_caller, require_role
from app.api.deps import get_service
from app.api.schemas import CreateReservationRequest
from app.config import RESERVATION_TTL_MINUTES
from app.domain.service import InventoryService

router = APIRouter(tags=["customer"])


def _reservation_payload(res) -> dict:
    return {
        **res.to_dict(),
        # Quotes the same constant that drives the timer, so the customer-facing
        # message can never disagree with the actual TTL.
        "message": (
            f"Reserved. Please confirm purchase within {RESERVATION_TTL_MINUTES} "
            f"minutes, otherwise the hold is released and the stock returns to "
            f"availability."
        ),
    }


@router.get("/products")
async def list_products(
    caller: Caller = Depends(get_caller),
    service: InventoryService = Depends(get_service),
):
    return [p.to_dict() for p in service.list_products()]


@router.get("/products/{product_id}")
async def get_product(
    product_id: str,
    caller: Caller = Depends(get_caller),
    service: InventoryService = Depends(get_service),
):
    return service.get_availability(product_id).to_dict()


@router.post("/reservations", status_code=status.HTTP_201_CREATED)
async def create_reservation(
    body: CreateReservationRequest,
    caller: Caller = Depends(require_role(Role.CUSTOMER)),
    service: InventoryService = Depends(get_service),
):
    res = service.reserve(caller.user_id, body.product_id, body.quantity)
    return _reservation_payload(res)


@router.post("/reservations/{reservation_id}/purchase")
async def purchase(
    reservation_id: str,
    caller: Caller = Depends(require_role(Role.CUSTOMER)),
    service: InventoryService = Depends(get_service),
):
    return service.confirm_purchase(caller.user_id, reservation_id).to_dict()


@router.post("/reservations/{reservation_id}/cancel")
async def cancel(
    reservation_id: str,
    caller: Caller = Depends(require_role(Role.CUSTOMER)),
    service: InventoryService = Depends(get_service),
):
    return service.cancel(caller.user_id, reservation_id).to_dict()


@router.get("/reservations/{reservation_id}")
async def get_reservation(
    reservation_id: str,
    caller: Caller = Depends(require_role(Role.CUSTOMER)),
    service: InventoryService = Depends(get_service),
):
    res = service.get_reservation(reservation_id)
    # Reading someone else's reservation is the same ownership rule as acting
    # on it, enforced here at the edge for a read-only route.
    from app.domain.errors import NotReservationOwner

    if res.customer_id != caller.user_id:
        raise NotReservationOwner(
            f"Reservation '{reservation_id}' does not belong to '{caller.user_id}'."
        )
    return res.to_dict()
