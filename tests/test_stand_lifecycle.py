from threading import Event

import pytest

from product_search.infrastructure.stand_worker import StandWorkerLifecycle
from product_search.search.stand_contracts import StandError
from tests.test_stand_worker import calculation_setup, connected, http_setup, package

__all__ = ["calculation_setup", "http_setup", "package"]


def test_explicit_lifespan_pumps_and_closes_active_job(http_setup, calculation_setup, package):
    from fastapi.testclient import TestClient

    from product_search.infrastructure.stand_worker import WorkerEvent
    from product_search.web.stand_api import create_stand_app

    app, driver, bridge, _ = connected(http_setup, calculation_setup, package)
    ticked = Event()
    original = bridge.tick

    def tick():
        original()
        ticked.set()

    bridge.tick = tick
    driver.events = (WorkerEvent("first", "STAGE", "LOCALIZATION"),)
    lifecycle = StandWorkerLifecycle(bridge, poll_seconds=0.01)
    api = create_stand_app(app, lambda: True, worker_lifecycle=lifecycle)
    assert not ticked.is_set()
    with TestClient(api):
        assert ticked.wait(2)
        assert app.get("first")["stage"] == "LOCALIZATION"
    assert app.get("first")["state"] == "FAILED"
    assert app.jobs.active is None and lifecycle.running is False
    assert app.status()["can_start"] is False


def test_pump_failure_closes_admission(http_setup, calculation_setup, package):
    app, _, bridge, _ = connected(http_setup, calculation_setup, package)

    def broken():
        raise OSError("private callback")

    bridge.tick = broken
    lifecycle = StandWorkerLifecycle(bridge, poll_seconds=0.01)
    lifecycle.start()
    try:
        assert lifecycle.failed.wait(2)
        with pytest.raises(StandError, match="STAND_NOT_READY"):
            app.jobs.check_admission()
        assert app.status()["ready"] is False
    finally:
        lifecycle.close()


def test_event_reader_requires_bound_owner_and_immutable_prefix(tmp_path):
    from types import SimpleNamespace

    from product_search.infrastructure.nail_build_composition import publish_private_json
    from product_search.infrastructure.stand_worker import StandEventReader
    from product_search.search.replenishment_contracts import Ownership

    path = tmp_path / "events.json"
    tmp_path.chmod(0o700)
    owner = Ownership("first", "token", 1)
    child = SimpleNamespace(pid=123)
    reader = StandEventReader(lambda _: path, max_bytes=1024, decode_result=lambda v: v)
    assert reader(owner, child) == ()
    value = {
        "check_id": "first",
        "owner_token": "token",
        "epoch": 1,
        "pid": 123,
        "events": [{"kind": "STAGE", "value": "LOCALIZATION"}],
    }
    publish_private_json(path, value)
    assert len(reader(owner, child)) == 1
    assert reader(owner, child) == ()
    value["events"][0]["value"] = "RANKING"
    publish_private_json(path, value)
    with pytest.raises(StandError, match="INVALID_OUTPUT"):
        reader(owner, child)
    value["owner_token"] = "foreign"
    publish_private_json(path, value)
    with pytest.raises(StandError):
        reader(owner, child)


@pytest.mark.parametrize("bad", ["size", "symlink", "mode", "count", "pid"])
def test_event_reader_rejects_unsafe_or_unbounded_input(tmp_path, bad):
    from types import SimpleNamespace

    from product_search.infrastructure.nail_build_composition import publish_private_json
    from product_search.infrastructure.stand_worker import StandEventReader
    from product_search.search.replenishment_contracts import Ownership

    tmp_path.chmod(0o700)
    path = tmp_path / "events.json"
    owner = Ownership("first", "token", 1)
    value = {
        "check_id": "first",
        "owner_token": "token",
        "epoch": 1,
        "pid": 123,
        "events": [{"kind": "ERROR", "value": "TECHNICAL_ERROR"}],
    }
    if bad == "count":
        value["events"] *= 9
    if bad == "pid":
        value["pid"] = 456
    publish_private_json(path, value)
    if bad == "mode":
        path.chmod(0o644)
    if bad == "symlink":
        target = tmp_path / "other.json"
        path.rename(target)
        path.symlink_to(target)
    reader = StandEventReader(
        lambda _: path, max_bytes=16 if bad == "size" else 1024, decode_result=lambda v: v
    )
    with pytest.raises(StandError):
        reader(owner, SimpleNamespace(pid=123))


