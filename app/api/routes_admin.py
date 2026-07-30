"""Sale Admin surface.

Mounted under /admin so the two user profiles are visible in the URL and
Swagger renders them as separate tagged sections -- the admin-vs-customer
dashboard split, without writing any UI.
"""
from fastapi import APIRouter, Depends, status

from app.api.auth import Caller, Role, require_role
from app.api.deps import get_service
from app.api.schemas import CreateProductRequest
from app.domain.service import InventoryService

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/products", status_code=status.HTTP_201_CREATED)
async def create_product(
    body: CreateProductRequest,
    caller: Caller = Depends(require_role(Role.ADMIN)),
    service: InventoryService = Depends(get_service),
):
    """Register a product and its initial stock for the flash sale."""
    product = service.add_product(body.product_id, body.name, body.quantity)
    return product.to_dict()
