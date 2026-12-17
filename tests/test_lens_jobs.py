"""Breaks caught: decoding bypass, duplicate jobs, stale completion and expiry extension."""

from io import BytesIO

import pytest
from PIL import Image
from test_lens import fixture


def photo():
    out = BytesIO()
    Image.new("RGB", (2, 2), "white").save(out, format="PNG")
    return out.getvalue()


def submit(app, session, key="x", methods=None, group=None):
    c = app.start(session, key, methods or ["smart"], group=group)
    if c["state"] == "UPLOADING":
        app.confirm(session, c["id"], key, photo())
    return c["id"]


def test_lens_upload_decodes_and_repeat_checks_bytes():
    app, a, _, _ = fixture()
    c = app.start(a, "x", ["smart"])
    assert hasattr(app, "confirm"), "upload confirmation missing"
    with pytest.raises(ValueError, match="INVALID_PHOTO"):
        app.confirm(a, c["id"], "x", b"not-image")
    with pytest.raises(ValueError, match="PHOTO_TOO_LARGE"):
        app.confirm(a, c["id"], "x", b"x" * (20 * 1024 * 1024 + 1))
    app.confirm(a, c["id"], "x", photo())
    app.confirm(a, c["id"], "x", photo())
    assert app.read(a, c["id"])["state"] == "QUEUED"
    with pytest.raises(ValueError, match="CONFLICT"):
        app.confirm(a, c["id"], "x", photo() + b"changed")


def test_lens_jobs_lease_recovery_and_stale_result():
    app, a, _, clock = fixture()
    assert hasattr(app, "claim"), "claim behavior missing"
    ident = submit(app, a)
    second = submit(app, a, "y")
    work = app.claim(ident, "agent", "v1")
    assert work["id"] == ident
    assert "target" not in work
    with pytest.raises(ValueError, match="BUSY"):
        app.claim(second, "agent", "v1")
    clock[0] += 61
    newer = app.claim(ident, "agent", "v1")
    with pytest.raises(ValueError, match="STALE"):
        app.complete(ident, work["attempt"], "v1", {"smart": {"order": list(range(1, 13))}})
    app.complete(ident, newer["attempt"], "v1", {"smart": {"order": list(range(1, 13))}})
    app.complete(ident, newer["attempt"], "v1", {"smart": {"order": list(range(1, 13))}})
    assert app.read(a, ident)["state"] == "SUCCEEDED"


def test_lens_comparison_delete_and_shared_thirty_day_boundary():
    app, a, _u, clock = fixture()
    assert hasattr(app, "complete"), "completion behavior missing"
    ident = submit(app, a, methods=["smart", "fragment"])
    w = app.claim(ident, "agent", "v1")
    with pytest.raises(ValueError, match="INVALID_RESULT"):
        app.complete(ident, w["attempt"], "v1", {"smart": {"order": [999]}})
    app.complete(
        ident,
        w["attempt"],
        "v1",
        {"smart": {"order": list(range(1, 13))}, "fragment": {"error": "PHOTO_REFUSED"}},
    )
    assert app.read(a, ident)["state"] == "SUCCEEDED"
    g = app.read(a, ident)["group"]
    clock[0] += 29 * 86400
    a = app.login("admin", "correct horse battery")
    repeat = submit(app, a, "repeat", ["nails"], g)
    app.delete(a, ident)
    with pytest.raises(ValueError, match="NOT_FOUND"):
        app.read(a, repeat)
    with pytest.raises(ValueError, match="NOT_FOUND"):
        app.claim(repeat, "agent", "v1")
    # A separate group tests exact expiry without deletion.
    clock[0] = 1000
    ident = submit(app, a, "new")
    w = app.claim(ident, "agent", "v1")
    app.complete(ident, w["attempt"], "v1", {"smart": {"error": "PHOTO_REFUSED"}})
    clock[0] += 30 * 86400
    a = app.login("admin", "correct horse battery")
    with pytest.raises(ValueError, match="NOT_FOUND"):
        app.read(a, ident)


def test_lens_complete_rejects_partial_order_and_wrong_version():
    app, a, _, _ = fixture()
    ident = submit(app, a)
    w = app.claim(ident, "agent", "v1")
    with pytest.raises(ValueError, match="INVALID_RESULT"):
        app.complete(ident, w["attempt"], "v1", {"smart": {"order": [1]}})
    with pytest.raises(ValueError, match="INVALID_RESULT"):
        app.complete(
            ident, w["attempt"], "v1", {"smart": {"order": list(range(1, 13)), "version": "wrong"}}
        )


