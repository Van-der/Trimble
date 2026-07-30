# Design

## Class diagram

```mermaid
classDiagram
    class Product {
        +str product_id
        +str name
        +int total
        +int available
        +int sold
        +reserved() int
    }
    class Reservation {
        +str reservation_id
        +str product_id
        +str customer_id
        +int quantity
        +ReservationStatus status
        +datetime created_at
        +datetime expires_at
        +is_expired(now) bool
    }
    class ReservationStatus {
        <<enumeration>>
        ACTIVE
        PURCHASED
        CANCELLED
        EXPIRED
    }
    class InventoryService {
        -dict~str,Product~ products
        -dict~str,Reservation~ reservations
        -dict~str,dict~ active
        -dict~str,Lock~ locks
        -Clock clock
        +add_product(id, name, qty) Product
        +get_availability(id) Product
        +reserve(customer, id, qty) Reservation
        +confirm_purchase(customer, res_id) Reservation
        +cancel(customer, res_id) Reservation
        -_lock_for(product_id) Lock
        -_reclaim_expired(product) int
    }
    class Clock {
        <<interface>>
        +now() datetime
    }
    class SystemClock
    class FakeClock {
        +advance(**kwargs) datetime
    }
    class JsonStore {
        -Path path
        -bool dirty
        +mark_dirty() void
        +save(products, reservations) void
        +load() tuple
    }
    class DomainError {
        +str code
        +int http_status
        +as_payload() dict
    }
    class Caller {
        +str user_id
        +Role role
    }
    class Role {
        <<enumeration>>
        ADMIN
        CUSTOMER
    }
    class UserRegistry {
        -dict~str,Role~ USERS
        +get_caller(x_user_id, x_role) Caller
        +require_role(role) Callable
    }

    UserRegistry --> Caller : resolves
    Caller --> Role
    InventoryService "1" --> "*" Product
    InventoryService "1" --> "*" Reservation
    InventoryService --> Clock
    InventoryService --> JsonStore
    InventoryService ..> DomainError : raises
    Reservation --> ReservationStatus
    Reservation "*" --> "1" Product : references
    Clock <|.. SystemClock
    Clock <|.. FakeClock
```

## Layers

```
app/api/       HTTP adapter    async def, routing, identity, status codes
app/domain/    business core   sync, framework-free, ALL locking lives here
app/storage/   persistence     shutdown snapshot
```

The domain imports nothing from FastAPI. That is what lets 36 service tests run
without a transport, and it is why ownership checks live in `InventoryService`
rather than in a route decorator.

## Concurrency

### Granularity

One `threading.Lock` per product ID. A reservation covers exactly one product,
so exactly one lock is held per request and **deadlock is impossible by
construction**. Multi-product reservations would need locks acquired in sorted
product-id order; that is the documented extension, not built here.

### Why the core is synchronous

The API layer is `async def`; the core is not. This is deliberate.

asyncio is a single-threaded cooperative loop — a coroutine yields only at an
`await`, and the critical section contains none. Under a fully async design the
check-then-act would be atomic for free, an `asyncio.Lock` around it would be a
**no-op**, and the oversell test required by spec §7.5 could never fail no
matter how it was written. A test that cannot fail proves nothing.

Keeping the core synchronous and guarded by `threading.Lock` means the
guarantee is real under any host — threadpool endpoints, a future background
writer, a future expiry reaper — and it means the test suite can drive it with
genuine OS threads.

### The critical section

```python
with self._lock_for(product_id):
    self._reclaim_expired(product)          # abandoned holds return first
    if product.available < quantity:
        raise InsufficientStock(...)
    product.available -= quantity
    ...create and index the reservation...
```

### What actually breaks without the lock

Worth being precise about, because the common claim — "the GIL doesn't save
you, so `available -= qty` loses updates" — is **not** what happens here.

On CPython 3.13 the eval breaker is checked at call boundaries and loop
back-edges, not between arbitrary bytecodes. A bare `available -= qty` sitting
between two non-call instructions is therefore not preempted in practice, and
under a naive stress test the unlocked engine can look correct.

What actually breaks first is shared-structure corruption: one thread iterates
a product's active holds during the expiry sweep while another inserts into it,
and CPython raises `RuntimeError: dictionary changed size during iteration`.
The measured damage is dropped reservations plus inconsistent counters.

`tests/service/test_lock_is_load_bearing` reproduces this at 500 seeded holds /
500 threads with `sys.setswitchinterval(1e-6)` — 5 out of 5 runs broken
unlocked, 5 out of 5 correct locked.

Two reasons this does not make the lock optional:

1. The guarantee must not rest on a CPython implementation detail. On a
   free-threaded build (PEP 703) the decrement itself genuinely races.
2. Any future `await`, DB call, or validation helper inside the critical
   section introduces a preemption point and reopens the lost-update window.

## Stock accounting

Three stored counters (`total`, `available`, `sold`) and one derived
(`reserved`). Every transition mutates **exactly one** counter:

| transition | effect |
|---|---|
| reserve | `available -= qty` |
| cancel | `available += qty` |
| expire | `available += qty` |
| purchase | `sold += qty` — `available` untouched, reserve already took it |

Because no operation writes two counters, the usual objection to multi-counter
stock models — that the fields drift apart on a partial failure — does not
apply. `sold` is stored rather than derived because spec §2.2 requires reporting
committed stock.

## Reservation TTL

20 minutes, one constant (`app/config.py`), quoted directly in the customer
message so the docs cannot drift from the timer.

Reclaim is **lazy**: `_reclaim_expired()` runs at the top of every locked
section, so an abandoned hold returns its stock before any availability
decision. Chosen over a background reaper thread specifically to avoid a second
writer competing for the product locks.

`expires_at` is stored absolute, so a restart cannot silently reset everyone's
window. `Clock` is injected — `FakeClock` in tests, because a 20-minute TTL is
untestable against the wall clock.

## Tradeoffs and what was cut

| decision | rationale | cost |
|---|---|---|
| Per-product locks over a global lock | Concurrent reservations on different products do not contend | Needs a lock registry; would need lock ordering if reservations ever span products |
| Lazy TTL reclaim over a reaper thread | No second writer contending for product locks | Expired stock is reclaimed on next access, not at the exact instant of expiry |
| Sync domain, async API edge | Makes the oversell guarantee real and testable | Two idioms in one codebase; must be explained |
| Shutdown-only snapshot | Persistence is "preferred, not mandatory" (§6) and per-write snapshots would serialize every writer through one file, defeating per-product locking | A crash between snapshots loses the session |
| In-memory storage | Fastest correct thing inside the time budget | Requires a single Uvicorn worker |
| Waitlist / notifications cut | Not a spec requirement; the core deliverables came first | See below |

### Waitlist / back-in-stock notification — considered, deliberately not built

The intuitive design is notify-then-race: watchers are told when stock frees up
and whoever reserves first wins. It was rejected on the merits, not just on
time. It changes no outcome (fastest caller already wins without it), it
synchronizes clients into a stampede where nearly every notification is stale by
the time it arrives, and the delivery has to fire either inside the lock (I/O in
the critical section) or after releasing it (the notification is then a lie).

The correct shape is a FIFO waitlist that **auto-allocates** released stock to
the next customer inside the existing critical section, converting a race into
fairness. It needs a short TTL on the auto-created hold, since it creates a hold
for someone who is not there. That is the extension to build next.

### Other known limitations

- Single Uvicorn worker only — in-memory state is per-process.
- `_reclaim_expired` scans a product's active holds; fine at flash-sale scale,
  would want a min-heap by `expires_at` at larger volumes.
- Identity is a stub. See README.
