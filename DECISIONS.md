# Decision Log & Demonstration Runbook

Two halves:

- **Part 1 — Decisions.** Every significant choice, the alternatives that were
  on the table, why this one won, and the follow-up question to expect.
- **Part 2 — Demonstration.** Exact commands to exercise every deliverable.

Design was reviewed adversarially *before* any code was written — each decision
was attacked rather than accepted. Three choices were reversed as a result, and
a fourth was corrected by running the tests. Those reversals are in §3; they are
the most useful part of this document.

---

# Part 1 — Decisions

## 1. Foundation

### 1.1 Language and interface — **Python + FastAPI (REST)**

| Option | Verdict |
|---|---|
| **Python + FastAPI** | **Chosen.** Fastest path to a runnable REST interface, and `/docs` gives an interactive demo surface for free |
| Java + Spring Boot | Strongest built-in concurrency story, but framework scaffolding would eat a third of the time budget |
| Python + CLI | Cheapest to build; a single-process CLI makes concurrent requests look artificial |
| C# / plain Java | Viable; less familiar, and no free Swagger UI |

**Why:** the budget was the binding constraint. FastAPI gives a REST interface,
request validation, and Swagger with almost no ceremony.

**Expect to be asked:** *"Python for a concurrency problem — doesn't the GIL make
this trivial or impossible?"* Neither. See §3.4, which is the most interesting
finding in the project.

### 1.2 Interface style — **REST over CLI**

Spec §6 allows either. REST was chosen because concurrent access is native to
it, and because Swagger doubles as the §7.3 interface summary. A CLI would have
needed a bespoke harness to make concurrency visible at all.

### 1.3 Storage — **In-memory + shutdown snapshot**

| Option | Verdict |
|---|---|
| **In-memory, single worker, stated explicitly** | **Chosen.** Correct and fast; the single-worker constraint is stated up front rather than discovered |
| In-memory + JSON snapshot on every write | Originally chosen, then **cut** — see §3.5 |
| SQLite with conditional `UPDATE` | Pushes correctness into the DB and survives restarts, but SQLite serializes writers, so it is a hidden global lock |
| Pure in-memory, no persistence | Gives up an easy point; §6 calls persistence preferred |

**Landed on:** in-memory authoritative, one atomic snapshot on shutdown
(temp file + `os.replace`), reloaded on startup.

**Expect to be asked:** *"What happens with four workers?"* Four independent
inventories, and the guarantee does not hold across them. Hence
`--workers 1`, stated in the README rather than left to be found.

---

## 2. The core mechanics

### 2.1 Concurrency granularity — **One lock per product**

| Option | Verdict |
|---|---|
| **Per-product `threading.Lock`** | **Chosen.** Reservations on different products never contend |
| Single global lock | Trivially correct, kills throughput; the honest fallback |
| Atomic CAS / compare-and-swap loop | Lock-free and elegant for a counter, but reserve must update the counter *and* index a reservation atomically — two states, one CAS |
| DB transaction + row lock | Defers correctness to the database; SQLite would serialize writers anyway |

**Why:** finest granularity that stays deadlock-free.

### 2.2 Reservation scope — **Single product per reservation**

| Option | Verdict |
|---|---|
| **One product per reservation** | **Chosen.** One lock per request ⇒ **deadlock impossible by construction** |
| Multi-product, sorted lock acquisition | Impressive, and real extra complexity in atomicity and rollback |
| Multi-product under a global lock | Correct, but throws away the per-product design |

**Expect to be asked:** *"How would you extend to a multi-product cart?"* Acquire
locks in sorted `product_id` order; the sort is what prevents the cycle. Named
in `DESIGN.md` as the known extension.

### 2.3 Stock model — **`total` + `available` + `sold`, `reserved` derived**

| Option | Verdict |
|---|---|
| **`total` + `available` + `sold`** | **Chosen** after correction — see §3.1 |
| `total` + `available` only | Initially chosen; **fails spec §2.2**, which requires tracking committed stock |
| Derive everything from the reservation ledger | Cannot drift at all, but read cost grows with reservation volume |
| Event / append-only log | Best audit trail, far too much code for the budget |

**The property worth pointing at:** every transition mutates **exactly one**
counter.

| transition | effect |
|---|---|
| reserve | `available -= qty` |
| cancel | `available += qty` |
| expire | `available += qty` |
| purchase | `sold += qty` — `available` untouched, reserve already took it |

