import asyncio
import base64
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from . import storage, worker
from .config import settings
from .release import router as release
from .routes import api

log = logging.getLogger("studio.api")


async def dispatcher() -> None:
    while True:
        try:
            await asyncio.to_thread(worker.dispatch)
        except Exception as exc:
            log.warning('{"event":"dispatch_unavailable","error_type":"%s"}', type(exc).__name__)
            await asyncio.sleep(4)
        await asyncio.sleep(1)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    await asyncio.to_thread(storage.clean_staging)
    task = asyncio.create_task(dispatcher())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


class Access:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)

        def deny(code: int, detail: str) -> JSONResponse:
            headers = (
                {"WWW-Authenticate": 'Basic realm="ClipMkr", charset="UTF-8"'}
                if code == 401
                else {}
            )
            return JSONResponse({"detail": detail}, status_code=code, headers=headers)

        password = settings.studio_password.get_secret_value() if settings.studio_password else ""
        if password:
            expected = b"Basic " + base64.b64encode(f"studio:{password}".encode())
            if not secrets.compare_digest(
                request.headers.get("authorization", "").encode(), expected
            ):
                await deny(401, "Sign in to ClipMkr.")(scope, receive, send)
                return
        elif not request.client or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
            await deny(403, "Set STUDIO_PASSWORD before enabling network access.")(
                scope, receive, send
            )
            return
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            host = request.headers.get("host", "")
            if (
                origin and origin not in {f"http://{host}", f"https://{host}"}
            ) or request.headers.get("sec-fetch-site") == "cross-site":
                await deny(403, "Cross-origin request blocked.")(scope, receive, send)
                return
            if request.url.path.rstrip("/") == "/api/assets":
                length = request.headers.get("content-length", "")
                if (
                    not length.isdecimal()
                    or len(length) > 16
                    or int(length) > settings.max_upload + 65536
                ):
                    await deny(413, "Provide a bounded upload within the configured size limit.")(
                        scope, receive, send
                    )
                    return
        await self.app(scope, receive, send)


app = FastAPI(
    title="ClipMkr",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)
app.add_middleware(Access)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=[host.strip() for host in settings.studio_hosts.split(",")]
)
app.include_router(api)
app.include_router(release)

if settings.static_root:
    static = Path(settings.static_root).resolve()
    app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        from fastapi import HTTPException

        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Unknown API endpoint.")
        public = static / path
        if public.parent == static and public.is_file() and not public.is_symlink():
            return FileResponse(public)
        return FileResponse(static / "index.html")
