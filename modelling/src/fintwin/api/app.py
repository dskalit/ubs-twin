"""FastAPI app ``fintwin.api.app:app`` (plan 05 §2).

Run locally: ``uvicorn fintwin.api.app:app --reload --port 8000`` (from ``modelling/``; the package must be
installed with ``pip install -e modelling``). Every non-2xx body validates against ``contracts/error.schema.json``.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from fintwin.api.errors import ApiError, from_exception
from fintwin.api.service import ScenarioRunner, Service, get_scenario_runner, parse_json_bytes
from fintwin.api.settings import load_settings

log = logging.getLogger("fintwin.api")


def _error_response(error: ApiError) -> JSONResponse:
    return JSONResponse(error.body(), status_code=error.status)


async def _body(request: Request, limit: int) -> bytes:
    data = await request.body()
    if len(data) > limit:
        raise ApiError("INVALID_REQUEST", f"the request body is larger than {limit} bytes", status=413)
    return data


async def _read_upload(upload: UploadFile, limit: int, field: str) -> bytes:
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise ApiError("INVALID_REQUEST", f"the field '{field}' is larger than {limit} bytes",
                       {"field": field}, status=413)
    return data


def create_app(cache_dir: str | Path | None = None) -> FastAPI:
    """Build the application. ``cache_dir`` overrides ``$FINTWIN_CACHE_DIR`` and ``api.json`` (tests)."""
    settings = load_settings(cache_dir)
    service = Service(settings)
    app = FastAPI(title="AI Financial Twin API", version="1.0.0",
                  description="Plan 05. Errors: contracts/error.schema.json.")
    app.state.service = service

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

    # Inner middleware (added before CORS) turns every unexpected exception into the contract body, so that
    # the CORS headers are also set on a 500 and the browser shows the error instead of a CORS failure.
    @app.middleware("http")
    async def _errors(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        try:
            return await call_next(request)
        except Exception as exc:
            mapped = from_exception(exc)
            if mapped is not None:
                return _error_response(mapped)
            request_id = uuid.uuid4().hex[:12]
            log.exception("unhandled error, request %s: %s %s", request_id, request.method, request.url.path)
            return _error_response(ApiError("INTERNAL_ERROR", "an internal error occurred; quote the request id "
                                            "when reporting it", {"request_id": request_id}))

    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["*"],
                       allow_headers=["*"], expose_headers=["X-Cache", "X-Cache-Key"])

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

    @app.get("/profiles/dataset")
    async def dataset_profiles() -> list:
        return await run_in_threadpool(service.dataset_profiles)

    @app.post("/profiles/dataset/{profile_id}")
    async def build_dataset_profile(profile_id: str, request: Request) -> dict:
        raw = await _body(request, settings.max_upload_bytes)
        answers = parse_json_bytes(raw, "the request body") if raw.strip() else None
        return await run_in_threadpool(service.build_dataset, profile_id, answers)

    @app.post("/profiles/upload")
    async def upload_profile(transactions: UploadFile = File(...), answers: UploadFile | str = Form(...),
                             as_of_date: str | None = Form(None)) -> dict:
        ledger = await _read_upload(transactions, settings.max_upload_bytes, "transactions")
        answers_raw = (await _read_upload(answers, settings.max_upload_bytes, "answers")
                       if not isinstance(answers, str) else answers.encode("utf-8"))
        parsed = parse_json_bytes(answers_raw, "the field 'answers'")
        return await run_in_threadpool(service.build_upload, ledger, transactions.filename, parsed,
                                       (as_of_date or "").strip() or None)

    @app.get("/profiles/{profile_id}")
    async def get_profile(profile_id: str) -> dict:
        return await run_in_threadpool(service.profile, profile_id)

    @app.post("/scenarios/run")
    async def run_scenario(request: Request, runner: ScenarioRunner = Depends(get_scenario_runner)) -> Response:
        doc = parse_json_bytes(await _body(request, settings.max_upload_bytes), "the request body")
        data, key, hit = await run_in_threadpool(service.run_scenario, doc, runner)
        return Response(data, media_type="application/json",
                        headers={"X-Cache": "hit" if hit else "miss", "X-Cache-Key": key})

    @app.get("/sources/{source_id}")
    async def get_source(source_id: str) -> dict:
        return await run_in_threadpool(service.source, source_id)

    return app


app = create_app()