Because no operation writes two counters, the standard objection to
multi-counter stock models — that the fields drift apart — does not apply.

**Expect to be asked:** *"Why doesn't purchase decrement `available`?"* Because
reserve already did. Decrementing again would double-count, and that is exactly
the bug this table exists to make impossible.

### 2.4 Reservation expiry — **20-minute TTL, lazy reclaim**

Not a spec requirement. Added because without it, a customer who reserves 50
units and walks away strands that stock for the entire sale.

| Option | Verdict |
|---|---|
| **20 min TTL + lazy reclaim on access** | **Chosen.** No background thread, so no second writer competing for product locks |
| TTL + background sweeper thread | More realistic; adds a concurrent writer that must then be defended |
| No TTL — out of scope | Spec-literal, but leaves an obvious hole |
| Store `expires_at`, don't enforce | Documented behaviour that never happens is worse than an admitted cut |

Three supporting details:

- **One constant** (`app/config.py`), quoted directly in the customer message,
  so the docs cannot drift from the timer.
- **`expires_at` is absolute**, not a remaining duration, so a restart cannot
  silently reset everyone's window.
- **`Clock` is injected.** A 20-minute TTL is untestable against the wall clock;
  every expiry test advances `FakeClock` and no test sleeps.

**Expect to be asked:** *"Lazy reclaim means stock isn't freed at the exact
moment of expiry."* Correct. It is freed before any decision that depends on it,
which is what actually matters, and it buys the absence of a second writer.

### 2.5 Identity — **Headers + server-side registry**

| Option | Verdict |
|---|---|
| **`X-User-Id` + `X-Role`, verified against a seeded registry** | **Chosen** after correction — see §3.3 |
| Trust `X-Role` as sent | Initially chosen; **spoofable** — any customer could claim ADMIN |
| Registry lookup only, drop `X-Role` | Equally secure; the header is kept because it makes each curl self-describing and makes mismatch a demonstrable rejection |
| Query / body params | Mixes identity with payload |
| Full login / token system | Explicitly waived by §6, and it would have cost the oversell test |

**The line to use:** *authentication is a deliberate stub; authorization is
real.* `X-User-Id` stands in for a bearer token. The role is **looked up**, and
the claimed header must match — a header can never grant a privilege, at most it
can agree with one.

**Two enforcement layers, kept separate** because they fail differently:

| layer | question | where | failure |
|---|---|---|---|
| Authorization | is this caller an admin? | API dependency | `403 FORBIDDEN` |
| Ownership | is this *your* reservation? | domain service | `403 NOT_RESERVATION_OWNER` |

Ownership lives in the domain, not the route — otherwise it could not be tested
without going through HTTP.

### 2.6 Route layout — **`/admin` prefix**

| Option | Verdict |
|---|---|
| **Separate `/admin` router prefix** | **Chosen.** Roles visible in the URL; Swagger renders two sections — the "two dashboards" effect at zero UI cost |
| Flat routes, role on the dependency | Simpler; separation visible in code but not in the URL |
| Separate ports for admin and customer | **Rejected — enforces nothing.** Anyone can call either port, and the role check is still needed |
| Custom HTML dashboard | Rejected during the build; a bare Streamlit UI was added afterwards — §4.4 |

---

## 3. Decisions reversed during review

The most defensible part of the project. Each was a real error caught before it
shipped.

### 3.1 `total + available` → `total + available + sold`

**The problem.** Spec §2.2 requires tracking *"how much stock is still available
for new reservations **and how much has already been committed**."* With only
`total` and `available`, "how many sold?" needs a full scan of the reservation
list. A spec requirement failed on a technicality.

**The fix.** One extra integer — and it turned out *better* than the
three-counter model originally offered, because it yields the
one-counter-per-transition property in §2.3.

### 3.2 `async def` + `asyncio.Lock` → sync domain, async API edge

**The problem.** This one is subtle and it invalidates a required deliverable.

```python
async def reserve(product_id, qty):
    async with locks[product_id]:
        if product.available >= qty:      # no await
            product.available -= qty       # no await
```

asyncio is a single-threaded cooperative loop — a coroutine yields only at an
`await`. There is **no `await` in that critical section**, so the check-then-act
is already atomic and the `asyncio.Lock` is a **no-op**.

