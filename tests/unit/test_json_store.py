"""Snapshot round-trip and atomic write."""
from app.domain.clock import FakeClock
from app.domain.models import ReservationStatus
from app.domain.service import InventoryService
from app.storage.json_store import JsonStore


def test_load_returns_none_when_no_file(tmp_path):
    assert JsonStore(tmp_path / "missing.json").load() is None


def test_round_trip_preserves_counters_and_absolute_expiry(tmp_path):
    store = JsonStore(tmp_path / "state.json")
    clock = FakeClock()
    original = InventoryService(clock=clock, store=store)
    original.add_product("P1", "Widget", 100)
    bought = original.reserve("c1", "P1", 10)
    original.confirm_purchase("c1", bought.reservation_id)
    held = original.reserve("c2", "P1", 25)

    store.save(*original.snapshot())

    restored = InventoryService(clock=clock, store=store)
    restored.restore(*store.load())

    product = restored.get_availability("P1")
    assert (product.total, product.available, product.sold) == (100, 65, 10)
    assert product.reserved == 25
    assert restored.get_reservation(held.reservation_id).expires_at == held.expires_at


def test_active_holds_stay_expirable_after_restore(tmp_path):
    """A restart must not orphan live holds -- their stock must still return."""
    store = JsonStore(tmp_path / "state.json")
    clock = FakeClock()
    original = InventoryService(clock=clock, store=store)
    original.add_product("P1", "Widget", 100)
    held = original.reserve("c1", "P1", 40)
    store.save(*original.snapshot())

    restored = InventoryService(clock=clock, store=store)
    restored.restore(*store.load())
    clock.advance(minutes=21)

    assert restored.get_availability("P1").available == 100
    assert restored.get_reservation(held.reservation_id).status is ReservationStatus.EXPIRED


def test_write_leaves_no_temp_file_behind(tmp_path):
    store = JsonStore(tmp_path / "state.json")
    svc = InventoryService(clock=FakeClock(), store=store)
    svc.add_product("P1", "Widget", 5)
    store.save(*svc.snapshot())

    assert (tmp_path / "state.json").exists()
    assert list(tmp_path.glob("*.tmp")) == []
    assert store.dirty is False
