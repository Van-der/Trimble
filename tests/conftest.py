"""Shared fixtures.

Suite markers are applied automatically by directory, so no test needs a
decorator and `pytest -m service` always selects the right set.
"""
from datetime import datetime, timezone

import pytest

from app.domain.clock import FakeClock
from app.domain.service import InventoryService


def pytest_collection_modifyitems(config, items):
    for item in items:
        path = str(item.fspath).replace("\\", "/")
        for suite in ("unit", "service", "api"):
            if f"/tests/{suite}/" in path:
                item.add_marker(getattr(pytest.mark, suite))


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock(start=datetime(2026, 1, 1, tzinfo=timezone.utc))


@pytest.fixture
def service(fake_clock) -> InventoryService:
    """Fresh service per test -- no suite depends on another's state."""
    return InventoryService(clock=fake_clock)


@pytest.fixture
def seeded_product(service):
    return service.add_product("P1", "Widget", 100)


@pytest.fixture
def api_client(service):
    from fastapi.testclient import TestClient

    from app.api.deps import get_service
    from app.main import app

    # Deliberately not used as a context manager: that would run the lifespan,
    # which loads and writes the real sale_state.json. Tests must not touch it.
    app.dependency_overrides[get_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()


def assert_invariant(service: InventoryService, product_id: str = "P1") -> None:
    """available + sold + reserved == total, for every reachable state."""
    p = service.get_availability(product_id)
    assert p.available + p.sold + p.reserved == p.total, (
        f"stock invariant broken: available={p.available} sold={p.sold} "
        f"reserved={p.reserved} total={p.total}"
    )
    assert p.available >= 0, "availability went negative -- oversold"
    assert p.reserved >= 0, "reserved went negative"


def headers(user_id: str, role: str) -> dict:
    return {"X-User-Id": user_id, "X-Role": role}
