# Walkthrough Cheat Sheet

Keep this open on a second screen. Every command below has been rehearsed —
the expected output is what actually appears.

**Three terminals.** T1 = backend, T2 = commands, T3 = Streamlit UI (optional,
steps 6b and 7).

---

## Quick reference — everything, by terminal

All commands run from the `Trimble/` directory.

### T2 · Setup (once, before they arrive)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/streamlit run frontend/streamlit_app.py   # Enter to skip the email prompt, then Ctrl-C
rm -f sale_state.json
```

### T2 · Tests — **no server needed**

```bash
.venv/bin/pytest                       # 82 passed   everything
.venv/bin/pytest -m unit               # 27 passed   models, clock, errors, store
.venv/bin/pytest -m service            # 36 passed   business rules, locking, TTL
.venv/bin/pytest -m api                # 19 passed   routing, identity, status codes
.venv/bin/pytest -m concurrency -vv    #  4 passed   the no-oversell proof ⭐
```

`-vv`, not `-v` — `pytest.ini` sets `-q`, which cancels a single `-v`.

### T1 · Backend — leave running

```bash
.venv/bin/uvicorn app.main:app --workers 1
```
→ API `http://127.0.0.1:8000` · Swagger `http://127.0.0.1:8000/docs`

Single worker is required: state is in-memory and per-process.

### T3 · Streamlit UI — leave running *(optional)*

```bash
.venv/bin/streamlit run frontend/streamlit_app.py
```
→ `http://localhost:8501`

### T2 · Live checks — **T1 must be running**

```bash
bash scripts/demo.sh                          # 21 passed   every flow + every rejection
.venv/bin/python scripts/smoke_frontend.py    # 19 passed   frontend client, no browser
```

### Shutdown

`Ctrl-C` in T3, then T1. Then `rm -f sale_state.json` in T2 to reset.

| | runs in | needs backend? | long-running |
|---|---|---|---|
| `pytest` (all variants) | T2 | no | no |
| `uvicorn` | **T1** | — | **yes** |
| `streamlit` | **T3** | yes | **yes** |
| `scripts/demo.sh` | T2 | **yes** | no |
| `scripts/smoke_frontend.py` | T2 | **yes** | no |
| `curl` snippets | T2 | **yes** | no |

---

## 0 · Before they arrive (2 min, do it once)

```bash
cd Trimble
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pytest                      # warm up: 82 passed
rm -f sale_state.json                 # start from a clean slate
```

Streamlit prompts for an email the very first time it runs — trigger that now,
not in front of the evaluator:

```bash
.venv/bin/streamlit run frontend/streamlit_app.py    # press Enter, then Ctrl-C
```

---

## 1 · Open with the checklist (30 s)

Show **`DELIVERABLES.md`** — every spec §7 item mapped to an artifact.

> "Everything the brief asks for, and where it lives. Two Mermaid diagrams, the
> implementation, 82 tests. Let me show you the one that matters first."

---

## 2 · The oversell proof ⭐ *lead with this*

**T2:**
```bash
.venv/bin/pytest -m concurrency -vv
```

**You'll see:**
```
tests/service/test_concurrency.py::test_no_oversell_under_concurrent_reserves PASSED
tests/service/test_concurrency.py::test_no_oversell_when_purchases_interleave_with_reserves PASSED
tests/service/test_concurrency.py::test_engine_is_correct_under_stress PASSED
tests/service/test_concurrency.py::test_lock_is_load_bearing PASSED
4 passed, 78 deselected
```

> "200 threads compete for 10 units and exactly 10 win. But a passing test
> proves nothing on its own — so the fourth one is a **negative control**. It
> replaces the product lock with a no-op and asserts the same scenario
> *breaks*. That's what makes the other three mean something."

**Then open `tests/service/test_concurrency.py` and read the module docstring
aloud.** This is your strongest moment:

> "The obvious claim is 'the GIL won't save you, the decrement loses updates.'
> That's wrong for this code. CPython 3.13 only checks the eval breaker at call
> boundaries and loop back-edges, so a bare `available -= qty` between two
> non-call instructions isn't preempted in practice. What actually breaks is the
> shared reservation index — one thread iterates a product's active holds while
> another inserts, and you get `RuntimeError: dictionary changed size during
> iteration`. I found that by writing the negative control and watching it fail
> to fail. The lock is still required: on a free-threaded build the decrement
> genuinely races, and any future `await` in that section reopens the window."

