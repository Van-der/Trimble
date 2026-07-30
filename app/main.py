"""Application wiring.

Run with a SINGLE worker -- state is in-memory and per-process:

    uvicorn app.main:app --workers 1

Interactive walkthrough: http://127.0.0.1:8000/docs
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import routes_admin, routes_public
from app.api.deps import get_service, store
from app.config import RESERVATION_TTL_MINUTES
from app.domain.errors import DomainError


@asynccontextmanager
async def lifespan(app: FastAPI):
    loaded = store.load()
    if loaded:
        get_service().restore(*loaded)
    yield
    # Shutdown snapshot. Atomic write, so a crash mid-flush cannot corrupt it.
    get_service()  # keep the singleton alive through shutdown
    products, reservations = get_service().snapshot()
    store.save(products, reservations)


app = FastAPI(
    title="Flash Sale Inventory Engine",
    description=(
        "Reserve / purchase / cancel against finite flash-sale stock, with no "
        f"overselling under concurrent load. Reservations hold stock for "
        f"{RESERVATION_TTL_MINUTES} minutes.\n\n"
        "**Identity:** send `X-User-Id` and `X-Role` on every request. Seeded "
        "users: `admin1` (ADMIN), `c1` / `c2` / `c3` (CUSTOMER). The role is "
        "verified against a server-side registry, so a claimed role that does "
        "not match is rejected with `ROLE_MISMATCH`."
    ),
    lifespan=lifespan,
)


@app.exception_handler(DomainError)
async def domain_error_handler(request: Request, exc: DomainError):
    """Single mapping point: every domain failure becomes a consistent body.

    {"error": {"code": "...", "message": "..."}}
    """
    return JSONResponse(status_code=exc.http_status, content=exc.as_payload())


app.include_router(routes_admin.router)
app.include_router(routes_public.router)


@app.get("/health", tags=["meta"])
async def health():
    return {"status": "ok"}
