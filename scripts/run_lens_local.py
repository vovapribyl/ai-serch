"""Private loopback Lens with a pinned single-photo or interactive Mac grant."""

import argparse
import getpass
import json
import sys
import threading
import time
from pathlib import Path

import uvicorn

from product_search.infrastructure.lens_local import (
    CatalogImages,
    IsolatedMacCalculator,
    digest,
    load_profile,
    state_path,
)
from product_search.infrastructure.lens_state import LensFileApplication
from product_search.infrastructure.lens_worker import LensMacWorker
from product_search.web.lens import create_lens_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--profile-sha", required=True)
    parser.add_argument("--grant", required=True, type=Path)
    parser.add_argument("--grant-sha", required=True)
    parser.add_argument("--port", type=int, default=8094)
    parser.add_argument("--credentials-stdin", action="store_true")
    args = parser.parse_args()
    profile = load_profile(args.profile, args.profile_sha)
    calc = IsolatedMacCalculator(
        args.profile, args.profile_sha, args.grant, grant_sha=args.grant_sha
    )
    interactive = profile.get("interactive") is True
    grant = calc._authorize(profile, None if interactive else profile["allowed_inputs"][0])
    catalog = json.loads(Path(profile["catalog"]).read_text())
    catalog["cards"] = {int(k): v for k, v in catalog["cards"].items()}
    state = state_path(profile)
    if interactive and state.exists() and grant.get("resume_state_sha256") != digest(state):
        raise ValueError("SESSION_ALREADY_STARTED")
    service = LensFileApplication(state, catalog=catalog)
    if args.credentials_stdin:
        credentials = json.loads(sys.stdin.readline())
        login, password = credentials["login"], credentials["password"]
    else:
        login = input("Логин локального администратора: ").strip()
        password = getpass.getpass("Пароль: ")
    if not state.exists():
        service.add_user(None, login, password, admin=True)
    else:
        service.logout(service.login(login, password))
        if interactive and (service.pending() or any(
            c["state"] == "PROCESSING" for c in service.store["checks"].values()
        )):
            raise ValueError("SESSION_BUSY")
    thumbnails = {int(k): v for k, v in json.loads(Path(profile["thumbnails"]).read_text()).items()}
    images = CatalogImages(profile["catalog_version"], thumbnails)

    worker_wake = threading.Event()
    if not interactive:
        worker_wake.set()

    def admit_upload(raw):
        calc._authorize(profile, __import__("hashlib").sha256(raw).hexdigest())
        if (
            not interactive
            and (Path(profile["runtime_root"]) / (profile["grant_id"] + ".claim")).exists()
        ):
            raise ValueError("EXECUTION_WINDOW_CONSUMED")

    app = create_lens_app(
        service,
        secure=False,
        catalog_images=images,
        upload_admission=admit_upload,
        origin=f"http://127.0.0.1:{args.port}",
        local_expiry=grant["expires_at"] if interactive else None,
    )

    @app.middleware("http")
    async def notify_worker(request, call_next):
        response = await call_next(request)
        if (
            request.method in ("PUT", "POST")
            and request.url.path.startswith("/api/checks")
            and response.status_code == 200
        ):
            worker_wake.set()
        return response

    from starlette.middleware.trustedhost import TrustedHostMiddleware

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
    stop = threading.Event()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, access_log=False))
    worker = LensMacWorker(
        service, calc, admit=lambda work: True, catalog=profile["catalog_version"]
    )

    def jobs():
        while not stop.wait(0.5):
            if time.time() >= grant["expires_at"]:
                calc.cancel()
                if server is not None:
                    server.should_exit = True
                return
            if not worker_wake.wait(0.5):
                continue
            worker_wake.clear()
            for ident in service.pending():
                try:
                    worker.run(ident)
                except ValueError:
                    pass
                if stop.is_set():
                    return

    thread = threading.Thread(target=jobs, daemon=True)

    def supervise():
        while not stop.wait(0.5):
            if time.time() >= grant["expires_at"] or not thread.is_alive():
                stop.set()
                calc.cancel()
                server.should_exit = True
                return

    supervisor = threading.Thread(target=supervise, daemon=True)
    thread.start()
    supervisor.start()
    print(
        json.dumps(
            {
                "status": "LOCAL_REAL_SEARCH",
                "profile_sha256": args.profile_sha,
                "control_input": profile["control_input"],
                "window_expires": grant["expires_at"],
                "catalog_count": len(catalog["products"]),
            }
        ),
        flush=True,
    )
    try:
        server.run()
    finally:
        stop.set()
        calc.cancel()
        supervisor.join(timeout=2)
        thread.join(timeout=25)
        if thread.is_alive():
            raise RuntimeError("LOCAL_CLEANUP_UNCONFIRMED")


if __name__ == "__main__":
    main()