**If they ask you to run the race interactively — T2:**
```bash
.venv/bin/python - <<'EOF'
import threading
from concurrent.futures import ThreadPoolExecutor
from app.domain.clock import FakeClock
from app.domain.service import InventoryService
from app.domain.errors import InsufficientStock

svc = InventoryService(clock=FakeClock()); svc.add_product("P1", "Widget", 10)
barrier = threading.Barrier(200)
def attempt(i):
    barrier.wait()
    try: svc.reserve(f"c{i}", "P1", 1); return True
    except InsufficientStock: return False
with ThreadPoolExecutor(max_workers=200) as ex:
    print("accepted:", sum(ex.map(attempt, range(200))), "of 10 units")
print("available:", svc.get_availability("P1").available)
EOF
```
**Output:** `accepted: 10 of 10 units` / `available: 0`

---

## 3 · The full suite and its layers (30 s)

**T2:**
```bash
.venv/bin/pytest                  # 82 passed
.venv/bin/pytest -m unit          # 27 passed
.venv/bin/pytest -m service       # 36 passed
.venv/bin/pytest -m api           # 19 passed
```

> "Split by unit under test, each runnable in isolation, so a failure names its
> own layer. The API suite asserts status codes and wiring only — business
> rules are tested at the service layer, where they run without a transport in
> the way. And no test sleeps; expiry is driven by advancing a fake clock."

---

## 4 · Start the server

**T1:**
```bash
.venv/bin/uvicorn app.main:app --workers 1
```

> "Single worker, deliberately. State is in-memory and per-process — four
> workers would mean four independent inventories and the guarantee wouldn't
> hold across them. That's in the README, not something to discover later."

---

## 5 · Scripted end-to-end (1 min)

**T2:**
```bash
bash scripts/demo.sh
```

**Ends with:** `21 passed, 0 failed`

Covers, in order: identity enforcement → admin setup → duplicate rejection →
availability → reserve → quantity rules → oversell rejection → ownership →
purchase → terminal states → cancel.

> "Every required flow and every rejection, with the expected status code
> asserted on each."

---

## 6 · The two user profiles ⭐ *second-strongest moment*

**T2** — the point is the *same endpoint*, only the identity header changes:

```bash
BASE=http://127.0.0.1:8000
BODY='{"product_id":"X1","name":"Widget","quantity":100}'

curl -s -w '  [%{http_code}]\n' -X POST $BASE/admin/products -H 'Content-Type: application/json' \
  -H 'X-User-Id: admin1' -H 'X-Role: ADMIN'    -d "$BODY"

curl -s -w '  [%{http_code}]\n' -X POST $BASE/admin/products -H 'Content-Type: application/json' \
  -H 'X-User-Id: c1'     -H 'X-Role: CUSTOMER' -d "$BODY"

curl -s -w '  [%{http_code}]\n' -X POST $BASE/admin/products -H 'Content-Type: application/json' \
  -H 'X-User-Id: c1'     -H 'X-Role: ADMIN'    -d "$BODY"

curl -s -w '  [%{http_code}]\n' -X POST $BASE/admin/products -H 'Content-Type: application/json' \
  -H 'X-User-Id: ghost'  -H 'X-Role: ADMIN'    -d "$BODY"
```

**You'll see:**
```
{"product_id":"X1", ... }                                              [201]
{"error":{"code":"FORBIDDEN","message":"...requires role ADMIN..."}}   [403]
{"error":{"code":"ROLE_MISMATCH","message":"User 'c1' claimed role
          'ADMIN' but is registered as 'CUSTOMER'."}}                  [403]
{"error":{"code":"UNKNOWN_USER","message":"Unknown user 'ghost'."}}    [401]
```

**Linger on the third.**

> "Authentication is a stub — the brief waived login, so `X-User-Id` stands in
> for a bearer token. Authorization is real. If I simply trusted `X-Role`, any
> customer could send one header and rewrite the catalog. The role is looked up
> server-side and the claim has to match. A header can never grant a privilege,
> at most it can agree with one."

Then open **http://127.0.0.1:8000/docs**:

> "Swagger renders admin and customer as separate sections and lets you set the
> headers per request — the two-dashboard split, no UI required."

---

## 6b · Streamlit UI *(optional — the visual demo)*

**T3:**
```bash
.venv/bin/streamlit run frontend/streamlit_app.py
```
→ **http://localhost:8501**

If you'd rather prove the integration without a browser, **T2:**
```bash
.venv/bin/python scripts/smoke_frontend.py       # → 19 passed, 0 failed
```

**Click-through, roughly 90 seconds:**

