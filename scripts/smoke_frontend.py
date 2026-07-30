"""Verifies the frontend's API client against a live backend.

Exercises exactly the calls the Streamlit UI makes, without a browser -- so a
broken integration fails here rather than in front of an evaluator.

    .venv/bin/uvicorn app.main:app --workers 1     # terminal 1
    .venv/bin/python scripts/smoke_frontend.py     # terminal 2
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from frontend import api  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else api.DEFAULT_BASE
PID = f"ui-{random.randint(1000, 9999)}"

passed = failed = 0


def check(description, fn, expect_code=None):
    """expect_code=None means the call must succeed."""
    global passed, failed
    try:
        result = fn()
        if expect_code:
            print(f"  FAIL  {description}: expected {expect_code}, call succeeded")
            failed += 1
            return None
        print(f"  ok    {description}")
        passed += 1
        return result
    except api.ApiError as exc:
        if exc.code == expect_code:
            print(f"  ok    {description}  -> {exc.status} {exc.code}")
            passed += 1
        else:
            print(f"  FAIL  {description}: expected {expect_code}, got {exc.status} {exc.code}")
            failed += 1
        return None


if not api.health(BASE):
    sys.exit(f"Backend not reachable at {BASE}. Start it with:\n"
             "    .venv/bin/uvicorn app.main:app --workers 1")

print(f"\nSmoke-testing the Streamlit client against {BASE}\n")

print("Identity")
check("unknown user rejected",
      lambda: api.list_products("ghost", "CUSTOMER", BASE), "UNKNOWN_USER")
check("spoofed role rejected (c1 claiming ADMIN)",
      lambda: api.create_product(PID, "W", 10, "c1", "ADMIN", BASE), "ROLE_MISMATCH")
check("customer cannot create products",
      lambda: api.create_product(PID, "W", 10, "c1", "CUSTOMER", BASE), "FORBIDDEN")

print("\nAdmin")
check("admin creates product", lambda: api.create_product(PID, "Widget", 100, "admin1", "ADMIN", BASE))
check("duplicate rejected",
      lambda: api.create_product(PID, "Widget", 50, "admin1", "ADMIN", BASE), "DUPLICATE_PRODUCT")

print("\nCatalog")
products = check("list products", lambda: api.list_products("c1", "CUSTOMER", BASE))
assert any(p["product_id"] == PID for p in products), "new product missing from listing"
product = check("read availability", lambda: api.get_product(PID, "c1", "CUSTOMER", BASE))
assert product["available"] == 100 and product["sold"] == 0, product

print("\nReserve")
res = check("c1 reserves 30", lambda: api.reserve(PID, 30, "c1", "CUSTOMER", BASE))
rid = res["reservation_id"]
after = api.get_product(PID, "c1", "CUSTOMER", BASE)
assert (after["available"], after["reserved"]) == (70, 30), after
print(f"  ok    availability dropped to {after['available']}, reserved {after['reserved']}")
passed += 1
check("zero quantity rejected",
      lambda: api.reserve(PID, 0, "c1", "CUSTOMER", BASE), "INVALID_QUANTITY")
check("oversell rejected",
      lambda: api.reserve(PID, 71, "c2", "CUSTOMER", BASE), "INSUFFICIENT_STOCK")

print("\nOwnership")
check("c2 cannot purchase c1's reservation",
      lambda: api.purchase(rid, "c2", "CUSTOMER", BASE), "NOT_RESERVATION_OWNER")
check("c2 cannot cancel c1's reservation",
      lambda: api.cancel(rid, "c2", "CUSTOMER", BASE), "NOT_RESERVATION_OWNER")

print("\nSettlement")
check("c1 purchases", lambda: api.purchase(rid, "c1", "CUSTOMER", BASE))
settled = api.get_product(PID, "c1", "CUSTOMER", BASE)
assert (settled["sold"], settled["available"], settled["reserved"]) == (30, 70, 0), settled
print(f"  ok    sold {settled['sold']}, available {settled['available']} (unchanged -- reserve took it)")
passed += 1
check("double purchase rejected",
      lambda: api.purchase(rid, "c1", "CUSTOMER", BASE), "INVALID_STATE_TRANSITION")

print("\nCancel returns stock")
res2 = check("c2 reserves 20", lambda: api.reserve(PID, 20, "c2", "CUSTOMER", BASE))
check("c2 cancels", lambda: api.cancel(res2["reservation_id"], "c2", "CUSTOMER", BASE))
final = api.get_product(PID, "c2", "CUSTOMER", BASE)
assert (final["available"], final["sold"]) == (70, 30), final
assert final["available"] + final["reserved"] + final["sold"] == final["total"]
print(f"  ok    back to available {final['available']}, invariant holds")
passed += 1

print(f"\n{passed} passed, {failed} failed\n")
sys.exit(1 if failed else 0)
