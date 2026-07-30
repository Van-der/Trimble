# Data Schema

Storage is in-memory dictionaries, snapshotted to `sale_state.json` on shutdown.
The dictionaries are the authority; the file is a restore point.

## Entities

### Product

| field | type | notes |
|---|---|---|
| `product_id` | `str` | primary key |
| `name` | `str` | display metadata |
| `total` | `int > 0` | fixed at setup, never mutated afterwards |
| `available` | `int >= 0` | units a new reservation may take |
| `sold` | `int >= 0` | units permanently committed by a confirmed purchase |
| `reserved` | `int >= 0` | **derived**, never stored: `total - available - sold` |

### Reservation

| field | type | notes |
|---|---|---|
| `reservation_id` | `str` | `R-` + 12 hex chars |
| `product_id` | `str` | FK → Product |
| `customer_id` | `str` | FK → user; the owner, enforced on every mutation |
| `quantity` | `int > 0` | partial acceptance is not allowed |
| `status` | enum | `ACTIVE` / `PURCHASED` / `CANCELLED` / `EXPIRED` |
| `created_at` | ISO-8601 UTC | |
| `expires_at` | ISO-8601 UTC | **absolute**, so a restart cannot reset a customer's window |

### User registry

`user_id → Role`, seeded in `app/api/auth.py`. Not persisted — identity is a
stub (see README), while authorization is real.

## Stock accounting

Three stored counters, one derived. The design rule is that **every transition
mutates exactly one counter**, so no pair of fields has to be updated together
and there is nothing that can drift out of sync:

| transition | effect |
|---|---|
| reserve | `available -= qty` |
| cancel | `available += qty` |
| expire | `available += qty` |
| purchase | `sold += qty` — `available` untouched, reserve already took it |

`sold` is stored rather than inferred by scanning reservations because spec §2.2
requires tracking both *still available for reservation* and *already
committed*.

### Invariant

```
available + sold + reserved == total     and     available >= 0
```

Asserted by `assert_invariant()` at the end of every service test
(`tests/conftest.py`).

## Reservation state machine

```mermaid
stateDiagram-v2
    [*] --> ACTIVE : reserve (available -= qty)
    ACTIVE --> PURCHASED : confirm purchase (sold += qty)
    ACTIVE --> CANCELLED : cancel (available += qty)
    ACTIVE --> EXPIRED : TTL elapsed, lazy reclaim (available += qty)
    PURCHASED --> [*]
    CANCELLED --> [*]
    EXPIRED --> [*]
```

`ACTIVE` is the only non-terminal state. Any transition out of `PURCHASED`,
`CANCELLED` or `EXPIRED` is rejected with `INVALID_STATE_TRANSITION` (spec §5,
"valid state transitions only") — this is what makes double-purchase and
double-cancel impossible.

## Snapshot format

`sale_state.json`, written via temp file + `os.replace` so a crash mid-write
cannot corrupt it:

```json
{
  "products": {
    "P1": {
      "product_id": "P1", "name": "Widget",
      "total": 100, "available": 65, "sold": 10, "reserved": 25
    }
  },
  "reservations": {
    "R-a1b2c3d4e5f6": {
      "reservation_id": "R-a1b2c3d4e5f6",
      "product_id": "P1", "customer_id": "c1", "quantity": 25,
      "status": "ACTIVE",
      "created_at": "2026-07-30T09:00:00+00:00",
      "expires_at": "2026-07-30T09:20:00+00:00"
    }
  }
}
```

`reserved` is written for readability but ignored on load — it is recomputed
from the other three, so the file can never reintroduce drift.

## Indexes held in memory

| structure | purpose |
|---|---|
| `products: dict[product_id, Product]` | catalog |
| `reservations: dict[reservation_id, Reservation]` | lookup by reference |
| `_active: dict[product_id, dict[reservation_id, Reservation]]` | `ACTIVE` holds only, scanned by the lazy TTL sweep |

`_active` exists so an expiry sweep for one product iterates a structure that is
mutated **only under that product's lock**. Scanning the global reservation dict
instead would mean iterating a container other products' threads are inserting
into — which raises `RuntimeError: dictionary changed size during iteration`, as
the negative-control test demonstrates when the lock is removed.
