"""Thin HTTP client for the inventory API.

Kept separate from the Streamlit UI so the integration can be smoke-tested
against a live backend without a browser -- see scripts/smoke_frontend.py.

The frontend is a *client*. It holds no stock state and enforces no rules: it
sends identity headers and renders whatever the backend decides. Every business
rule stays server-side, which is the point -- a UI that hid the 403s would be
hiding the enforcement.
"""
import httpx

DEFAULT_BASE = "http://127.0.0.1:8000"

# Mirrors the server-side registry in app/api/auth.py. Used only to pre-fill the
# role picker -- the server is still the authority and will reject a mismatch.
USERS = {"admin1": "ADMIN", "c1": "CUSTOMER", "c2": "CUSTOMER", "c3": "CUSTOMER"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message
        super().__init__(f"{status} {code}: {message}")


def _headers(user_id: str, role: str) -> dict:
    return {"X-User-Id": user_id, "X-Role": role}


def _call(method: str, path: str, user_id: str, role: str,
          base: str = DEFAULT_BASE, json: dict | None = None):
    response = httpx.request(
        method, f"{base}{path}", headers=_headers(user_id, role), json=json, timeout=5
    )
    if response.status_code >= 400:
        try:
            error = response.json()["error"]
        except Exception:
            error = {"code": "HTTP_ERROR", "message": response.text[:200]}
        raise ApiError(response.status_code, error["code"], error["message"])
    return response.json()


def health(base: str = DEFAULT_BASE) -> bool:
    try:
        return httpx.get(f"{base}/health", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def list_products(user_id, role, base=DEFAULT_BASE):
    return _call("GET", "/products", user_id, role, base)


def get_product(product_id, user_id, role, base=DEFAULT_BASE):
    return _call("GET", f"/products/{product_id}", user_id, role, base)


def create_product(product_id, name, quantity, user_id, role, base=DEFAULT_BASE):
    return _call("POST", "/admin/products", user_id, role, base,
                 json={"product_id": product_id, "name": name, "quantity": quantity})


def reserve(product_id, quantity, user_id, role, base=DEFAULT_BASE):
    return _call("POST", "/reservations", user_id, role, base,
                 json={"product_id": product_id, "quantity": quantity})


def purchase(reservation_id, user_id, role, base=DEFAULT_BASE):
    return _call("POST", f"/reservations/{reservation_id}/purchase", user_id, role, base)


def cancel(reservation_id, user_id, role, base=DEFAULT_BASE):
    return _call("POST", f"/reservations/{reservation_id}/cancel", user_id, role, base)


def get_reservation(reservation_id, user_id, role, base=DEFAULT_BASE):
    return _call("GET", f"/reservations/{reservation_id}", user_id, role, base)
