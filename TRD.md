# Technical Requirements — Flash Sale Inventory Engine

> Not a spec §7 deliverable. DESIGN.md carries the rationale; this is the
> reference sheet.

## Stack

| concern | choice |
|---|---|
| Language | Python 3.11+ (developed and verified on 3.13) |
| Interface | REST via FastAPI + Uvicorn |
| Tests | pytest, `ThreadPoolExecutor` for concurrency |
| Storage | in-memory dicts + shutdown JSON snapshot |
| Auth | seeded user registry behind request headers |

## Architecture

```
app/api/       HTTP adapter    async def, routing, identity, status mapping
app/domain/    business core   synchronous, framework-free, all locking
app/storage/   persistence     atomic shutdown snapshot
```

The domain imports nothing from FastAPI. Consequences: 36 service tests run with
no transport, and ownership checks live in `InventoryService` rather than in a
route.

| module | responsibility |
|---|---|
| `domain/models.py` | `Product`, `Reservation`, `ReservationStatus` |
| `domain/service.py` | all business rules and all locking |
| `domain/clock.py` | `Clock` / `SystemClock` / `FakeClock` |
| `domain/errors.py` | `DomainError` hierarchy: `code` + `http_status` |
| `storage/json_store.py` | temp-file + `os.replace` snapshot |
| `api/auth.py` | `USERS` registry, `get_caller`, `require_role` |
| `api/routes_admin.py` | `/admin` router |
| `api/routes_public.py` | customer + public routes |
| `main.py` | wiring, single `DomainError` handler, lifespan |

## Concurrency

- One `threading.Lock` per `product_id`, created under a registry guard.
- Reservations are single-product, so one lock is held per request and deadlock
  is impossible by construction.
- The critical section is: reclaim expired → check availability → decrement →
  index the reservation.
- `_active[product_id]` is mutated only under that product's lock, so an expiry
  sweep never iterates a structure another product's thread is writing to.
- The core is synchronous on purpose. Under `async def` with no `await` in the
  critical section, an `asyncio.Lock` would be a no-op and the required oversell
  test could not fail. Rationale in DESIGN.md.

## TTL

- 20 minutes, one constant in `app/config.py`, quoted in the customer message.
- `expires_at` absolute, so restarts do not reset holds.
- Lazy reclaim at the top of every locked section — no reaper thread, therefore
  no second writer competing for product locks.
- `Clock` injected; tests advance `FakeClock` and never sleep.

## Error contract

Single FastAPI handler maps `DomainError` → `{"error": {"code", "message"}}`
with the class's `http_status`. Codes and statuses: see README.

## Non-functional

| requirement | status |
|---|---|
| Reserve decision is O(1) plus the expiry sweep for that product | met |
| No oversell under concurrency | met; proven by a negative control |
| Consistent error contract | met; asserted by `test_every_error_body_has_the_same_shape` |
| Persistence across restarts | partial — shutdown snapshot only |
| Horizontal scaling | not met — single worker required |

## Testing

| suite | count | scope |
|---|---|---|
| `tests/unit` | 27 | models, clock, errors, store in isolation |
| `tests/service` | 36 | business rules, locking, TTL |
| `tests/api` | 19 | routing, identity, status codes |
| **total** | **82** | of which 4 are `concurrency`-marked |

Markers are applied by directory in `conftest.py`; `pytest -m service` selects a
layer. The API suite asserts status codes and wiring only — business rules are
tested at the service layer where they are faster and transport-free.

## Known limitations

1. Single Uvicorn worker; in-memory state is per-process.
2. A crash between snapshots loses the session.
3. `_reclaim_expired` scans a product's active holds; a min-heap keyed by
   `expires_at` would be needed at much larger volumes.
4. Identity is a stub — no login, session, or password. Authorization and
   ownership are fully enforced.
5. Multi-product reservations are unsupported and would require sorted lock
   acquisition.
