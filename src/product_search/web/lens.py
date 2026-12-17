"""Private Lens HTTP adapter. No database/model/network work at import time."""

from pathlib import Path
from secrets import compare_digest, token_urlsafe
from threading import RLock

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles


def create_lens_app(
    service,
    *,
    origin=None,
    secure=True,
    allow_direct_upload=True,
    storage_origin=None,
    catalog_images=None,
    upload_admission=None,
    local_expiry=None,
):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    lock = RLock()
    csrf = {}
    failures = {}
    static = Path(__file__).parent / "static" / "lens"

    def public(c):
        if isinstance(c, list):
            return [public(x) for x in c]
        if isinstance(c, dict):
            return {
                k: public(v)
                for k, v in c.items()
                if k
                not in (
                    "photo",
                    "object",
                    "upload",
                    "attempt",
                    "agent",
                    "lease",
                    "owner",
                    "queued",
                    "send_pending",
                )
            }
        return c

    @app.middleware("http")
    async def protections(request, call_next):
        if local_expiry is not None and service.clock() >= local_expiry:
            return JSONResponse({"error": "SESSION_EXPIRED"}, 403)
        if request.method not in ("GET", "HEAD"):
            allowed = origin or str(request.base_url).rstrip("/")
            if request.headers.get("origin") != allowed:
                return JSONResponse({"error": "FORBIDDEN"}, 403)
            if request.url.path != "/api/login":
                session = request.cookies.get("lens", "")
                expected = csrf.get(session)
                if not expected or not compare_digest(
                    request.headers.get("x-csrf-token", ""), expected
                ):
                    return JSONResponse({"error": "FORBIDDEN"}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob:"
            + (" " + storage_origin if storage_origin else "")
            + "; connect-src 'self'"
            + (" " + storage_origin if storage_origin else "")
            + "; style-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    @app.exception_handler(ValueError)
    async def error(request, exc):
        code = str(exc)
        status = {
            "UNAUTHORIZED": 401,
            "FORBIDDEN": 403,
            "NOT_FOUND": 404,
            "CONFLICT": 409,
            "BUSY": 409,
            "METHOD_UNAVAILABLE": 503,
        }.get(code, 400)
        return JSONResponse({"error": code}, status)

    def invoke(request, method, *args, **kwargs):
        with lock:
            return public(getattr(service, method)(request.cookies.get("lens"), *args, **kwargs))

    @app.get("/")
    def index():
        return FileResponse(static / "index.html")

    @app.post("/api/login")
    async def login(request: Request):
        body = await request.json()
        ip = request.client.host
        with lock:
            count, until = failures.get(ip, (0, 0))
            if until > service.clock() and count >= 5:
                return JSONResponse({"error": "TRY_LATER"}, 429)
            try:
                token = service.login(body.get("login", ""), body.get("password", ""))
            except ValueError:
                failures[ip] = (count + 1, service.clock() + 60)
                raise
            failures.pop(ip, None)
            csrf[token] = token_urlsafe(24)
            user = service.store["users"][body["login"]]
            response = JSONResponse({"csrf": csrf[token], "admin": user["admin"]})
            response.set_cookie(
                "lens", token, httponly=True, secure=secure, samesite="strict", max_age=28800
            )
            return response

    @app.post("/api/logout")
    def logout(request: Request):
        invoke(request, "logout")
        csrf.pop(request.cookies.get("lens"), None)
        response = JSONResponse({"ok": True})
        response.delete_cookie("lens")
        return response

    @app.get("/api/me")
    def me(request: Request):
        with lock:
            login = service._user(request.cookies.get("lens"))
            token = request.cookies.get("lens")
            csrf.setdefault(token, token_urlsafe(24))
            return {
                "login": login,
                "local_expiry": local_expiry,
                "admin": service.store["users"][login]["admin"],
                "csrf": csrf.get(request.cookies.get("lens")),
                "methods": sorted(service.available),
                "upload_mode": "direct" if allow_direct_upload else "signed",
                "storage_origin": storage_origin,
                "synthetic": getattr(service, "synthetic", False),
                "cards": service.catalog.get("cards", {}),
            }

    @app.post("/api/users")
    async def users(request: Request):
        body = await request.json()
        service._user(request.cookies.get("lens"), True)
        return {
            "login": invoke(
                request, "add_user", body["login"], body["password"], admin=body.get("admin", False)
            )
        }

    @app.post("/api/users/{login}/block")
    def block(login: str, request: Request):
        invoke(request, "block", login)
        return {"ok": True}

    @app.post("/api/checks")
    async def start(request: Request):
        b = await request.json()
        return invoke(request, "start", b.get("key"), b.get("methods", []), group=b.get("group"))

    @app.put("/api/checks/{ident}/photo")
    async def upload(ident: str, request: Request, key: str):
        if not allow_direct_upload:
            raise ValueError("DIRECT_UPLOAD_UNAVAILABLE")
        service.read(request.cookies.get("lens"), ident)
        raw = bytearray()
        async for part in request.stream():
            raw.extend(part)
            if len(raw) > 20 * 1024 * 1024:
                raise ValueError("PHOTO_TOO_LARGE")
        if (
            upload_admission is not None
            and service.read(request.cookies.get("lens"), ident)["state"] == "UPLOADING"
        ):
            upload_admission(bytes(raw))
        return invoke(request, "confirm", ident, key, bytes(raw))

    @app.get("/api/checks/{ident}/photo")
    def photo(ident: str, request: Request):
        with lock:
            record = service.read(request.cookies.get("lens"), ident)
            if not record.get("photo"):
                raise ValueError("NOT_FOUND")
            raw = record["photo"]
            return Response(
                raw, media_type="image/png" if raw.startswith(b"\x89PNG") else "image/jpeg"
            )

    @app.get("/api/demo-atlas")
    def atlas(request: Request):
        if not getattr(service, "synthetic", False):
            raise ValueError("NOT_FOUND")
        service._user(request.cookies.get("lens"))
        return FileResponse(next((static.parent.parent / "lens_demo_assets").glob("demo-atlas.*")))

    @app.get("/api/catalog/{version}/{product}/image")
    def catalog_image(version: str, product: int, request: Request):
        service._user(request.cookies.get("lens"))
        if catalog_images is None:
            raise ValueError("NOT_FOUND")
        raw, mime = catalog_images.read(version, product)
        return Response(raw, media_type=mime)

    @app.get("/api/history")
    def history(request: Request):
        return invoke(request, "history")

    @app.get("/api/checks/{ident}")
    def read(ident: str, request: Request):
        return invoke(request, "read", ident)

    @app.delete("/api/checks/{ident}")
    def delete(ident: str, request: Request):
        invoke(request, "delete", ident)
        return {"ok": True}

    @app.get("/api/checks/{ident}/label")
    def annotation(ident: str, request: Request):
        return invoke(request, "annotation", ident)

    @app.post("/api/checks/{ident}/label")
    async def label(ident: str, request: Request):
        b = await request.json()
        if "article" in b:
            invoke(request, "label_article", ident, b["article"])
        elif "target" in b:
            invoke(request, "label", ident, b["target"])
        else:
            raise ValueError("INVALID_LABEL")
        return {"ok": True}

    @app.get("/api/stats")
    def stats(request: Request):
        return invoke(request, "stats")

    app.mount("/static", StaticFiles(directory=static), name="lens-static")
    return app
