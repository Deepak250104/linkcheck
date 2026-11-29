"""FastAPI app: the page, POST /api/check and GET /healthz (PRD FR-13; ARCHITECTURE API contract).

Start it with the uvicorn access log off, so no request line (and so no link) is ever written:
    .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
Routes stay thin: the checks live in `app/check/service.py`. Same origin only, so no CORS.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.check import brands, psl, skeleton
from app.check.service import check_link
from app.check.types import InvalidLink
from app.config import trusted_client_header
from app.logs import bind_request_id, clear_request_id, configure_logging, get_logger
from app.ratelimit import RateLimited, RateLimiter, client_address
from app.schemas import CheckRequest, CheckResult

configure_logging()
log = get_logger("api")

STATIC_DIR = Path(__file__).resolve().parent / "static"
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
}
BAD_REQUEST = 'Send the link as JSON, like {"link": "https://example.com"}.'
RATE_LIMITED = "Too many checks right now. Please wait a moment and try again."
SERVER_ERROR = "Something went wrong on our side. Please try again."
TOO_LARGE = "That request is too large. Send just the link."
MAX_BODY_BYTES = (
    8192  # ponytail: Content-Length only; a chunked body is still capped by the field length
)

limiter = RateLimiter()  # one instance: the counts live in this process (ADR-002)


def load_lists() -> None:
    """Read every data file once, so the first check does not pay for it."""
    psl.load_default()
    skeleton.load_default()
    brands.well_known_names()  # also loads the brand file and the Tranco labels


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.lists_loaded = False
    try:
        load_lists()
        app.state.lists_loaded = True
    except Exception as exc:  # noqa: BLE001 - start anyway; /healthz reports it
        log.error("lists_not_loaded", error=type(exc).__name__)
    yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware("http")
async def request_context(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """One request id per request, the security headers on every response, one error log."""
    request_id = bind_request_id()
    try:
        try:
            declared = request.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
                response = JSONResponse({"message": TOO_LARGE}, status_code=413)
            else:
                response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - the one place unexpected errors are logged
            log.error("unhandled_error", error=type(exc).__name__)
            response = JSONResponse({"message": SERVER_ERROR}, status_code=500)
        for name, value in SECURITY_HEADERS.items():
            response.headers[name] = value
        if request.url.path == "/api/check":
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        clear_request_id()


@app.exception_handler(RequestValidationError)
async def bad_request(_request: Request, _exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"message": BAD_REQUEST}, status_code=422)


@app.get("/", include_in_schema=False)
async def page() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/healthz")
async def healthz(request: Request) -> JSONResponse:
    ok = bool(getattr(request.app.state, "lists_loaded", False))
    return JSONResponse({"ok": ok}, status_code=200 if ok else 503)


@app.post("/api/check", response_model=CheckResult)
async def api_check(body: CheckRequest, request: Request) -> Response:
    header = trusted_client_header()
    client = client_address(
        request.headers.get(header) if header else None,
        request.client.host if request.client else None,
    )
    try:
        with limiter.acquire(client):
            result = await check_link(body.link, body.follow)
    except RateLimited as exc:
        log.warning("rate_limited", cap=exc.cap)
        return JSONResponse(
            {"message": RATE_LIMITED},
            status_code=429,
            headers={"Retry-After": str(exc.retry_after)},
        )
    except InvalidLink as exc:
        return JSONResponse({"message": str(exc)}, status_code=422)
    return JSONResponse(result.model_dump(mode="json"))


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
