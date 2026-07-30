"""Entities.

Stock accounting uses three stored counters and one derived value:

    total      fixed at setup
    available  units a new reservation may take
    sold       units permanently committed by a confirmed purchase
    reserved   = total - available - sold   (derived, never stored)

The point of this shape is that **every transition mutates exactly one
counter**, so there is no pair of fields that must be updated together and
therefore nothing that can drift out of sync:

    reserve   available -= qty
    cancel    available += qty
    expire    available += qty
    purchase  sold      += qty     (available untouched -- reserve already took it)

Spec 2.2 requires tracking both "still available" and "already committed",
which is why ``sold`` is stored rather than inferred by scanning reservations.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class ReservationStatus(str, Enum):
    ACTIVE = "ACTIVE"
    PURCHASED = "PURCHASED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"

    @property
    def is_terminal(self) -> bool:
        return self is not ReservationStatus.ACTIVE


@dataclass
class Product:
    product_id: str
    name: str
    total: int
    available: int
    sold: int = 0

    @property
    def reserved(self) -> int:
        return self.total - self.available - self.sold

    def to_dict(self) -> dict:
        return {
            "product_id": self.product_id,
            "name": self.name,
            "total": self.total,
            "available": self.available,
            "sold": self.sold,
            "reserved": self.reserved,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Product":
        return cls(d["product_id"], d["name"], d["total"], d["available"], d["sold"])


@dataclass
class Reservation:
    reservation_id: str
    product_id: str
    customer_id: str
    quantity: int
    status: ReservationStatus
    created_at: datetime
    expires_at: datetime

    def is_expired(self, now: datetime) -> bool:
        """Only ACTIVE holds can expire; terminal states are already settled."""
        return self.status is ReservationStatus.ACTIVE and now >= self.expires_at

    def to_dict(self) -> dict:
        return {
            "reservation_id": self.reservation_id,
            "product_id": self.product_id,
            "customer_id": self.customer_id,
            "quantity": self.quantity,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Reservation":
        return cls(
            d["reservation_id"],
            d["product_id"],
            d["customer_id"],
            d["quantity"],
            ReservationStatus(d["status"]),
            datetime.fromisoformat(d["created_at"]),
            # Absolute, so a restart cannot silently reset a customer's window.
            datetime.fromisoformat(d["expires_at"]),
        )
