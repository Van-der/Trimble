"""Request/response shapes for the HTTP edge."""
from pydantic import BaseModel, Field


class CreateProductRequest(BaseModel):
    product_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    quantity: int


class CreateReservationRequest(BaseModel):
    product_id: str = Field(..., min_length=1)
    quantity: int
