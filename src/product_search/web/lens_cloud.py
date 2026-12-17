"""Independent agent authority and browser upload composition; no configured secrets."""

from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .lens import create_lens_app


def create_agent_app(service, uploads, *, authenticate):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def agent(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer "):
            raise ValueError("UNAUTHORIZED")
        principal = authenticate(header[7:])
        if not principal:
            raise ValueError("UNAUTHORIZED")
        return principal

    @app.middleware("http")
    async def private(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(KeyError)
    @app.exception_handler(TypeError)
    async def malformed(request, exc):
        return JSONResponse({"error": "INVALID_REQUEST"}, 400)

    @app.exception_handler(ValueError)
    async def error(request, exc):
        return JSONResponse(
            {"error": str(exc)},
            status_code={
                "UNAUTHORIZED": 401,
                "FORBIDDEN": 403,
                "NOT_FOUND": 404,
                "BUSY": 409,
                "STALE": 409,
            }.get(str(exc), 400),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/claim")
    async def claim(request: Request):
        principal = agent(request)
        body = await request.json()
        try:
            work = service.claim(body["id"], principal, body["catalog"], versions=body["versions"])
        except ValueError as exc:
            if str(exc) in ("TERMINAL", "EXPIRED", "NOT_FOUND"):
                return {"terminal": True}
            raise
        file = uploads.agent_file(work)
        return {k: v for k, v in work.items() if k not in ("photo", "object")} | {"file": file}

    @app.post("/renew")
    async def renew(request: Request):
        principal = agent(request)
        body = await request.json()
        return {"lease": service.renew(body["id"], body["attempt"], principal)}

    @app.post("/complete")
    async def complete(request: Request):
        principal = agent(request)
        body = await request.json()
        service.complete(
            body["id"], body["attempt"], body["catalog"], body["outcomes"], agent=principal
        )
        return {"accepted": True}

    return app


def create_cloud_upload_app(service, uploads, *, storage_origin, origin=None, secure=True):
    parsed = urlsplit(storage_origin)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or (parsed.scheme != "https" and parsed.hostname not in ("127.0.0.1", "localhost"))
    ):
        raise ValueError("INVALID_STORAGE_ORIGIN")
    storage_origin = storage_origin.rstrip("/")

    def trusted(url):
        target = urlsplit(url)
        if target.scheme + "://" + target.netloc != storage_origin:
            raise ValueError("UNTRUSTED_STORAGE")
        return url

    app = create_lens_app(
        service,
        origin=origin,
        secure=secure,
        allow_direct_upload=False,
        storage_origin=storage_origin,
    )

    @app.post("/api/checks/{ident}/upload")
    async def begin(ident: str, request: Request):
        body = await request.json()
        ticket = uploads.begin(
            request.cookies.get("lens"),
            ident,
            body["key"],
            size=body["size"],
            mime=body["mime"],
            sha=body["sha"],
        )
        trusted(ticket["post"]["url"])
        return ticket

    @app.post("/api/checks/{ident}/confirm-upload")
    async def confirm(ident: str, request: Request):
        body = await request.json()
        record = uploads.confirm(
            request.cookies.get("lens"), ident, body["key"], body.get("version")
        )
        return {"id": record["id"], "state": record["state"]}

    @app.get("/api/checks/{ident}/file")
    def read(ident: str, request: Request):
        return {"url": trusted(uploads.read_url(request.cookies.get("lens"), ident))}

    return app
