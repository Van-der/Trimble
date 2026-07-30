"""Spec 3 enforcement at the HTTP edge.

The centrepiece is `test_customer_claiming_admin_is_rejected` -- the spoof
attempt. It is what proves the role is looked up server-side rather than
accepted from the header, which is the difference between real authorization
and a decorative one.
"""
from tests.conftest import headers

PRODUCT = {"product_id": "P9", "name": "Widget", "quantity": 10}


def test_missing_identity_is_401(api_client):
    r = api_client.post("/admin/products", json=PRODUCT)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNKNOWN_USER"


def test_unknown_user_is_401(api_client):
    r = api_client.post("/admin/products", json=PRODUCT, headers=headers("ghost", "ADMIN"))
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNKNOWN_USER"


def test_customer_claiming_admin_is_rejected(api_client):
    """THE ANTI-SPOOFING TEST -- a header must never grant a privilege."""
    r = api_client.post("/admin/products", json=PRODUCT, headers=headers("c1", "ADMIN"))
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "ROLE_MISMATCH"


def test_admin_claiming_customer_is_rejected(api_client):
    r = api_client.post("/admin/products", json=PRODUCT, headers=headers("admin1", "CUSTOMER"))
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "ROLE_MISMATCH"


def test_customer_cannot_set_up_catalog(api_client):
    r = api_client.post("/admin/products", json=PRODUCT, headers=headers("c1", "CUSTOMER"))
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "FORBIDDEN"


def test_admin_cannot_reserve(api_client, seeded_product):
    r = api_client.post(
        "/reservations",
        json={"product_id": "P1", "quantity": 1},
        headers=headers("admin1", "ADMIN"),
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "FORBIDDEN"


def test_customer_cannot_cancel_another_customers_reservation(api_client, seeded_product):
    created = api_client.post(
        "/reservations",
        json={"product_id": "P1", "quantity": 5},
        headers=headers("c1", "CUSTOMER"),
    ).json()

    r = api_client.post(
        f"/reservations/{created['reservation_id']}/cancel",
        headers=headers("c2", "CUSTOMER"),
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "NOT_RESERVATION_OWNER"


def test_customer_cannot_purchase_another_customers_reservation(api_client, seeded_product):
    created = api_client.post(
        "/reservations",
        json={"product_id": "P1", "quantity": 5},
        headers=headers("c1", "CUSTOMER"),
    ).json()

    r = api_client.post(
        f"/reservations/{created['reservation_id']}/purchase",
        headers=headers("c2", "CUSTOMER"),
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "NOT_RESERVATION_OWNER"


def test_role_header_is_case_insensitive(api_client):
    r = api_client.post("/admin/products", json=PRODUCT, headers=headers("admin1", "admin"))
    assert r.status_code == 201