def test_thread_start_failure_rolls_back_open_driver(
    http_setup, calculation_setup, package, monkeypatch
):
    from threading import Thread

    app, driver, bridge, _ = connected(http_setup, calculation_setup, package)
    opened = []
    driver.open = lambda: opened.append("open")
    driver.close = lambda: opened.append("close")

    def fail(_):
        raise RuntimeError("cannot start thread")

    monkeypatch.setattr(Thread, "start", fail)
    lifecycle = StandWorkerLifecycle(bridge, poll_seconds=0.01)
    with pytest.raises(RuntimeError):
        lifecycle.start()
    assert opened == ["open", "close"]
    assert app.jobs.available is False and app.jobs.active is None


def test_event_fifo_is_rejected_without_blocking_pump(tmp_path):
    import os
    from threading import Thread
    from types import SimpleNamespace

    from product_search.infrastructure.stand_worker import StandEventReader
    from product_search.search.replenishment_contracts import Ownership

    tmp_path.chmod(0o700)
    path = tmp_path / "events.json"
    os.mkfifo(path, 0o600)
    reader = StandEventReader(lambda _: path, max_bytes=1024, decode_result=lambda v: v)
    errors = []

    def read():
        try:
            reader(Ownership("first", "token", 1), SimpleNamespace(pid=123))
        except StandError as error:
            errors.append(error.code)

    thread = Thread(target=read, daemon=True)
    thread.start()
    try:
        thread.join(timeout=0.25)
        assert not thread.is_alive()
        assert errors == ["INVALID_OUTPUT"]
    finally:
        if thread.is_alive():
            fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
            os.close(fd)
            thread.join(timeout=1)


def test_recovery_runs_after_lease_and_before_admission(http_setup, calculation_setup, package):
    app, driver, bridge, _ = connected(http_setup, calculation_setup, package)
    # A fresh process has no in-memory running job, but history is still QUEUED.
    app.jobs.active = None
    app._current.clear()  # A fresh application has no registry from the previous process.
    driver.recovery_ready = lambda: True
    order = []
    driver.open = lambda: order.append("lease")
    driver.close = lambda: order.append("close")

    def recover(at):
        assert app.jobs.available is False and order == ["lease"]
        order.append("recovery")
        return 1

    app.history.interrupt_unfinished = recover
    lifecycle = StandWorkerLifecycle(
        bridge, poll_seconds=0.01, startup_recovery=app.recover_after_restart
    )
    lifecycle.start()
    try:
        assert order == ["lease", "recovery"]
        assert app.jobs.available is True
    finally:
        lifecycle.close()


def test_recovery_failure_closes_lease_and_never_starts_pump(
    http_setup, calculation_setup, package
):
    app, driver, bridge, _ = connected(http_setup, calculation_setup, package)
    app.jobs.active = None
    order = []
    driver.open = lambda: order.append("lease")
    driver.close = lambda: order.append("close")

    def fail():
        raise OSError("private DSN")

    lifecycle = StandWorkerLifecycle(bridge, poll_seconds=0.01, startup_recovery=fail)
    with pytest.raises(StandError, match="STORAGE_ERROR"):
        lifecycle.start()
    assert order == ["lease", "close"]
    assert lifecycle.thread is None and app.jobs.available is False


def test_live_application_cannot_recover_itself(http_setup, calculation_setup, package):
    app, _, _, _ = connected(http_setup, calculation_setup, package)
    with pytest.raises(StandError):
        app.recover_after_restart()
