"""InventoryService -- the whole business core, and the only place that locks.

CONCURRENCY STRATEGY
--------------------
This class is deliberately **synchronous**. The FastAPI layer is ``async def``
and simply calls into it.

Why not do the locking in the async layer? Because asyncio is a single-threaded
cooperative loop: a coroutine yields only at an ``await``, and the critical
section below contains none. Under ``async def`` the check-then-act would be
atomic for free, an ``asyncio.Lock`` around it would be a no-op, and the
required oversell test could never fail no matter how it was written. A test
that cannot fail proves nothing.

Keeping the core synchronous and guarded by ``threading.Lock`` means:
  * the guarantee is real under any host -- threadpool endpoints, the future
    background writer, a future expiry reaper;
  * ``tests/service/test_concurrency.py`` drives it with genuine OS threads and
    genuinely oversells the moment the lock is removed (proven by the negative
    control in that same file).

Granularity is **one lock per product**. Reservations are single-product by
design, so exactly one lock is held per request and deadlock is impossible by
construction. Multi-product reservations would require acquiring locks in
sorted product-id order; that is the documented extension, not built here.
"""
import threading
import uuid

from app.config import RESERVATION_TTL
from app.domain.clock import Clock, SystemClock
from app.domain.errors import (
    DuplicateProduct,
    InsufficientStock,
    InvalidQuantity,
    InvalidStateTransition,
    NotReservationOwner,
    ProductNotFound,
    ReservationNotFound,
)
from app.domain.models import Product, Reservation, ReservationStatus


class NullStore:
    """No-op persistence, used by tests and when snapshots are disabled."""

    def mark_dirty(self) -> None:
        pass

    def save(self, products, reservations) -> None:
        pass

    def load(self):
        return None