That is survivable as a design. It is not survivable as a deliverable: spec §7.5
demands a test validating oversell prevention. Under a fully async design,
firing 100 concurrent reserves at 10 units yields exactly 10 successes **with
the lock deleted**. The headline test could never fail. A test that cannot fail
proves nothing.

**The fix.** The domain core is synchronous and guarded by `threading.Lock`; the
API layer stays `async def` and delegates to it. The guarantee is now real under
any host, and the tests drive it with genuine OS threads.

| Option | Verdict |
|---|---|
| **Sync domain + async API edge** | **Chosen.** Real threads, real race, test genuinely fails without the lock |
| Keep async, insert `await asyncio.sleep(0)` | Works, but the race is manufactured |
| Switch to plain `def` endpoints | Coherent; abandons the async interface |
| Keep the no-op lock and explain it | Ships a required test that cannot fail |

### 3.3 Trusted `X-Role` → verified against a registry

**The problem.** If `X-Role: ADMIN` is simply believed, a customer sending one
extra header can rewrite catalog stock — a direct violation of §3. "The spec
waived login" is not a defence: no login was required, but *no enforcement at
all* is a different thing.

**The fix.** Five lines. The registry is the authority; the header is checked
against it. `test_customer_claiming_admin_is_rejected` is the anti-spoofing
test.

### 3.4 The oversell test failed for the wrong reason — *found by running it*

Not a design review finding. The first negative control — remove the lock,
assert the same scenario oversells — **passed the lock check and refused to
oversell**. Which meant the positive test might also have been proving nothing.

**Cause.** On CPython 3.13 the eval breaker is checked at **call boundaries and
loop back-edges**, not between arbitrary bytecodes. A bare `available -= qty`
sitting between two non-call instructions is not preempted in practice. So the
popular claim — *"the GIL won't save you, the decrement loses updates"* — is
**wrong for this exact code**.

**What actually breaks unlocked** is the shared reservation index: one thread
iterates a product's active holds during the expiry sweep while another inserts
into it, and CPython raises `RuntimeError: dictionary changed size during
iteration`. Measured damage: dropped reservations and inconsistent counters.

**The fix.** The stress profile was rebuilt around the failure mode that does
reproduce — 500 seeded holds, 500 threads, `sys.setswitchinterval(1e-6)`.
Measured **5/5 runs broken unlocked, 5/5 correct locked**.

**Why the lock is still required**, and this is the part to say out loud:

1. The guarantee must not rest on a CPython implementation detail. On a
   free-threaded build (PEP 703) the decrement itself genuinely races.
2. Any future `await`, DB call, or validation helper inside the critical section
   introduces a preemption point and reopens the lost-update window.

### 3.5 Background debounced writer → shutdown-only snapshot

Cut when the budget dropped from 60 minutes to 30. Persistence is "preferred,
not mandatory" (§6), so it was the designated cut line — the oversell test was
not.

The design reasoning survives even at full budget: snapshotting synchronously on
every write would funnel **every writer through one file**, serializing them and
defeating the per-product locking the whole design rests on. The production
shape is a dirty flag set under the lock plus a debounced background writer,
described in `DESIGN.md`.

### 3.6 A 10-vs-20-minute contradiction

The first expiry answer specified a 10-minute timer with a customer message
saying 20 minutes. Caught in review. Resolved to a single named constant quoted
directly in the message, so the two can never disagree again.

---

## 4. Deliberately rejected

Each of these is a decision to state proactively, so it reads as a judgement
rather than an oversight.

### 4.1 Waitlist / back-in-stock notification

Proposed during design: notify watchers when stock frees up, first to reserve
wins. **Rejected on the merits, not just on time.**

- **It changes no outcome.** Without it, whoever polls fastest and reserves
  first wins. With it, whoever reacts fastest and reserves first wins. It
  synchronizes clients into a stampede rather than solving anything.
- **The notifications are mostly lies.** Delivery must fire either *inside* the
  lock — I/O in the critical section, stalling every reserve on that product —
  or *after* releasing it, by which time another customer may already have taken
  the unit.
- **Thundering herd.** One unit released, 200 watchers notified, 199 rejected.

**The design that does work**, written up for future scope: a FIFO waitlist that
**auto-allocates** released stock to the next customer *inside the existing
critical section*. That converts a race into fairness, and the hand-off is
atomic because it happens under a lock already held. It needs a short TTL on the
auto-created hold, since it creates a hold for someone who is not present —
which is why the waitlist and expiry features are coupled.

### 4.2 Login page

