"""Breaks caught: missing session/CSRF boundaries, leaking uploads and role escalation."""

import importlib

from fastapi.testclient import TestClient
from test_lens import fixture
from test_lens_jobs import photo


def test_lens_web_login_csrf_owner_and_upload():
    m = importlib.import_module("product_search.web.lens")
    assert hasattr(m, "create_lens_app"), "Lens web entry missing"
    service, _, _, _ = fixture()
    client = TestClient(m.create_lens_app(service), base_url="https://lens.test")
    assert client.get("/api/history").status_code == 401
    assert (
        client.post(
            "/api/login", json={"login": "user", "password": "correct horse battery"}
        ).status_code
        == 403
    )
    headers = {"origin": "https://lens.test"}
    r = client.post(
        "/api/login", json={"login": "user", "password": "correct horse battery"}, headers=headers
    )
    assert r.status_code == 200
    headers["x-csrf-token"] = r.json()["csrf"]
    assert "HttpOnly" in r.headers["set-cookie"] and "Secure" in r.headers["set-cookie"]
    assert client.get("/api/stats").status_code == 403
    r = client.post("/api/checks", json={"key": "x", "methods": ["smart"]}, headers=headers)
    assert r.status_code == 200
    ident = r.json()["id"]
    r = client.put(f"/api/checks/{ident}/photo?key=x", content=photo(), headers=headers)
    assert r.status_code == 200 and r.json()["state"] == "QUEUED"
    assert "photo" not in client.get("/api/history").json()[0]
    assert client.get("/api/history").headers["cache-control"] == "no-store"
    assert client.get("/").status_code == 200
    assert client.post("/api/logout", headers=headers).status_code == 200
    assert client.get("/api/history").status_code == 401


def test_lens_demo_explicit_and_never_used_for_real_app():
    m = importlib.import_module("product_search.infrastructure.lens_demo")
    assert hasattr(m, "create_demo"), "explicit synthetic composition missing"
    service = m.create_demo("operator", "correct horse battery")
    client = TestClient(
        importlib.import_module("product_search.web.lens").create_lens_app(service),
        base_url="https://lens.test",
    )
    h = {"origin": "https://lens.test"}
    response = client.post(
        "/api/login", json={"login": "operator", "password": "correct horse battery"}, headers=h
    )
    h["x-csrf-token"] = response.json()["csrf"]
    assert client.get("/api/me").json()["synthetic"] is True
    c = client.post("/api/checks", json={"key": "demo", "methods": ["smart"]}, headers=h).json()
    r = client.put("/api/checks/" + c["id"] + "/photo?key=demo", content=photo(), headers=h)
    assert r.json()["state"] == "SUCCEEDED"
    assert len(r.json()["outcomes"]["smart"]["order"]) == 12


def test_lens_demo_atlas_and_private_photo_are_guarded():
    m = importlib.import_module("product_search.web.lens")
    service, a, _u, _ = fixture()
    client = TestClient(m.create_lens_app(service), base_url="https://lens.test")
    assert client.get("/api/demo-atlas").status_code == 404
    c = service.start(a, "photo", ["smart"])
    service.confirm(a, c["id"], "photo", photo())
    assert client.get("/api/checks/" + c["id"] + "/photo").status_code == 401
    h = {"origin": "https://lens.test"}
    client.post(
        "/api/login", json={"login": "admin", "password": "correct horse battery"}, headers=h
    )
    assert client.get("/api/checks/" + c["id"] + "/photo").content == photo()
    demo = importlib.import_module("product_search.infrastructure.lens_demo").create_demo(
        "local", "correct horse battery"
    )
    other = TestClient(m.create_lens_app(demo), base_url="https://lens.test")
    other.post(
        "/api/login", json={"login": "local", "password": "correct horse battery"}, headers=h
    )
    assert other.get("/api/demo-atlas").headers["content-type"].startswith("image/")


def test_lens_restart_reissues_csrf_and_never_opens_demo_atlas(tmp_path):
    from product_search.infrastructure.lens_state import LensFileApplication
    from product_search.web.lens import create_lens_app

    path = tmp_path / "state.json"
    catalog = {"version": "v1", "products": [1, 2]}
    service = LensFileApplication(path, catalog=catalog)
    service.add_user(None, "admin", "correct horse battery", admin=True)
    first = TestClient(create_lens_app(service), base_url="https://lens.test")
    first.post(
        "/api/login",
        json={"login": "admin", "password": "correct horse battery"},
        headers={"origin": "https://lens.test"},
    )
    second = TestClient(
        create_lens_app(LensFileApplication(path, catalog=catalog)), base_url="https://lens.test"
    )
    second.cookies.update(first.cookies)
    info = second.get("/api/me")
    assert info.status_code == 200
    assert info.json()["synthetic"] is False
    assert isinstance(info.json()["csrf"], str)
    result = second.post(
        "/api/checks",
        json={"key": "x", "methods": ["smart"]},
        headers={"origin": "https://lens.test", "x-csrf-token": info.json()["csrf"]},
    )
    assert result.status_code == 200
    assert second.get("/api/demo-atlas").status_code == 404


def test_lens_admin_http_eight_of_ten():
    from test_lens_jobs import submit

    from product_search.web.lens import create_lens_app

    service, admin, _, clock = fixture()
    for i in range(10):
        clock[0] += 1
        ident = submit(service, admin, str(i))
        work = service.claim(ident, "agent", "v1")
        service.complete(
            ident,
            work["attempt"],
            "v1",
            {"smart": {"order": list(range(1, 13)) if i < 8 else list(range(2, 13)) + [1]}},
        )
        service.store["groups"][service.read(admin, ident)["group"]]["sha"] = str(i)
        service.label(admin, ident, 1)
    client = TestClient(create_lens_app(service), base_url="https://lens.test")
    client.post(
        "/api/login",
        json={"login": "admin", "password": "correct horse battery"},
        headers={"origin": "https://lens.test"},
    )
    result = client.get("/api/stats").json()
    assert result["methods"]["smart@v1"] == {"n": 10, "hits": 8, "excluded": 0, "accuracy": 0.8}


def test_local_expiry_denies_even_history_without_worker():
    from product_search.web.lens import create_lens_app

    service, *_ = fixture()
    app = create_lens_app(service, local_expiry=service.clock())
    client = TestClient(app, base_url="https://lens.test")
    assert client.get("/api/history").status_code == 403
    assert client.get("/").status_code == 403
