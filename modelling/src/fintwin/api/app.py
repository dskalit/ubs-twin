"""FastAPI app ``fintwin.api.app:app`` (plan 05 §2).

Run locally: ``uvicorn fintwin.api.app:app --reload --port 8000`` (from ``modelling/``; the package must be
installed with ``pip install -e modelling``). Every non-2xx body validates against ``contracts/error.schema.json``.
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fintwin.api.errors import ApiError, from_exception
from fintwin.api.limits import MULTIPART_OVERHEAD, UPLOAD_PATH, BodyLimitMiddleware, too_large
from fintwin.api.service import ScenarioRunner, Service, get_scenario_runner, parse_json_bytes
from fintwin.api.settings import Settings, load_settings

log = logging.getLogger("fintwin.api")


def _error_response(error: ApiError) -> JSONResponse:
    """The contract body. A 500 never carries internals: its message is fixed and its only detail is a
    request id, under which the real cause is logged."""
    if error.code == "INTERNAL_ERROR":
        request_id = uuid.uuid4().hex[:12]
        log.error("internal error, request %s: %s %s", request_id, error.message, error.details)
        error = ApiError("INTERNAL_ERROR", "an internal error occurred; quote the request id when reporting it",
                         {"request_id": request_id})
    return JSONResponse(error.body(), status_code=error.status)


async def _read_part(upload: UploadFile | str, limit: int, field: str) -> bytes:
    """Bytes of an uploaded file part or a plain form field; 413 above ``limit``."""
    data = upload.encode("utf-8") if isinstance(upload, str) else await upload.read(limit + 1)
    if len(data) > limit:
        raise too_large(limit).with_details(field=field)
    return data


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return _error_response(exc)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return _error_response(ApiError("NOT_FOUND", "no such endpoint"))
        return _error_response(ApiError("INVALID_REQUEST", str(exc.detail), status=exc.status_code))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()))
        return _error_response(ApiError("INVALID_REQUEST", f"invalid request at {where}: {first.get('msg', '')}"))


class ErrorMiddleware:
    """Pure ASGI (the request body streams straight to the endpoint): turns every exception that no handler
    took into the contract body, as long as the response has not started."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception as exc:
            if started:
                raise
            mapped = from_exception(exc)
            if mapped is None:
                log.exception("unhandled error: %s %s", scope["method"], scope["path"])
                mapped = ApiError("INTERNAL_ERROR", "unhandled error")
            await _error_response(mapped)(scope, receive, send)


def _add_middleware(app: FastAPI, settings: Settings) -> None:
    """Order matters (each ``add`` wraps the previous ones): errors innermost, then the size limit, then CORS
    outermost so that 413 and 500 responses also carry the CORS headers (the browser shows the error instead
    of a CORS failure)."""

    app.add_middleware(ErrorMiddleware)
    def limit_for(path: str) -> int:
        if path == UPLOAD_PATH:
            return settings.max_upload_bytes + settings.max_json_bytes + MULTIPART_OVERHEAD
        return settings.max_json_bytes

    app.add_middleware(BodyLimitMiddleware, limit_for=limit_for)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["*"],
                       allow_headers=["*"], expose_headers=["X-Cache", "X-Cache-Key"])


def _catalog_routes(app: FastAPI, service: Service) -> None:
    @app.get("/health")
    async def health() -> dict:
        return await run_in_threadpool(service.health)

    @app.get("/questionnaire")
    async def questionnaire() -> dict:
        return service.questionnaire()

    @app.get("/catalog/events")
    async def catalog_events() -> dict:
        return service.event_catalog()

    @app.get("/catalog/options/{kind}")
    async def catalog_options(kind: str, profile_id: str | None = None) -> list:
        return await run_in_threadpool(service.options, kind, profile_id)

    @app.get("/sources/{source_id}")
    async def get_source(source_id: str) -> dict:
        return await run_in_threadpool(service.source, source_id)


def _profile_routes(app: FastAPI, service: Service, settings: Settings) -> None:
    @app.get("/profiles/dataset")
    async def dataset_profiles() -> list:
        return await run_in_threadpool(service.dataset_profiles)

    @app.post("/profiles/dataset/{profile_id}")
    async def build_dataset_profile(profile_id: str, request: Request) -> dict:
        raw = await request.body()
        answers = parse_json_bytes(raw, "the request body") if raw.strip() else None
        return await run_in_threadpool(service.build_dataset, profile_id, answers)

    @app.post(UPLOAD_PATH)
    async def upload_profile(transactions: UploadFile = File(...), answers: UploadFile | str = Form(...),
                             as_of_date: str | None = Form(None)) -> dict:
        ledger = await _read_part(transactions, settings.max_upload_bytes, "transactions")
        parsed = parse_json_bytes(await _read_part(answers, settings.max_json_bytes, "answers"),
                                  "the field 'answers'")
        return await run_in_threadpool(service.build_upload, ledger, transactions.filename, parsed,
                                       (as_of_date or "").strip() or None)

    @app.get("/profiles/{profile_id}")
    async def get_profile(profile_id: str) -> dict:
        return await run_in_threadpool(service.profile, profile_id)


def _scenario_routes(app: FastAPI, service: Service) -> None:
    @app.post("/scenarios/run")
    async def run_scenario(request: Request, runner: ScenarioRunner = Depends(get_scenario_runner)) -> Response:
        doc = parse_json_bytes(await request.body(), "the request body")
        data, key, hit = await run_in_threadpool(service.run_scenario, doc, runner)
        return Response(data, media_type="application/json",
                       headers={"X-Cache": "hit" if hit else "miss", "X-Cache-Key": key})


def create_app(cache_dir: str | Path | None = None) -> FastAPI:
    """Build the application. ``cache_dir`` overrides ``$FINTWIN_CACHE_DIR`` and ``api.json`` (tests)."""
    settings = load_settings(cache_dir)
    service = Service(settings)
    app = FastAPI(title="AI Financial Twin API", version="1.0.0",
                  description="Plan 05. Errors: contracts/error.schema.json.")
    app.state.service = service
    _register_error_handlers(app)
    _add_middleware(app, settings)
    _catalog_routes(app, service)
    _profile_routes(app, service, settings)
    _scenario_routes(app, service)
    return app


app = create_app()