Waived by §6, and inside a 30-minute budget it would have cost the oversell
test — the single most valuable artifact in the submission.

### 4.3 Separate admin / customer ports

Enforces nothing on its own: nothing stops a customer calling the admin port,
and the role check would still be needed. Real as network topology, theatre as
application-level authorization.

### 4.4 Custom HTML dashboard — replaced by Streamlit after the core was done

A hand-rolled HTML/JS dashboard was rejected during the build: not a §7
deliverable, and inside a 30-minute budget it would have cost the oversell test.

Once the core was complete and green, a **bare Streamlit frontend** was added
instead (`frontend/streamlit_app.py`). It is ~150 lines, it depends on nothing
in the backend, and no backend file changed to accommodate it.

The design rule that made it worth having: **the UI holds no state and enforces
no rules.** It sets identity headers and renders whatever the engine decides,
errors included. A frontend that greyed out the admin form for customers would
be *hiding* the enforcement — so the form stays enabled and the `403 FORBIDDEN`
is rendered on screen. The sidebar has a "claim a different role" toggle for the
same reason: it lets you produce `ROLE_MISMATCH` live.

Swagger at `/docs` remains the better tool for demonstrating *authorization*,
because it makes the header the only variable. Streamlit is the better tool for
demonstrating *the domain* — watching `available`, `reserved` and `sold` move as
you reserve, purchase and cancel.

---

## 5. Scope under a 30-minute budget

Build order put graded artifacts first so an overrun would cost an ungraded
document rather than a passing test suite.

| Priority | Item | Outcome |
|---|---|---|
| 1 | Domain service + locking | shipped |
| 2 | Oversell test + service suite | shipped |
| 3 | REST API + api suite | shipped |
| 4 | `SCHEMA.md`, `DESIGN.md`, `README.md` | shipped |
| 5 | `PRD.md`, `TRD.md` (not §7 deliverables) | shipped |
| — | Background snapshot writer | cut to shutdown-only |
| — | Waitlist | cut, documented |

---

# Part 2 — Demonstration

## Setup

```bash
cd Trimble
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Demo 1 — The full suite (30 seconds)

```bash
.venv/bin/pytest
```

**Expect:** `82 passed`

Then show the split — a failure names its own layer:

```bash
.venv/bin/pytest -m unit       # 27  models, clock, errors, store in isolation
.venv/bin/pytest -m service    # 36  business rules, locking, TTL
.venv/bin/pytest -m api        # 19  routing, identity, status codes
```

**Say:** the API suite asserts status codes and wiring only. Business rules are
tested at the service layer, where they run without a transport in the way.

## Demo 2 — The oversell proof ⭐ *lead with this*

```bash
.venv/bin/pytest -m concurrency -vv
```

**Expect:** 4 passed, including `test_lock_is_load_bearing`.
(`-vv`, not `-v` — `pytest.ini` sets `-q`, which cancels a single `-v`.)

**Say:** the first test proves 200 threads competing for 10 units produce
exactly 10 winners. The one that matters is the **negative control** —
`test_lock_is_load_bearing` replaces the product lock with a no-op and asserts
the *same scenario breaks*. Without it, the passing test could be passing for
reasons unrelated to the locking.

Then open `tests/service/test_concurrency.py` and walk the module docstring —
that is where §3.4 lives. The honest version of "the GIL won't save you" is a
much stronger answer than the slogan.

**If asked to prove it interactively:**

```bash
.venv/bin/python - <<'EOF'
import threading
from concurrent.futures import ThreadPoolExecutor
from app.domain.clock import FakeClock
from app.domain.service import InventoryService
from app.domain.errors import InsufficientStock

svc = InventoryService(clock=FakeClock())
svc.add_product("P1", "Widget", 10)
barrier = threading.Barrier(200)

def attempt(i):
    barrier.wait()
    try:
        svc.reserve(f"c{i}", "P1", 1); return True
    except InsufficientStock:
        return False

with ThreadPoolExecutor(max_workers=200) as ex:
    print("accepted:", sum(ex.map(attempt, range(200))), "of 10 units")
