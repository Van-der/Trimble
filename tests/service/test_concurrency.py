"""The headline suite: no overselling under genuine concurrent load.

Four tests, and the pairing is the point:

1. ``test_no_oversell_under_concurrent_reserves`` -- 200 threads race for 10
   units; exactly 10 win.
2. ``test_no_oversell_when_purchases_interleave_with_reserves`` -- settlement
   racing against itself.
3. ``test_engine_is_correct_under_stress`` -- the locked engine under the exact
   conditions that destroy the unlocked one.
4. ``test_lock_is_load_bearing`` -- the NEGATIVE CONTROL. Replace the product
   lock with a no-op and the same scenario reliably breaks. Without this, the
   tests above could be passing for reasons unrelated to the locking.

WHAT THE UNLOCKED ENGINE ACTUALLY DOES -- worth knowing before claiming "the
GIL doesn't save you", because the naive version of that claim is wrong here.
On CPython 3.13 the eval breaker is checked at call boundaries and loop
back-edges, not between arbitrary bytecodes. A bare ``available -= qty`` sitting
between two non-call instructions is therefore *not* preempted in practice, so
the unlocked failure is not usually a lost decrement. What breaks first is the
shared reservation index: one thread iterates a product's active holds while
another inserts into it, and CPython raises ``RuntimeError: dictionary changed
size during iteration``. The observed damage is corrupted state plus dropped
reservations, which is at least as bad as a miscount.

Two reasons that does not make the lock optional:
  * the guarantee must not rest on a CPython implementation detail -- on a
    free-threaded build (PEP 703) the decrement itself genuinely races;
  * any future ``await``, DB call, or validation helper inside the critical
    section introduces a preemption point and reopens the lost-update window.

These tests drive ``InventoryService`` directly with real OS threads. Going
through ``TestClient`` would serialize the calls and prove nothing.
"""
import contextlib
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.domain.clock import FakeClock
from app.domain.errors import InsufficientStock
from app.domain.service import InventoryService

# Stress profile that reliably breaks the unlocked engine (5/5 runs) while the
# locked engine stays correct (5/5 runs).
STRESS_SEED = 500      # pre-existing active holds, so expiry sweeps iterate a real list
STRESS_STOCK = 1000
STRESS_THREADS = 500
SWITCH_INTERVAL = 1e-6  # forces frequent GIL handoffs; default 5ms hides the race


@contextlib.contextmanager
def _aggressive_thread_switching():
    previous = sys.getswitchinterval()
    sys.setswitchinterval(SWITCH_INTERVAL)
    try:
        yield
    finally:
        sys.setswitchinterval(previous)


class _NoLock:
    """Stand-in providing no mutual exclusion at all."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _build(stock: int, seed: int = 0) -> InventoryService:
    svc = InventoryService(clock=FakeClock())
    svc.add_product("P1", "Widget", stock)
    for i in range(seed):
        svc.reserve(f"seed{i}", "P1", 1)
    return svc


def _hammer(svc: InventoryService, threads: int) -> tuple[int, list[str]]:
    """Fire `threads` simultaneous 1-unit reserves.

    Returns (accepted, unexpected_errors). A Barrier releases every thread at
    the same instant to maximise overlap on the check-then-act window.
    """
    barrier = threading.Barrier(threads)
    unexpected: list[str] = []

    def attempt(i: int) -> bool:
        barrier.wait()
        try:
            svc.reserve(f"c{i}", "P1", 1)
            return True
        except InsufficientStock:
            return False
        except Exception as exc:  # state corruption shows up here
            unexpected.append(type(exc).__name__)
            return False

    with ThreadPoolExecutor(max_workers=threads) as ex:
        accepted = sum(ex.map(attempt, range(threads)))
    return accepted, unexpected


def _is_correct(svc: InventoryService, accepted: int, errors: list[str],
                stock: int, seed: int) -> bool:
    product = svc.get_availability("P1")
    return (
        not errors
        and accepted + seed == stock
        and product.available == 0
        and product.reserved == stock
        and product.available + product.sold + product.reserved == product.total
    )


@pytest.mark.concurrency
def test_no_oversell_under_concurrent_reserves():
    """200 customers, 10 units. Exactly 10 may win."""
    svc = _build(stock=10)
    with _aggressive_thread_switching():
        accepted, errors = _hammer(svc, threads=200)

    assert errors == [], f"unexpected failures: {errors}"
    assert accepted == 10, f"expected exactly 10 winners, got {accepted}"
    product = svc.get_availability("P1")
    assert product.available == 0
    assert product.reserved == 10
    assert product.available + product.sold + product.reserved == product.total


@pytest.mark.concurrency
def test_no_oversell_when_purchases_interleave_with_reserves():
    """Settlement racing against itself must not double-commit."""
    svc = _build(stock=50)
    reservations = [svc.reserve(f"c{i}", "P1", 1) for i in range(50)]
    barrier = threading.Barrier(50)

    def settle(res):
        barrier.wait()
        svc.confirm_purchase(res.customer_id, res.reservation_id)

    with _aggressive_thread_switching(), ThreadPoolExecutor(max_workers=50) as ex:
        list(ex.map(settle, reservations))

    product = svc.get_availability("P1")
    assert product.sold == 50
    assert product.available == 0
    assert product.reserved == 0
    assert product.available + product.sold + product.reserved == product.total


@pytest.mark.concurrency
@pytest.mark.slow
def test_engine_is_correct_under_stress():
    """The locked engine under the exact profile that breaks the unlocked one."""
    svc = _build(stock=STRESS_STOCK, seed=STRESS_SEED)
    with _aggressive_thread_switching():
        accepted, errors = _hammer(svc, threads=STRESS_THREADS)

    assert errors == [], f"locked engine must never corrupt state, saw: {errors}"
    assert _is_correct(svc, accepted, errors, STRESS_STOCK, STRESS_SEED)


@pytest.mark.concurrency
@pytest.mark.slow
def test_lock_is_load_bearing(monkeypatch):
    """NEGATIVE CONTROL -- remove the lock and the same scenario breaks.

    This is what gives the tests above their meaning. Retried a few times
    because losing a race is probabilistic; the claim is that an unlocked
    engine misbehaves, not that it does so on every single run.
    """
    monkeypatch.setattr(InventoryService, "_lock_for", lambda self, pid: _NoLock())

    outcomes = []
    for _ in range(3):
        svc = _build(stock=STRESS_STOCK, seed=STRESS_SEED)
        with _aggressive_thread_switching():
            accepted, errors = _hammer(svc, threads=STRESS_THREADS)
        if not _is_correct(svc, accepted, errors, STRESS_STOCK, STRESS_SEED):
            product = svc.get_availability("P1")
            outcomes.append(
                f"errors={set(errors)} accepted={accepted} available={product.available}"
            )
            break

    assert outcomes, (
        "the unlocked engine stayed correct across 3 stress runs -- the "
        "concurrency tests may not be exercising a real race"
    )
