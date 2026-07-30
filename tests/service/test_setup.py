"""Sale Admin catalog setup."""
import pytest

from app.domain.errors import DuplicateProduct, InvalidQuantity


def test_add_product_sets_all_stock_available(service):
    product = service.add_product("P1", "Widget", 100)

    assert product.total == 100
    assert product.available == 100
    assert product.sold == 0
    assert product.reserved == 0


def test_duplicate_product_id_rejected(service, seeded_product):
    with pytest.raises(DuplicateProduct):
        service.add_product("P1", "Different Widget", 5)


@pytest.mark.parametrize("bad", [0, -5])
def test_non_positive_initial_stock_rejected(service, bad):
    with pytest.raises(InvalidQuantity):
        service.add_product("P2", "Gadget", bad)


def test_list_products_reports_every_product(service):
    service.add_product("P1", "Widget", 10)
    service.add_product("P2", "Gadget", 20)
    assert {p.product_id for p in service.list_products()} == {"P1", "P2"}