print("available:", svc.get_availability("P1").available)
EOF
```

**Expect:** `accepted: 10 of 10 units` / `available: 0`

## Demo 3 — Scripted end-to-end walkthrough

Terminal 1:

```bash
.venv/bin/uvicorn app.main:app --workers 1
```

**Say immediately:** single worker is required — state is in-memory and
per-process, so N workers would mean N independent inventories.

Terminal 2:

```bash
bash scripts/demo.sh
```

**Expect:** `21 passed, 0 failed`, covering in order: identity enforcement →
admin setup → availability → reserve → quantity rules → oversell rejection →
ownership → purchase → terminal states → cancel.

## Demo 4 — The two user profiles

The persuasive part is the **same endpoint with only the identity header
varied**, so the variable is isolated:

```bash
BASE=http://127.0.0.1:8000
BODY='{"product_id":"X1","name":"Widget","quantity":100}'

# 201 — admin may set up the catalog
curl -s -X POST $BASE/admin/products -H 'Content-Type: application/json' \
  -H 'X-User-Id: admin1' -H 'X-Role: ADMIN' -d "$BODY"

# 403 FORBIDDEN — customer may not
curl -s -X POST $BASE/admin/products -H 'Content-Type: application/json' \
  -H 'X-User-Id: c1' -H 'X-Role: CUSTOMER' -d "$BODY"

# 403 ROLE_MISMATCH — SPOOF ATTEMPT: c1 claims to be an admin
curl -s -X POST $BASE/admin/products -H 'Content-Type: application/json' \
  -H 'X-User-Id: c1' -H 'X-Role: ADMIN' -d "$BODY"

# 401 UNKNOWN_USER — unregistered identity
curl -s -X POST $BASE/admin/products -H 'Content-Type: application/json' \
  -H 'X-User-Id: ghost' -H 'X-Role: ADMIN' -d "$BODY"
```

**Linger on the third one.** It is the proof the role is derived server-side
rather than accepted from the header.

Then open **http://127.0.0.1:8000/docs** — Swagger renders `admin` and
`customer` as separate tagged sections, headers settable per request. That is
the admin-vs-customer dashboard split with no UI written.

## Demo 5 — Expiry without waiting 20 minutes

```bash
.venv/bin/pytest tests/service/test_expiry.py -vv
```

**Say:** `Clock` is injected, so tests advance a `FakeClock` instead of
sleeping. A 20-minute TTL is otherwise untestable inside an interview slot.
Note `test_hold_still_valid_just_before_ttl` — the boundary case — and
`test_purchased_reservations_never_expire`.

## Demo 6 — Persistence across restart

With the server from Demo 3 still holding state:

```bash
# Ctrl-C the server, then:
cat sale_state.json | head -20
.venv/bin/uvicorn app.main:app --workers 1 &
sleep 3
curl -s http://127.0.0.1:8000/products -H 'X-User-Id: c1' -H 'X-Role: CUSTOMER'
```

**Expect:** `sold` and `available` unchanged, and `expires_at` still absolute —
a restart does not reset anyone's hold window.

**Say:** the write is atomic (temp file + `os.replace`), so a crash mid-write
cannot corrupt the file. But a crash *between* snapshots loses the session, and
that is a stated tradeoff, not an oversight.

---

## Document map

| file | contents |
|---|---|
| `DELIVERABLES.md` | spec §7 checklist — hand this over first |
| `DECISIONS.md` | this file — choices, alternatives, runbook |
| `DESIGN.md` | class diagram, concurrency rationale, tradeoffs |
| `SCHEMA.md` | entities, invariant, state machine, snapshot format |
| `README.md` | run instructions, interface summary, error codes |
| `PRD.md` / `TRD.md` | requirements and technical reference |

## Questions to be ready for

| Question | Answer |
|---|---|
| "Why Python for a concurrency problem?" | §3.4 — and the honest answer is more interesting than the slogan |
| "Prove your lock does something." | `pytest -m concurrency` — the negative control removes it and asserts breakage |
| "What if two workers?" | Two inventories; guarantee holds per process only. `--workers 1`, stated in the README |
| "Why doesn't purchase decrement `available`?" | Reserve already did — §2.3 |
| "Deadlock?" | Impossible by construction — one lock per request. Multi-product would need sorted acquisition |
| "Anyone can send `X-Role: ADMIN`." | No — the registry is the authority; that request returns `ROLE_MISMATCH` |
| "Expiry isn't in the spec." | Correct, it was added — without it an abandoned hold strands stock for the whole sale |
| "Why no waitlist?" | §4.1 — notify-then-race solves nothing; the design that works is documented |
| "What would you do next?" | FIFO waitlist with auto-allocation, shared store for multi-worker, min-heap expiry index |
