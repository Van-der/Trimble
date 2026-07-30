# Deliverables — spec §7 checklist

Start here. Every item the challenge asks for, and where it lives.

| § | Deliverable | Artifact | Status |
|---|---|---|---|
| 7.1 | Class diagram (Mermaid) | [DESIGN.md](DESIGN.md#class-diagram) | ✅ |
| 7.2 | Data schema | [SCHEMA.md](SCHEMA.md) | ✅ |
| 7.3 | Interface summary | [README.md](README.md#interface) + live Swagger at `/docs` | ✅ |
| 7.4 | Working implementation | `app/` — `uvicorn app.main:app --workers 1` | ✅ |
| — | Streamlit frontend (extra) | `frontend/streamlit_app.py` | ✅ |
| 7.5 | Unit tests incl. oversell prevention | `tests/` — 82 passing | ✅ |
| 7.6 | AI usage review (in-person) | [README.md](README.md#ai-usage) | ✅ prepared |

Design rationale, rejected alternatives, and a step-by-step walkthrough script:
**[DECISIONS.md](DECISIONS.md)**.

## Mermaid diagrams

| diagram | file | renders |
|---|---|---|
| Class diagram — object model and relationships | `DESIGN.md` | ```mermaid classDiagram``` |
| Reservation state machine | `SCHEMA.md` | ```mermaid stateDiagram-v2``` |

## Executable

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

.venv/bin/uvicorn app.main:app --workers 1    # http://127.0.0.1:8000
.venv/bin/pytest                              # 82 passing
bash scripts/demo.sh                          # 21 scripted checks, live

.venv/bin/streamlit run frontend/streamlit_app.py   # http://localhost:8501
.venv/bin/python scripts/smoke_frontend.py          # 19 client checks
```

Single worker is required — state is in-memory and per-process.

Four demo surfaces, in the order worth showing them:

1. `bash scripts/demo.sh` — 21 checks covering every flow and every rejection.
2. **Streamlit UI** — the visual walkthrough: watch `available` / `reserved` /
   `sold` move, and see 403s rendered rather than hidden.
3. `/docs` — Swagger, admin and customer routes as separate sections, headers
   settable per request. Best for authorization, since the header is the only
   variable.
4. `pytest -m api` — spec §3 rules encoded as assertions.

## Functional requirements (§4)

| # | Requirement | Endpoint | Status |
|---|---|---|---|
| 1 | Set up sale inventory | `POST /admin/products` | ✅ |
| 2 | View availability | `GET /products/{id}` | ✅ |
| 3 | Reserve stock, immediate accept/reject | `POST /reservations` | ✅ |
| 4 | Confirm purchase | `POST /reservations/{id}/purchase` | ✅ |
| 5 | Cancel reservation | `POST /reservations/{id}/cancel` | ✅ |

## Business rules (§5)

| Rule | Status | Evidence |
|---|---|---|
| No overselling, including under concurrency | ✅ | `test_no_oversell_under_concurrent_reserves` + negative control |
| Instant decision, no partial acceptance | ✅ | `test_no_partial_acceptance` |
| Stock holds on reserve | ✅ | `test_holds_reduce_availability_for_other_customers` |
| Valid state transitions only | ✅ | `tests/service/test_lifecycle.py` |
| Positive-integer quantities only | ✅ | `test_non_positive_quantity_rejected`, `test_bool_is_not_a_valid_quantity` |

## Technical requirements (§6)

| Requirement | Status | Notes |
|---|---|---|
| Object-oriented design, separated responsibilities | ✅ | `api` / `domain` / `storage`; domain imports no framework |
| Stored data for the app lifetime | ✅ | in-memory + shutdown snapshot (restart round-trip verified) |
| Runnable application interface | ✅ | REST + Swagger |
| Concurrency-safe reservations, documented | ✅ | per-product locks; [DESIGN.md](DESIGN.md#concurrency) |
| Unit tests, all passing | ✅ | 82 passing |

## Test inventory

| suite | count | run |
|---|---|---|
| `tests/unit` | 27 | `pytest -m unit` |
| `tests/service` | 36 | `pytest -m service` |
| `tests/api` | 19 | `pytest -m api` |
| **total** | **82** | `pytest` |

`pytest -m concurrency` selects the 4 that prove the oversell guarantee,
including `test_lock_is_load_bearing` — the negative control that removes the
lock and asserts the same scenario breaks. Measured 5/5 broken unlocked, 5/5
correct locked.

## Verified

- [x] `pytest` — 82 passed
- [x] each suite passes in isolation (`-m unit`, `-m service`, `-m api`)
- [x] negative control stable across 5 consecutive runs
- [x] `scripts/demo.sh` — 21/21 against a live server
- [x] `scripts/smoke_frontend.py` — 19/19 frontend client against a live server
- [x] Streamlit UI driven end-to-end headlessly (create → reserve → purchase →
      cancel, plus `FORBIDDEN` / `ROLE_MISMATCH` / `NOT_RESERVATION_OWNER`);
      no backend file changed to accommodate it
- [x] restart round-trip: `sold`/`available` and absolute `expires_at` survive
- [x] both Mermaid blocks use ```` ```mermaid ```` fences

## Consciously out of scope

Each is a decision, not an omission — rationale in [DESIGN.md](DESIGN.md#tradeoffs-and-what-was-cut).

| item | why |
|---|---|
| Waitlist / back-in-stock notification | Notify-then-race changes no outcome and creates a stampede; the design that works (FIFO auto-allocation under the lock) is written up but not built |
| Multi-product reservations | Would need sorted lock acquisition; single-product keeps deadlock impossible by construction |
| Multi-worker deployment | In-memory state is per-process; needs a shared store |
| Real authentication | Waived by §6. Authorization and ownership *are* enforced — the stub is who you are, not what you may do |
| Durable persistence | Shutdown snapshot only; per-write snapshots would serialize all writers and defeat per-product locking |
