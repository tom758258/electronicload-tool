"""Local HTTP adapter; explicit origin, session and strict request admission."""

import asyncio
from contextlib import asynccontextmanager
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, commands, desktop
from .jobs import HISTORY_LIMIT, JobManager, RequestError, exact_fields, invalid
from .monitor import SAMPLE_LIMIT

REQUEST_LIMIT = 65536

STATIC = Path(__file__).with_name("static")
SERVICE = "electronicload-tool-webui"


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field.")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("Nonfinite JSON number.")


async def read_object(request):
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/json":
        raise invalid("Content-Type must be application/json.")
    try:
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > REQUEST_LIMIT:
                raise ValueError("Request is too large.")
        result = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields,
                            parse_float=Decimal, parse_constant=reject_constant)
    except (ValueError, UnicodeDecodeError, InvalidOperation, RecursionError) as exc:
        raise invalid("Invalid JSON request.") from exc
    if not isinstance(result, dict):
        raise invalid("Request must be a JSON object.")
    return result


def error_response(status, code, message):
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def create_app(port: int, *, instance_id: str | None = None, manager: JobManager | None = None):
    jobs = manager or JobManager()
    token = secrets.token_urlsafe(32)
    instance_id = instance_id or secrets.token_hex(16)
    host = f"127.0.0.1:{port}"
    origin = f"http://{host}"
    stream_count = 0

    class LocalStream(StreamingResponse):
        async def __call__(self, scope, receive, send):
            nonlocal stream_count
            try:
                await super().__call__(scope, receive, send)
            finally:
                stream_count -= 1

    def stream_response(events):
        nonlocal stream_count
        if stream_count >= 4:
            raise RequestError(503, "stream_limit", "Too many concurrent WebUI event streams.")
        response = LocalStream(events, media_type="text/event-stream",
                               headers={"X-Accel-Buffering": "no"})
        stream_count += 1
        return response

    @asynccontextmanager
    async def lifespan(app):
        yield
        # An externally initiated exit still drains work, but a terminal cleanup
        # fault is reported rather than retried forever.
        await asyncio.to_thread(jobs.shutdown_for_exit)

    # This local application does not need FastAPI's optional OpenTelemetry
    # error logging. Keep normal ASGI diagnostics and avoid depending on its
    # logger API compatibility for every HTTP request.
    app = FastAPI(title="Electronic Load Tool WebUI", docs_url=None, redoc_url=None,
                  openapi_url=None, lifespan=lifespan, telemetry={"logs": False})
    app.state.jobs = jobs

    @app.middleware("http")
    async def local_security(request: Request, call_next):
        headers = request.headers
        if (headers.getlist("host") != [host]
                or headers.get("sec-fetch-site") == "cross-site"
                or any(value != origin for value in headers.getlist("origin"))
                or len(headers.getlist("origin")) > 1):
            response = error_response(403, "forbidden_origin", "Only local same-origin access is allowed.")
        elif request.url.path.startswith("/api/") and request.url.path != "/api/health" and (
            len(headers.getlist("x-webui-session")) != 1
            or not secrets.compare_digest(headers.get("x-webui-session", "").encode(), token.encode())
            or (request.method not in {"GET", "HEAD"} and headers.get("origin") != origin)
        ):
            response = error_response(403, "invalid_session", "WebUI session is invalid; reload the page.")
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
        return response

    @app.exception_handler(RequestError)
    async def request_error(request, exc):
        return error_response(exc.status, exc.code, str(exc))

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        digest = hashlib.sha256()
        for path in sorted(STATIC.glob("*")):
            if path.is_file():
                digest.update(path.read_bytes())
        return HTMLResponse(html.replace("__SESSION__", token)
                            .replace("__ASSET_VERSION__", digest.hexdigest()[:16]))

    @app.get("/api/health")
    def health():
        return {"status": "ok", "package": SERVICE, "version": __version__,
                "instance_id": instance_id, "limits": {"request_bytes": REQUEST_LIMIT,
                        "history": HISTORY_LIMIT, "monitor_samples": SAMPLE_LIMIT}}

    @app.get("/api/commands")
    def catalog():
        return commands.catalog()

    @app.get("/api/models")
    def models():
        return commands.models()

    @app.get("/api/supported-devices")
    def supported():
        return commands.supported_devices()

    @app.get("/api/context")
    def context():
        return jobs.context()

    @app.post("/api/context")
    async def update_context(request: Request):
        return jobs.update_context(await read_object(request))

    @app.post("/api/validate-settings")
    async def validate_settings(request: Request):
        return jobs.validate_settings(await read_object(request))

    @app.post("/api/jobs", status_code=202)
    async def submit(request: Request):
        return jobs.submit(await read_object(request))

    @app.get("/api/jobs")
    def history():
        return jobs.history()

    @app.delete("/api/jobs/completed")
    def clear():
        jobs.clear()
        return {"ok": True}

    @app.get("/api/jobs/{job_id}")
    def get(job_id: str, include_samples: bool = True):
        return jobs.get(job_id, include_samples=include_samples)

    @app.post("/api/jobs/{job_id}/cancel", status_code=202)
    async def cancel_job(job_id: str, request: Request):
        return jobs.cancel(job_id, await read_object(request))

    @app.get("/api/jobs/{job_id}/events")
    async def job_events(job_id: str, request: Request):
        job = jobs.subscribe_job(job_id)

        async def events():
            previous = None
            heartbeat = 0
            while not await request.is_disconnected():
                previous, snapshot = jobs.stream_snapshot(job, previous)
                if snapshot is not None:
                    yield "data: " + json.dumps(snapshot, allow_nan=False) + "\n\n"
                    heartbeat = 0
                    if snapshot["status"] in {"completed", "failed", "cancelled"}:
                        break
                await asyncio.sleep(0.1)
                heartbeat += 1
                if heartbeat >= 100:
                    yield ": keepalive\n\n"
                    heartbeat = 0

        return stream_response(events())

    @app.get("/api/monitor")
    def monitor():
        return jobs.monitor_snapshot()

    @app.post("/api/monitor/start")
    async def start_monitor(request: Request):
        payload = await read_object(request)
        # Capture admission before executor scheduling, not after a queued
        # duplicate Start can outlive the current Monitor's Stop.
        revision = jobs.prepare_monitor_start(payload)
        # Filesystem resolution must not stall foreground admission or Stop.
        return await asyncio.to_thread(jobs.start_monitor, payload, revision=revision)

    @app.post("/api/monitor/stop")
    async def stop_monitor(request: Request):
        return jobs.stop_monitor(await read_object(request))

    @app.get("/api/monitor/{monitor_id}/events")
    async def monitor_events(monitor_id: str, request: Request):
        snapshot = jobs.monitor_snapshot()
        if snapshot["monitor_id"] != monitor_id:
            raise RequestError(404, "monitor_not_found", "Monitor is not available.")

        async def events():
            after = 0
            revision = None
            heartbeat = 0
            while not await request.is_disconnected():
                current = jobs.monitor_snapshot(after)
                if current["monitor_id"] != monitor_id:
                    break
                if current["revision"] != revision:
                    revision = current["revision"]
                    if current["samples"]:
                        after = current["samples"][-1]["sequence"]
                    yield "data: " + json.dumps(current, allow_nan=False) + "\n\n"
                    heartbeat = 0
                if not current["active"]:
                    break
                await asyncio.sleep(0.1)
                heartbeat += 1
                if heartbeat >= 100:
                    yield ": keepalive\n\n"
                    heartbeat = 0

        return stream_response(events())

    @app.post("/api/pc-output/select-folder")
    async def select_folder(request: Request):
        payload = await read_object(request)
        exact_fields(payload, (), ("locale",))
        locale = payload.get("locale", "en")
        if locale not in ("en", "zh-TW"):
            raise invalid("Folder picker locale must be en or zh-TW.")
        try:
            selected = await asyncio.to_thread(desktop.select_directory_with_dialog, locale)
        except desktop.FolderSelectionUnavailable as exc:
            raise RequestError(503, "folder_unavailable", str(exc)) from exc
        return {"selected": selected is not None, "folder_path": str(selected) if selected else None}

    @app.post("/api/pc-output/open-folder")
    async def open_folder(request: Request):
        payload = await read_object(request)
        exact_fields(payload, (), ("pc_output_dir",))
        try:
            folder = desktop.output_directory(payload.get("pc_output_dir", "data"))
            await asyncio.to_thread(desktop.open_directory_in_shell, folder)
        except ValueError as exc:
            raise invalid(str(exc)) from exc
        except desktop.FolderOpenUnavailable as exc:
            raise RequestError(503, "folder_unavailable", str(exc)) from exc
        return {"ok": True}

    return app