| # | Action | What to point at |
|---|---|---|
| 1 | Sidebar user = **admin1** → *Sale Admin* → Create `P1`, Widget, 100 | Catalog table appears: `total 100 · available 100 · reserved 0 · sold 0` |
| 2 | Sidebar user → **c1** → *Customer* → Reserve `P1` × 30 | `available 70 · reserved 30` — the hold is subtracted immediately |
| 3 | *Reservations* → **Purchase** | `sold 30`, **`available` stays 70** |
| 4 | Sidebar user → **c2** | The row now reads `NOT_RESERVATION_OWNER` — c2 cannot even read it |
| 5 | As **c2**, use the *Sale Admin* form | Red **`403 FORBIDDEN`** on screen |
| 6 | Sidebar → tick **Claim a different role** → pick **ADMIN** → submit the admin form | Red **`403 ROLE_MISMATCH`** ⭐ |

> "The UI holds no stock state and enforces no rules — it sets the identity
> headers and renders whatever the engine decides. Note the admin form stays
> enabled for customers on purpose: greying it out would *hide* the enforcement.
> The 403 is the demonstration."

**On step 3**, the line worth saying:

> "Purchase raises `sold` but leaves `available` alone, because reserve already
> took those units. One counter per transition — that's what makes drift
> impossible."

**On step 6:**

> "The role is looked up server-side. A header can never grant a privilege, at
> most it can agree with one."

⚠️ **Do not use the UI to argue concurrency.** A browser cannot generate the
race that matters. If asked, go back to step 2 — `pytest -m concurrency`.

---

## 7 · Expiry without waiting 20 minutes

**T2:**
```bash
.venv/bin/pytest tests/service/test_expiry.py -vv
```

> "The TTL isn't in the brief — I added it because otherwise a customer who
> reserves 50 units and walks away strands that stock for the whole sale. The
> clock is injected, so tests advance a fake clock instead of sleeping. Note the
> boundary test at 19 minutes, and that purchased reservations never expire."

---

## 8 · Persistence across restart

**T1** — `Ctrl-C`, then:
```bash
head -20 sale_state.json
.venv/bin/uvicorn app.main:app --workers 1
```

**T2:**
```bash
curl -s http://127.0.0.1:8000/products -H 'X-User-Id: c1' -H 'X-Role: CUSTOMER'
```

`sold` and `available` come back unchanged, and `expires_at` is still absolute.

> "Written atomically — temp file plus `os.replace` — so a crash mid-write can't
> corrupt it. Expiries are stored absolute so a restart doesn't reset anyone's
> hold window. But a crash *between* snapshots loses the session, and that's a
> stated tradeoff. Snapshotting on every write would funnel every writer through
> one file and defeat the per-product locking."

---

## 9 · Close on the design docs

- **`DECISIONS.md` §3** — six decisions reversed during review. The `sold`
  counter (spec §2.2), the async→sync reversal, the `X-Role` spoofing fix.
- **`DESIGN.md`** — class diagram, concurrency rationale, tradeoffs table.
- **`SCHEMA.md`** — state machine, and the invariant
  `available + sold + reserved == total`, asserted after every service test.

> "The waitlist idea is written up in DESIGN.md as considered and rejected —
> notify-then-race doesn't change who wins, it just synchronises everyone into a
> stampede. The version that works is FIFO auto-allocation inside the lock, and
> that's what I'd build next."

---

## Fast answers

| Q | A |
|---|---|
| Why Python for concurrency? | See §2 — the honest answer is better than the slogan |
| Prove the lock does something | `pytest -m concurrency` — negative control removes it |
| Four workers? | Four inventories. `--workers 1`, stated in the README |
| Why doesn't purchase decrement `available`? | Reserve already did — one counter per transition |
| Deadlock? | Impossible — one lock per request. Multi-product needs sorted acquisition |
| Anyone can send `X-Role: ADMIN` | No — registry is the authority, returns `ROLE_MISMATCH` |
| Why no waitlist? | Solves nothing; the design that works is documented |
| What next? | FIFO waitlist, shared store for multi-worker, min-heap expiry index |

## If something goes wrong

| Problem | Fix |
|---|---|
| Port 8000 busy | `--port 8001`, and `BASE=http://127.0.0.1:8001` |
| `demo.sh` says server unreachable | T1 isn't running, or wrong port: `BASE=http://127.0.0.1:8001 bash scripts/demo.sh` |
| Test names not showing | Use `-vv` — `pytest.ini` sets `-q`, which cancels a single `-v` |
| Stale state confusing a demo | `rm -f sale_state.json` and restart the server |
| Streamlit says "Backend not reachable" | T1 isn't running. If T1 is on a non-default port, change **Backend** in the sidebar |
| Streamlit port 8501 busy | `.venv/bin/streamlit run frontend/streamlit_app.py --server.port 8502` |
| Streamlit asks for an email on first run | Press Enter to skip |
