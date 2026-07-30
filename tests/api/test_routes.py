"""HTTP adapter: routing, status codes, response shape.

Business rules are NOT retested here -- they belong to tests/service, where
they run faster and without a transport in the way. This suite only proves the
wiring maps domain outcomes onto the right HTTP responses.
"""
from tests.conftest import headers

ADMIN = headers("admin1", "ADMIN")
C1 = headers("c1", "CUSTOMER")
C2 = headers("c2", "CUSTOMER")


def test_admin_creates_product(api_client):
    r = api_client.post(
        "/admin/products",
        json={"product_id": "P2", "name": "Gadget", "quantity": 50},
        headers=ADMIN,
    )
    assert r.status_code == 201
    assert r.json() == {
        "product_id": "P2", "name": "Gadget",
        "total": 50, "available": 50, "sold": 0, "reserved": 0,
    }


def test_availability_reports_all_four_counters(api_client, seeded_product):
    r = api_client.get("/products/P1", headers=C1)
    assert r.status_code == 200
    assert set(r.json()) >= {"total", "available", "sold", "reserved"}


def test_list_products(api_client, seeded_product):
    r = api_client.get("/products", headers=C1)
    assert r.status_code == 200
    assert [p["product_id"] for p in r.json()] == ["P1"]


def test_reserve_returns_reference_and_ttl_message(api_client, seeded_product):
    r = api_client.post("/reservations", json={"product_id": "P1", "quantity": 5}, headers=C1)
    assert r.status_code == 201
    body = r.json()
    assert body["reservation_id"].startswith("R-")
    assert body["status"] == "ACTIVE"
    assert body["expires_at"]
    assert "20 minutes" in body["message"]


def test_purchase_and_cancel_happy_paths(api_client, seeded_product):
    a = api_client.post("/reservations", json={"product_id": "P1", "quantity": 5}, headers=C1).json()
    b = api_client.post("/reservations", json={"product_id": "P1", "quantity": 5}, headers=C2).json()

    assert api_client.post(f"/reservations/{a['reservation_id']}/purchase", headers=C1).json()["status"] == "PURCHASED"
    assert api_client.post(f"/reservations/{b['reservation_id']}/cancel", headers=C2).json()["status"] == "CANCELLED"

    product = api_client.get("/products/P1", headers=C1).json()
    assert (product["sold"], product["available"], product["reserved"]) == (5, 95, 0)


def test_insufficient_stock_maps_to_409(api_client, seeded_product):
    r = api_client.post("/reservations", json={"product_id": "P1", "quantity": 101}, headers=C1)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "INSUFFICIENT_STOCK"


def test_invalid_quantity_maps_to_400(api_client, seeded_product):
    r = api_client.post("/reservations", json={"product_id": "P1", "quantity": 0}, headers=C1)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "INVALID_QUANTITY"


def test_unknown_product_maps_to_404(api_client):
    r = api_client.get("/products/nope", headers=C1)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "PRODUCT_NOT_FOUND"


def test_terminal_state_maps_to_409(api_client, seeded_product):
    res = api_client.post("/reservations", json={"product_id": "P1", "quantity": 5}, headers=C1).json()
    api_client.post(f"/reservations/{res['reservation_id']}/purchase", headers=C1)

    r = api_client.post(f"/reservations/{res['reservation_id']}/purchase", headers=C1)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


def test_every_error_body_has_the_same_shape(api_client, seeded_product):
    responses = [
        api_client.get("/products/nope", headers=C1),
        api_client.post("/reservations", json={"product_id": "P1", "quantity": -1}, headers=C1),
        api_client.post("/admin/products", json={"product_id": "X", "name": "X", "quantity": 1}, headers=C1),
    ]
    for r in responses:
        assert set(r.json()["error"]) == {"code", "message"}
