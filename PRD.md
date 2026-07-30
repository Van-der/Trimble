# Product Requirements — Flash Sale Inventory Engine

> Not a spec §7 deliverable; written to make the requirements auditable against
> the implementation.

## Problem

A flash sale is a time-bounded event with a fixed catalog and finite stock. Many
customers try to buy the same product at the same instant. Selling a unit twice
is worse than refusing a sale: it means a refund, a support ticket, and a broken
promise to a customer who believed they had bought something.

## Goal

Accept or reject every reservation instantly and correctly, and never commit
more units of a product than exist.

## Roles

| Role | Capabilities |
|---|---|
| **Sale Admin** | Register products and initial stock |
| **Customer** | View availability, reserve, confirm purchase, cancel own reservations |

Constraints (spec §3):
- A customer must not confirm or cancel another customer's reservation.
- A customer must not modify catalog or stock setup.
- Violations must produce clear, consistent error responses.

## User stories

1. *As a Sale Admin* I register a product with an initial stock count, so the
   sale has a catalog. — `POST /admin/products`
2. *As any user* I check a product's availability before committing. —
   `GET /products/{id}`
3. *As a Customer* I reserve a quantity and get an immediate accept-with-
   reference or reject-with-reason. — `POST /reservations`
4. *As a Customer* I confirm a reservation, permanently committing the stock. —
   `POST /reservations/{id}/purchase`
5. *As a Customer* I cancel a reservation I no longer want, returning the stock
   to other customers. — `POST /reservations/{id}/cancel`
6. *As a Customer* I am told how long my hold lasts, so I know when it lapses. —
   `message` and `expires_at` on the reserve response
7. *As a Sale Admin* I can see how much stock is held versus already sold. —
   `reserved` and `sold` on availability

## Business rules

| # | Rule | Where enforced | Test |
|---|---|---|---|
| BR-1 | Never commit more units than total stock, including under concurrency | product lock around check-then-act | `test_no_oversell_under_concurrent_reserves`, `test_lock_is_load_bearing` |
| BR-2 | Reserve decisions are immediate; no queuing, no partial acceptance | `InventoryService.reserve` | `test_no_partial_acceptance` |
| BR-3 | Accepted reservations reduce availability until purchased or cancelled | `available -= qty` on reserve | `test_holds_reduce_availability_for_other_customers` |
| BR-4 | A purchased or cancelled reservation cannot be purchased or cancelled again | `_require_active` | `test_double_purchase_rejected`, `test_purchase_after_cancel_rejected` |
| BR-5 | Reservation quantity must be a positive integer | `_require_positive_int` | `test_non_positive_quantity_rejected` |
| BR-6 | Customers act only on their own reservations | `_require_owner` in the domain | `tests/service/test_ownership.py` |
| BR-7 | Only admins may set up the catalog | `require_role(ADMIN)` | `test_customer_cannot_set_up_catalog` |
| BR-8 | Holds expire after 20 minutes and return their stock | lazy `_reclaim_expired` | `tests/service/test_expiry.py` |

BR-8 is an addition, not a spec requirement. Without it a customer who reserves
50 units and walks away strands that stock for the whole sale.

## Acceptance criteria

- 200 concurrent customers competing for 10 units produce exactly 10 winners.
- Removing the lock makes that scenario measurably break (negative control).
- `available + sold + reserved == total` holds after every operation.
- Every rejection returns `{"error": {"code", "message"}}` with the documented
  status.
- The full suite passes, and each suite passes in isolation.

## Explicitly out of scope

Waitlist and back-in-stock notification (analysis in DESIGN.md), multi-product
reservations, multi-worker deployment, real authentication, durable persistence
beyond a shutdown snapshot.
