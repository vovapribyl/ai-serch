"""Breaks caught: accepting ID-dependent search, shared ownership and invalid repeats."""

import importlib

import pytest


def fixture():
    m = importlib.import_module("product_search.lens")
    assert hasattr(m, "Lens"), "application behavior missing"
    clock = [1000.0]
    from product_search.infrastructure.lens_images import validate_photo

    app = m.Lens(
        photo_validator=validate_photo,
        clock=lambda: clock[0],
        catalog={"version": "v1", "products": list(range(1, 13))},
    )
    app.add_user(None, "admin", "correct horse battery", admin=True)
    admin = app.login("admin", "correct horse battery")
    app.add_user(admin, "user", "correct horse battery")
    user = app.login("user", "correct horse battery")
    return app, admin, user, clock


def test_lens_accept_without_target_and_owner_scoped_repeats():
    app, a, u, _clock = fixture()
    x = app.start(a, "same", ["smart"])
    y = app.start(u, "same", ["smart"])
    assert x["id"] != y["id"]
    assert app.start(a, "same", ["smart"])["id"] == x["id"]
    with pytest.raises(ValueError, match="CONFLICT"):
        app.start(a, "same", ["nails"])
    with pytest.raises(ValueError, match="NOT_FOUND"):
        app.read(u, x["id"])
    assert app.stats(a)["n"] == 0


def test_lens_access_block_logout_and_admin_only():
    app, a, u, _ = fixture()
    x = app.start(u, "x", ["smart"])
    with pytest.raises(ValueError, match="FORBIDDEN"):
        app.label(u, x["id"], 1)
    with pytest.raises(ValueError, match="FORBIDDEN"):
        app.stats(u)
    app.block(a, "user")
    with pytest.raises(ValueError, match="UNAUTHORIZED"):
        app.read(u, x["id"])
    app.logout(a)
    with pytest.raises(ValueError, match="UNAUTHORIZED"):
        app.history(a)
