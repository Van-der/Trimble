#!/usr/bin/env bash
# Scripted walkthrough of every required flow and every rejection.
#
# Start the server first (single worker -- state is in-memory and per-process):
#     .venv/bin/uvicorn app.main:app --workers 1
#
# Then: bash scripts/demo.sh
set -uo pipefail

BASE="${BASE:-http://127.0.0.1:8000}"
ADMIN=(-H "X-User-Id: admin1" -H "X-Role: ADMIN")
C1=(-H "X-User-Id: c1" -H "X-Role: CUSTOMER")
C2=(-H "X-User-Id: c2" -H "X-Role: CUSTOMER")
JSON=(-H "Content-Type: application/json")

PID="demo-$RANDOM"
pass=0; fail=0

say() { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }

# call <expected-status> <description> <curl args...>
call() {
  local expect="$1" desc="$2"; shift 2
  local body status
  body=$(curl -s -w '\n%{http_code}' "$@")
  status=$(tail -n1 <<<"$body")
  body=$(sed '$d' <<<"$body")
  if [[ "$status" == "$expect" ]]; then
    printf '  \033[32mok\033[0m   %-3s  %s\n' "$status" "$desc"
    pass=$((pass+1))
  else
    printf '  \033[31mFAIL\033[0m %-3s  %s (expected %s)\n' "$status" "$desc" "$expect"
    fail=$((fail+1))
  fi
  printf '       %s\n' "$body"
  LAST_BODY="$body"
}

reservation_id() { sed -n 's/.*"reservation_id":"\([^"]*\)".*/\1/p' <<<"$LAST_BODY"; }

curl -sf "$BASE/health" >/dev/null || {
  echo "Server not reachable at $BASE -- start it with:"
  echo "    .venv/bin/uvicorn app.main:app --workers 1"
  exit 1
}

say "1. Identity is enforced server-side, not taken from the header"
call 401 "unknown user cannot do anything" \
  -X POST "$BASE/admin/products" "${JSON[@]}" -H "X-User-Id: ghost" -H "X-Role: ADMIN" \
  -d "{\"product_id\":\"$PID\",\"name\":\"Widget\",\"quantity\":100}"

call 403 "SPOOF ATTEMPT: customer c1 claims X-Role: ADMIN -> ROLE_MISMATCH" \
  -X POST "$BASE/admin/products" "${JSON[@]}" -H "X-User-Id: c1" -H "X-Role: ADMIN" \
  -d "{\"product_id\":\"$PID\",\"name\":\"Widget\",\"quantity\":100}"

call 403 "customer cannot set up the catalog -> FORBIDDEN" \
  -X POST "$BASE/admin/products" "${JSON[@]}" "${C1[@]}" \
  -d "{\"product_id\":\"$PID\",\"name\":\"Widget\",\"quantity\":100}"

say "2. Sale Admin sets up the sale"
call 201 "admin registers $PID with 100 units" \
  -X POST "$BASE/admin/products" "${JSON[@]}" "${ADMIN[@]}" \
  -d "{\"product_id\":\"$PID\",\"name\":\"Widget\",\"quantity\":100}"

call 409 "duplicate product id rejected" \
  -X POST "$BASE/admin/products" "${JSON[@]}" "${ADMIN[@]}" \
  -d "{\"product_id\":\"$PID\",\"name\":\"Widget\",\"quantity\":50}"

say "3. Availability is visible to any user"
call 200 "all 100 available, 0 reserved, 0 sold" -X GET "$BASE/products/$PID" "${C1[@]}"

say "4. Reserving holds stock away from other customers"
call 201 "c1 reserves 30" -X POST "$BASE/reservations" "${JSON[@]}" "${C1[@]}" \
  -d "{\"product_id\":\"$PID\",\"quantity\":30}"
RES_C1=$(reservation_id)

call 200 "availability now 70, reserved 30" -X GET "$BASE/products/$PID" "${C2[@]}"

say "5. Quantity rules"
call 400 "zero quantity rejected" -X POST "$BASE/reservations" "${JSON[@]}" "${C1[@]}" \
  -d "{\"product_id\":\"$PID\",\"quantity\":0}"
call 400 "negative quantity rejected" -X POST "$BASE/reservations" "${JSON[@]}" "${C1[@]}" \
  -d "{\"product_id\":\"$PID\",\"quantity\":-5}"

say "6. No overselling, and no partial acceptance"
call 409 "c2 asks for 71 of the 70 remaining -> INSUFFICIENT_STOCK" \
  -X POST "$BASE/reservations" "${JSON[@]}" "${C2[@]}" \
  -d "{\"product_id\":\"$PID\",\"quantity\":71}"

say "7. Customers cannot touch each other's reservations"
call 403 "c2 tries to cancel c1's reservation" \
  -X POST "$BASE/reservations/$RES_C1/cancel" "${C2[@]}"
call 403 "c2 tries to purchase c1's reservation" \
  -X POST "$BASE/reservations/$RES_C1/purchase" "${C2[@]}"

say "8. Purchase commits stock; availability is unchanged because reserve took it"
call 200 "c1 confirms purchase -> PURCHASED" \
  -X POST "$BASE/reservations/$RES_C1/purchase" "${C1[@]}"
call 200 "sold 30, available 70, reserved 0" -X GET "$BASE/products/$PID" "${C1[@]}"

say "9. Terminal states are final"
call 409 "double purchase rejected" -X POST "$BASE/reservations/$RES_C1/purchase" "${C1[@]}"
call 409 "cancel after purchase rejected" -X POST "$BASE/reservations/$RES_C1/cancel" "${C1[@]}"

say "10. Cancelling returns stock to availability"
call 201 "c2 reserves 20" -X POST "$BASE/reservations" "${JSON[@]}" "${C2[@]}" \
  -d "{\"product_id\":\"$PID\",\"quantity\":20}"
RES_C2=$(reservation_id)
call 200 "available drops to 50" -X GET "$BASE/products/$PID" "${C2[@]}"
call 200 "c2 cancels -> CANCELLED" -X POST "$BASE/reservations/$RES_C2/cancel" "${C2[@]}"
call 200 "available back to 70, sold still 30" -X GET "$BASE/products/$PID" "${C2[@]}"

printf '\n\033[1m%d passed, %d failed\033[0m\n' "$pass" "$fail"
[[ "$fail" -eq 0 ]] || exit 1
