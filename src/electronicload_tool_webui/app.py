"""Local HTTP adapter; explicit origin, session and strict request admission."""

import asyncio
from contextlib import asynccontextmanager
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, commands
from .jobs import JobManager, RequestError, invalid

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
            if len(body) > 65536:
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

    @asynccontextmanager
    async def lifespan(app):
        yield
        # Direct server shutdown must also drain the executor. Never kill a Core call.
        while not await asyncio.to_thread(jobs.shutdown):
            import logging
            logging.getLogger(__name__).error("Shutdown incomplete; waiting for offline job.")

    app = FastAPI(title="Electronic Load Tool WebUI", docs_url=None, redoc_url=None,
                  openapi_url=None, lifespan=lifespan)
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
                "instance_id": instance_id}

    @app.get("/api/commands")
    def catalog():
        return commands.catalog()

    @app.get("/api/models")
    def models():
        return commands.models()

    @app.get("/api/supported-devices")
    def supported():
        return [{**model, "backend": "system", "webui_live": False,
                 "offline_modes": list(commands.OFFLINE_MODES)} for model in commands.models()]

    @app.get("/api/context")
    def context():
        return jobs.context()

    @app.post("/api/context")
    async def update_context(request: Request):
        return jobs.update_context(await read_object(request))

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
    def get(job_id: str):
        return jobs.get(job_id)

    return app
