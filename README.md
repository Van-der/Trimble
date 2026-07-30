# Flash Sale Inventory Engine

Reserve / purchase / cancel against finite flash-sale stock, with **no
overselling under concurrent load**.

Python 3.11+ · FastAPI · pytest · in-memory storage with a shutdown snapshot.

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/uvicorn app.main:app --workers 1      # http://127.0.0.1:8000
```

**`--workers 1` is required.** State is in-memory and per-process, so N workers
would mean N independent inventories and the no-oversell guarantee would not
hold across them. Multi-process deployment needs a shared store — see DESIGN.md.

Interactive walkthrough: **http://127.0.0.1:8000/docs** — Swagger renders the
admin and customer routes as two separate sections and lets you set the identity
headers per request.

Scripted walkthrough of every flow and every rejection:

```bash
bash scripts/demo.sh
```

### Streamlit frontend (optional)

With the backend running, in a second terminal:

```bash
.venv/bin/streamlit run frontend/streamlit_app.py     # http://localhost:8501
```

A bare UI: user switcher, catalog table, admin setup form, reserve form, and
per-reservation purchase/cancel buttons. It is a **client only** — no stock
state, no rules. It renders whatever the engine decides, `403`s included, so the
enforcement stays visible rather than being hidden behind a disabled button.

Verify the integration without a browser:

```bash
.venv/bin/python scripts/smoke_frontend.py            # 19 checks
```

## Tests

```bash
.venv/bin/pytest                 # 82 tests
.venv/bin/pytest -m unit         # 27  models, clock, errors, store in isolation
.venv/bin/pytest -m service      # 36  business rules, locking, TTL
.venv/bin/pytest -m api          # 19  routing, identity, status codes
.venv/bin/pytest -m concurrency  #  4  the no-oversell proof
```

The suites are split by unit under test and each runs in isolation, so a failure
names its own layer. No test sleeps — expiry is driven by advancing a
`FakeClock`.

### The oversell proof

`tests/service/test_concurrency.py` contains a **negative control**,
`test_lock_is_load_bearing`, which replaces the product lock with a no-op and
asserts the same scenario breaks. Without it, the passing tests could be passing
for reasons unrelated to the locking. Measured: 5/5 runs broken unlocked, 5/5
correct locked.

What breaks without the lock is not what the usual "the GIL won't save you"
claim predicts — see DESIGN.md, *What actually breaks without the lock*.

## Identity

Send both headers on every request:

| header | example |
|---|---|
| `X-User-Id` | `admin1` |
| `X-Role` | `ADMIN` |

Seeded users:

| user | role |
|---|---|
| `admin1` | ADMIN |
| `c1`, `c2`, `c3` | CUSTOMER |

**Authentication is a stub; authorization is real.** Spec §6 waives a login
system, so `X-User-Id` stands in for a bearer token. The role, however, is
*looked up* in a server-side registry and the claimed header must match it — a
customer sending `X-Role: ADMIN` is rejected with `ROLE_MISMATCH`. A header can
never grant a privilege, at most it can agree with one.

Two enforcement layers, kept separate because they fail differently:

| layer | question | where | failure |
|---|---|---|---|
| Authorization | is this caller an admin? | API dependency | `403 FORBIDDEN` |
| Ownership | is this *your* reservation? | domain service | `403 NOT_RESERVATION_OWNER` |

## Interface

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/admin/products` | ADMIN | register a product and its initial stock |
| GET | `/products` | any | list availability |
| GET | `/products/{id}` | any | `total` / `available` / `reserved` / `sold` |
| POST | `/reservations` | CUSTOMER | reserve stock → reservation reference + `expires_at` |
| GET | `/reservations/{id}` | CUSTOMER | read your own reservation |
| POST | `/reservations/{id}/purchase` | CUSTOMER | confirm purchase (owner only) |
| POST | `/reservations/{id}/cancel` | CUSTOMER | cancel (owner only) |
| GET | `/health` | any | liveness |

Reservations hold stock for **20 minutes**, then the hold is released and the
stock returns to availability.

### Errors

Every failure returns the same shape:

```json
{"error": {"code": "INSUFFICIENT_STOCK", "message": "Only 2 unit(s) ... available"}}
```