class InventoryService:
    def __init__(self, clock: Clock | None = None, store=None, ttl=RESERVATION_TTL):
        self._clock = clock or SystemClock()
        self._store = store or NullStore()
        self._ttl = ttl

        self._products: dict[str, Product] = {}
        self._reservations: dict[str, Reservation] = {}

        # product_id -> {reservation_id: Reservation} for ACTIVE holds only.
        # Mutated exclusively under that product's lock, so expiry sweeps can
        # iterate it safely while other products are being modified.
        self._active: dict[str, dict[str, Reservation]] = {}

        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self._catalog_guard = threading.Lock()

    # -- locking -----------------------------------------------------------

    def _lock_for(self, product_id: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._locks.get(product_id)
            if lock is None:
                lock = self._locks[product_id] = threading.Lock()
            return lock

    # -- lookups -----------------------------------------------------------

    def _product(self, product_id: str) -> Product:
        product = self._products.get(product_id)
        if product is None:
            raise ProductNotFound(f"No product '{product_id}' in this sale.")
        return product

    def _reservation(self, reservation_id: str) -> Reservation:
        res = self._reservations.get(reservation_id)
        if res is None:
            raise ReservationNotFound(f"No reservation '{reservation_id}'.")
        return res

    # -- expiry ------------------------------------------------------------

    def _reclaim_expired(self, product: Product) -> int:
        """Lazy TTL reclaim. MUST be called holding ``product``'s lock.

        Runs at the top of every locked section, so stock from abandoned holds
        is returned before any availability decision is made. Chosen over a
        background reaper thread specifically to avoid a second writer
        competing for the product locks.
        """
        now = self._clock.now()
        active = self._active.setdefault(product.product_id, {})
        expired = [r for r in active.values() if r.is_expired(now)]
        for res in expired:
            res.status = ReservationStatus.EXPIRED
            product.available += res.quantity
            del active[res.reservation_id]
        return len(expired)

    # -- admin -------------------------------------------------------------

    def add_product(self, product_id: str, name: str, quantity: int) -> Product:
        _require_positive_int(quantity, "Initial stock must be a positive integer.")
        with self._catalog_guard:
            if product_id in self._products:
                raise DuplicateProduct(f"Product '{product_id}' already registered.")
            product = Product(product_id, name, total=quantity, available=quantity, sold=0)
            self._products[product_id] = product
            self._active[product_id] = {}
        self._store.mark_dirty()
        return product

    # -- reads -------------------------------------------------------------

    def get_availability(self, product_id: str) -> Product:
        product = self._product(product_id)
        with self._lock_for(product_id):
            self._reclaim_expired(product)
            # Copy so callers cannot mutate live state outside the lock.
            return Product(product.product_id, product.name, product.total,
                           product.available, product.sold)

    def list_products(self) -> list[Product]:
        return [self.get_availability(pid) for pid in list(self._products)]

    def get_reservation(self, reservation_id: str) -> Reservation:
        res = self._reservation(reservation_id)
        with self._lock_for(res.product_id):
            self._reclaim_expired(self._products[res.product_id])
        return res

    # -- customer ----------------------------------------------------------

    def reserve(self, customer_id: str, product_id: str, quantity: int) -> Reservation:
        _require_positive_int(quantity, "Reservation quantity must be a positive integer.")
        product = self._product(product_id)

        with self._lock_for(product_id):
            self._reclaim_expired(product)
            # ---- critical section: check-then-act on available stock ----
            if product.available < quantity:
                raise InsufficientStock(
                    f"Only {product.available} unit(s) of '{product_id}' available; "
                    f"{quantity} requested. Partial acceptance is not allowed."
                )
            product.available -= quantity
            now = self._clock.now()
            res = Reservation(
                reservation_id=f"R-{uuid.uuid4().hex[:12]}",
                product_id=product_id,
                customer_id=customer_id,
                quantity=quantity,
                status=ReservationStatus.ACTIVE,
                created_at=now,
                expires_at=now + self._ttl,
            )
            self._reservations[res.reservation_id] = res
            self._active[product_id][res.reservation_id] = res
            # -------------------------------------------------------------
        self._store.mark_dirty()
        return res

    def confirm_purchase(self, customer_id: str, reservation_id: str) -> Reservation:
        res = self._reservation(reservation_id)
        _require_owner(res, customer_id)
        product = self._products[res.product_id]

        with self._lock_for(res.product_id):
            self._reclaim_expired(product)
            _require_active(res, "purchase")
            res.status = ReservationStatus.PURCHASED
            product.sold += res.quantity  # available already reduced at reserve time
            self._active[res.product_id].pop(res.reservation_id, None)
        self._store.mark_dirty()
        return res

    def cancel(self, customer_id: str, reservation_id: str) -> Reservation:
        res = self._reservation(reservation_id)
        _require_owner(res, customer_id)
        product = self._products[res.product_id]

        with self._lock_for(res.product_id):
            self._reclaim_expired(product)
            _require_active(res, "cancel")
            res.status = ReservationStatus.CANCELLED
            product.available += res.quantity
            self._active[res.product_id].pop(res.reservation_id, None)
        self._store.mark_dirty()
        return res

    # -- persistence hooks --------------------------------------------------

    def snapshot(self) -> tuple[dict, dict]:
        return (
            {pid: p.to_dict() for pid, p in self._products.items()},
            {rid: r.to_dict() for rid, r in self._reservations.items()},
        )

    def restore(self, products: dict, reservations: dict) -> None:
        self._products = {pid: Product.from_dict(d) for pid, d in products.items()}
        self._reservations = {rid: Reservation.from_dict(d) for rid, d in reservations.items()}
        self._active = {pid: {} for pid in self._products}
        for res in self._reservations.values():
            if res.status is ReservationStatus.ACTIVE:
                self._active.setdefault(res.product_id, {})[res.reservation_id] = res


def _require_positive_int(quantity, message: str) -> None:
    # bool is an int subclass; True would otherwise sail through as quantity 1.
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise InvalidQuantity(message)


def _require_owner(res: Reservation, customer_id: str) -> None:
    """Ownership lives in the domain, not the route -- otherwise it could not
    be tested without going through HTTP."""
    if res.customer_id != customer_id:
        raise NotReservationOwner(
            f"Reservation '{res.reservation_id}' does not belong to '{customer_id}'."
        )


def _require_active(res: Reservation, action: str) -> None:
    if res.status.is_terminal:
        raise InvalidStateTransition(
            f"Cannot {action} reservation '{res.reservation_id}': it is already "
            f"{res.status.value}."
        )
