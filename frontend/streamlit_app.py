"""Bare Streamlit frontend for the Flash Sale Inventory Engine.

    .venv/bin/uvicorn app.main:app --workers 1          # backend, terminal 1
    .venv/bin/streamlit run frontend/streamlit_app.py   # this,    terminal 2

Deliberately thin. It holds no stock state and enforces no business rules --
it sets identity headers and renders whatever the backend decides, errors
included. A UI that hid the 403s would be hiding the enforcement.

The "claim a different role" toggle in the sidebar exists to demonstrate that
the role is verified server-side: tick it, claim ADMIN as a customer, and the
backend answers ROLE_MISMATCH.
"""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from frontend import api  # noqa: E402

st.set_page_config(page_title="Flash Sale Inventory", page_icon="🛒", layout="wide")


def show_error(exc: api.ApiError) -> None:
    st.error(f"**{exc.status} {exc.code}** — {exc.message}")


# ---------------------------------------------------------------- sidebar ---

st.sidebar.title("Identity")
base = st.sidebar.text_input("Backend", api.DEFAULT_BASE)

user_id = st.sidebar.selectbox("X-User-Id", list(api.USERS), key="user")
actual_role = api.USERS[user_id]

spoof = st.sidebar.checkbox("Claim a different role", help="Demonstrates server-side role verification")
role = st.sidebar.selectbox("X-Role", ["ADMIN", "CUSTOMER"],
                            index=["ADMIN", "CUSTOMER"].index(actual_role)) if spoof else actual_role

if spoof and role != actual_role:
    st.sidebar.warning(f"Claiming **{role}**, registered as **{actual_role}** → expect ROLE_MISMATCH")
else:
    st.sidebar.caption(f"Registered role: **{actual_role}**")

if not api.health(base):
    st.error(f"Backend not reachable at {base}. Start it with:\n\n"
             "`.venv/bin/uvicorn app.main:app --workers 1`")
    st.stop()
st.sidebar.success("Backend reachable")

st.sidebar.divider()
st.sidebar.caption(
    "Authentication is a stub; authorization is real. The role is looked up "
    "server-side and the claimed header must match it."
)

# ------------------------------------------------------------------ header ---

st.title("🛒 Flash Sale Inventory")
st.caption(f"Acting as **{user_id}** with role **{role}** · reservations hold stock for 20 minutes")

# ---------------------------------------------------------------- catalog ---

st.subheader("Catalog")
try:
    products = api.list_products(user_id, role, base)
    if products:
        st.dataframe(products, width="stretch", hide_index=True,
                     column_order=["product_id", "name", "total", "available", "reserved", "sold"])
        st.caption("available + reserved + sold = total, after every operation")
    else:
        st.info("No products yet. Switch to **admin1** to set up the sale.")
except api.ApiError as exc:
    products = []
    show_error(exc)

product_ids = [p["product_id"] for p in products]

# ------------------------------------------------------------------ admin ---

st.subheader("Sale Admin")
with st.form("create_product", clear_on_submit=True):
    cols = st.columns([2, 3, 2, 2])
    new_id = cols[0].text_input("Product ID", "P1")
    new_name = cols[1].text_input("Name", "Widget")
    new_qty = cols[2].number_input("Initial stock", value=100, step=1)
    cols[3].markdown("<br>", unsafe_allow_html=True)
    if cols[3].form_submit_button("Create product", width="stretch"):
        try:
            api.create_product(new_id, new_name, int(new_qty), user_id, role, base)
            st.success(f"Created **{new_id}** with {int(new_qty)} units")
            st.rerun()
        except api.ApiError as exc:
            show_error(exc)
st.caption("Admin-only. As a customer this returns 403 FORBIDDEN — the enforcement is server-side, not hidden by the UI.")

# --------------------------------------------------------------- customer ---

st.subheader("Customer")
with st.form("reserve", clear_on_submit=True):
    cols = st.columns([3, 2, 2])
    pick = cols[0].selectbox("Product", product_ids or ["— none —"])
    qty = cols[1].number_input("Quantity", value=5, step=1)
    cols[2].markdown("<br>", unsafe_allow_html=True)
    if cols[2].form_submit_button("Reserve", width="stretch"):
        try:
            res = api.reserve(pick, int(qty), user_id, role, base)
            st.session_state.setdefault("reservations", []).append(res["reservation_id"])
            st.success(f"Reserved **{res['quantity']}** × {res['product_id']} → `{res['reservation_id']}`")
            st.info(res["message"])
            st.rerun()
        except api.ApiError as exc:
            show_error(exc)

# ----------------------------------------------------------- reservations ---

st.subheader("Reservations")
st.caption("Every reservation created in this session, by any user — so you can "
           "try acting on someone else's and watch it get rejected.")

known = st.session_state.get("reservations", [])
if not known:
    st.info("None yet.")

for reservation_id in reversed(known):
    try:
        res = api.get_reservation(reservation_id, user_id, role, base)
        owner, status, detail = res["customer_id"], res["status"], f"{res['quantity']} × {res['product_id']}"
    except api.ApiError as exc:
        owner, status, detail = "—", exc.code, exc.message

    cols = st.columns([4, 2, 2, 1, 1])
    cols[0].code(reservation_id, language=None)
    cols[1].write(detail)
    cols[2].write(f"**{status}** · owner `{owner}`")
    if cols[3].button("Purchase", key=f"buy-{reservation_id}", width="stretch"):
        try:
            api.purchase(reservation_id, user_id, role, base)
            st.success(f"Purchased `{reservation_id}`")
            st.rerun()
        except api.ApiError as exc:
            show_error(exc)
    if cols[4].button("Cancel", key=f"cancel-{reservation_id}", width="stretch"):
        try:
            api.cancel(reservation_id, user_id, role, base)
            st.success(f"Cancelled `{reservation_id}`")
            st.rerun()
        except api.ApiError as exc:
            show_error(exc)

st.divider()
st.caption(
    "This UI is a client only. No stock state, no rules — the engine decides. "
    "The no-oversell guarantee is proven in `tests/service/test_concurrency.py`, "
    "not here: a browser cannot generate the concurrency that matters."
)