def test_lens_label_requires_confirmed_photo():
    app, a, _, _ = fixture()
    c = app.start(a, "draft", ["smart"])
    with pytest.raises(ValueError, match="INVALID_LABEL"):
        app.label(a, c["id"], 1)


def test_lens_repeat_uses_retained_photo_without_reupload():
    app, a, _, _ = fixture()
    ident = submit(app, a)
    w = app.claim(ident, "agent", "v1")
    app.complete(ident, w["attempt"], "v1", {"smart": {"order": list(range(1, 13))}})
    repeat = app.start(a, "replay", ["fragment"], group=app.read(a, ident)["group"])
    assert repeat["state"] == "QUEUED"
    assert app.claim(repeat["id"], "agent", "v1")["photo"] == photo()


def test_lens_delete_erases_private_results_and_label():
    app, a, _, _ = fixture()
    ident = submit(app, a)
    w = app.claim(ident, "agent", "v1")
    app.complete(ident, w["attempt"], "v1", {"smart": {"order": list(range(1, 13))}})
    app.label(a, ident, 1)
    app.delete(a, ident)
    stored = app.store["checks"][ident]
    group = app.store["groups"][stored["group"]]
    assert stored["outcomes"] == {} and "photo" not in stored
    assert "target" not in group and group["sha"] is None


@pytest.mark.parametrize("read_before", [False, True])
def test_lens_deadline_independent_of_observation_and_renew(read_before):
    app, a, _, clock = fixture()
    ident = submit(app, a)
    clock[0] += 3599
    w = app.claim(ident, "agent", "v1")
    clock[0] += 2
    if read_before:
        assert app.read(a, ident)["state"] == "EXPIRED"
    with pytest.raises(ValueError, match="EXPIRED"):
        app.complete(ident, w["attempt"], "v1", {"smart": {"order": list(range(1, 13))}})
    with pytest.raises(ValueError, match="EXPIRED"):
        app.renew(ident, w["attempt"], "agent")
    stored = app.store["checks"][ident]
    assert "photo" not in stored
    assert app.store["groups"][stored["group"]]["expires"] == 1000 + 3600 + 30 * 86400


def test_lens_unobserved_expiry_does_not_restart_retention():
    app, a, _, clock = fixture()
    ident = submit(app, a)
    clock[0] += 32 * 86400
    a = app.login("admin", "correct horse battery")
    with pytest.raises(ValueError, match="NOT_FOUND"):
        app.read(a, ident)
    assert "photo" not in app.store["checks"][ident]
    assert app.store["checks"][ident]["outcomes"] == {}


def test_lens_retained_group_cannot_silently_change_catalog():
    from product_search.infrastructure.lens_images import validate_photo
    from product_search.lens import Lens

    app, a, _, clock = fixture()
    ident = submit(app, a)
    group = app.read(a, ident)["group"]
    changed = Lens(
        catalog={"version": "v2", "products": [1, 2]},
        store=app.store,
        clock=lambda: clock[0],
        photo_validator=validate_photo,
    )
    with pytest.raises(ValueError, match="INCOMPATIBLE_PROFILE"):
        changed.start(a, "changed", ["smart"], group=group)


@pytest.mark.parametrize(
    "outcomes,state",
    [
        (
            {"smart": {"error": "PHOTO_REFUSED"}, "fragment": {"error": "PHOTO_REFUSED"}},
            "NO_RESULT",
        ),
        ({"smart": {"error": "TECHNICAL"}, "fragment": {"error": "PHOTO_REFUSED"}}, "FAILED"),
    ],
)
def test_lens_distinguishes_photo_refusal_and_technical_failure(outcomes, state):
    app, a, _, _ = fixture()
    ident = submit(app, a, methods=["smart", "fragment"])
    work = app.claim(ident, "agent", "v1")
    app.complete(ident, work["attempt"], "v1", outcomes)
    assert app.read(a, ident)["state"] == state


def test_lens_exact_twenty_mebibytes_is_accepted():
    app, a, _, _ = fixture()
    c = app.start(a, "limit", ["smart"])
    raw = photo()
    raw += b"\0" * (20 * 1024 * 1024 - len(raw))
    assert app.confirm(a, c["id"], "limit", raw)["state"] == "QUEUED"


def test_lens_boolean_product_id_does_not_alias_one():
    app, a, _, _ = fixture()
    ident = submit(app, a)
    w = app.claim(ident, "agent", "v1")
    with pytest.raises(ValueError, match="INVALID_RESULT"):
        app.complete(ident, w["attempt"], "v1", {"smart": {"order": [True] + list(range(2, 13))}})