| code | status | meaning |
|---|---|---|
| `UNKNOWN_USER` | 401 | missing or unregistered `X-User-Id` |
| `ROLE_MISMATCH` | 403 | claimed role disagrees with the registry |
| `FORBIDDEN` | 403 | wrong role for this endpoint |
| `NOT_RESERVATION_OWNER` | 403 | someone else's reservation |
| `PRODUCT_NOT_FOUND` | 404 | |
| `RESERVATION_NOT_FOUND` | 404 | |
| `INVALID_QUANTITY` | 400 | zero, negative, or non-integer |
| `DUPLICATE_PRODUCT` | 409 | product ID already registered |
| `INSUFFICIENT_STOCK` | 409 | not enough available; partial acceptance is not allowed |
| `INVALID_STATE_TRANSITION` | 409 | already purchased, cancelled, or expired |

## Quick tour with curl

```bash
H_ADMIN='-H "X-User-Id: admin1" -H "X-Role: ADMIN"'
BASE=http://127.0.0.1:8000

# admin sets up the sale
curl -X POST $BASE/admin/products -H 'Content-Type: application/json' \
  -H 'X-User-Id: admin1' -H 'X-Role: ADMIN' \
  -d '{"product_id":"P1","name":"Widget","quantity":100}'

# a customer reserves
curl -X POST $BASE/reservations -H 'Content-Type: application/json' \
  -H 'X-User-Id: c1' -H 'X-Role: CUSTOMER' \
  -d '{"product_id":"P1","quantity":5}'

# ... and confirms
curl -X POST $BASE/reservations/<RES_ID>/purchase \
  -H 'X-User-Id: c1' -H 'X-Role: CUSTOMER'
```

## Persistence

In-memory during the run; an atomic JSON snapshot (`sale_state.json`, temp file
+ `os.replace`) is written on shutdown and reloaded on startup. `expires_at` is
absolute, so a restart does not reset anyone's hold window.

Stated plainly: **a crash between snapshots loses the session.** Spec §6 calls
persistence preferred, not mandatory. Snapshotting on every write would funnel
all writers through one file and defeat the per-product locking — the production
shape is a dirty flag plus a debounced background writer, described in
DESIGN.md.

## Documents

| file | contents |
|---|---|
| [DELIVERABLES.md](DELIVERABLES.md) | spec §7 checklist — start here |
| [DEMO.md](DEMO.md) | walkthrough cheat sheet — commands and what to say |
| [DECISIONS.md](DECISIONS.md) | every choice, the alternatives, and why |
| [DESIGN.md](DESIGN.md) | class diagram, concurrency rationale, tradeoffs |
| [SCHEMA.md](SCHEMA.md) | entities, invariant, state machine, snapshot format |
| [PRD.md](PRD.md) | roles, user stories, acceptance criteria |
| [TRD.md](TRD.md) | stack, architecture, non-functional constraints |

## Out of scope — deliberate, not overlooked

- **Waitlist / back-in-stock notification.** Considered and rejected on the
  merits; the analysis and the design that would work are in DESIGN.md.
- **Multi-product reservations** — would need sorted lock acquisition.
- **Multi-worker deployment** — needs a shared store.
- **Real authentication** — no login, session, or password. Authorization and
  ownership are fully enforced; the stub is *who you are*, not *what you may do*.
- **Durable persistence** — shutdown snapshot only.

## AI usage

Built with Claude (Claude Code). The session was run as an adversarial design
review before any code was written: the assistant was asked to attack each
decision rather than implement the first idea. Three things changed as a direct
result, and each is visible in the code:

1. **A `sold` counter was added.** The original model was `total + available`,
   which cannot report committed stock and so fails spec §2.2 on a technicality.
2. **The core was made synchronous.** The original plan was `async def` +
   `asyncio.Lock`; the review established that with no `await` in the critical
   section the lock is a no-op and the required oversell test could never fail.
3. **The role header stopped being trusted.** The original plan read the role
   from `X-Role`, which any customer could forge to gain admin rights.

A fourth change came out of running the tests rather than the review: the first
negative control did not oversell, which exposed that CPython 3.13 does not
preempt a bare `-=` between non-call instructions. The stress profile was
rebuilt around the failure mode that does reproduce. That correction is written
up in DESIGN.md.
