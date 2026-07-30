"""Service provider, kept in one place so tests can override it.

The process-wide singleton is why the app must run with a **single Uvicorn
worker**: state is in-memory, so N workers would mean N independent
inventories and the no-oversell guarantee would not hold across them.
"""
from app.config import RESERVATION_TTL, STATE_FILE
from app.domain.clock import SystemClock
from app.domain.service import InventoryService
from app.storage.json_store import JsonStore

store = JsonStore(STATE_FILE)
_service = InventoryService(clock=SystemClock(), store=store, ttl=RESERVATION_TTL)


def get_service() -> InventoryService:
    return _service
