"""Model-free execution protocol; no process or corpus is started."""

from dataclasses import replace

import pytest

from product_search.infrastructure.stand_jobs import StandJobs
from product_search.infrastructure.stand_worker import StandWorkerBridge, WorkerEvent, run_initial
from product_search.search.stand_contracts import StandError
from tests.test_stand_jobs import Driver, package, verified
from tests.test_stand_query_completion import calculation_setup, http_setup, prepared

__all__ = ["calculation_setup", "http_setup", "package"]


class EventDriver(Driver):
    def __init__(self):
        super().__init__()
        self.events = ()
        self.reads = 0

    def take_events(self, check_id):
        self.reads += 1
        events, self.events = self.events, ()
        return events


def connected(http_setup, calculation_setup, package):
    _, app, _, calculated = prepared(http_setup, calculation_setup)
    driver = EventDriver()
    jobs = StandJobs(driver, lambda: 0, verified(package))
    jobs.submit("first", {"kind": "INITIAL"})
    app.jobs = jobs
    return app, driver, StandWorkerBridge(app, jobs), calculated


def test_worker_reports_actual_stages_and_redacts_errors():
    events = []

    def calculate(report):
        report("LOCALIZATION")
        raise OSError("private source path")

    run_initial("first", calculate, events.append)
    assert events == [
        WorkerEvent("first", "STAGE", "LOCALIZATION"),
        WorkerEvent("first", "ERROR", "TECHNICAL_ERROR"),
    ]

    def limited(report):
        raise StandError("REGION_COUNT_LIMIT")

    events.clear()
    run_initial("first", limited, events.append)
    assert events == [WorkerEvent("first", "ERROR", "REGION_COUNT_LIMIT")]


def test_stage_is_durable_then_result_uses_existing_query_pipeline(
    http_setup, calculation_setup, package
):
    app, driver, bridge, calculated = connected(http_setup, calculation_setup, package)
    driver.events = (WorkerEvent("first", "STAGE", "LOCALIZATION"),)
    bridge.tick()
    assert app.get("first")["state"] == "RUNNING"
    assert app.history.records["first"]["stage"] == "LOCALIZATION"
    driver.events = (
        WorkerEvent("first", "STAGE", "EMBEDDING"),
        WorkerEvent("first", "STAGE", "RANKING"),
        WorkerEvent("first", "RESULT", calculated),
    )
    bridge.tick()
    record = app.get("first")
    assert record["state"] == "COMPLETED" and record["history_status"] == "SAVED"
    assert record["cleanup_status"] == "CONFIRMED"
    assert app.artifacts.read_query_vectors(record["query"], "profile") == calculated.embeddings
    bridge.tick()
    assert app.status()["can_start"] is True


def test_cleanup_failure_keeps_valid_result_and_blocks_next_admission(
    http_setup, calculation_setup, package
):
    app, driver, bridge, calculated = connected(http_setup, calculation_setup, package)
    driver.confirmed = False
    driver.events = (
        WorkerEvent("first", "STAGE", "LOCALIZATION"),
        WorkerEvent("first", "STAGE", "EMBEDDING"),
        WorkerEvent("first", "STAGE", "RANKING"),
        WorkerEvent("first", "RESULT", calculated),
    )
    bridge.tick()
    assert app.get("first")["state"] == "COMPLETED"
    assert app.status()["block_reason"] == "CLEANUP_UNCONFIRMED"
    assert app.status()["ui_locked"] is False
    driver.confirmed = True
    bridge.tick()
    assert app.get("first")["cleanup_status"] == "CONFIRMED"
    assert app.history.records["first"]["cleanup_status"] == "CONFIRMED"
    assert app.status()["can_start"] is True


@pytest.mark.parametrize("failure", ["TIMEOUT", "RESOURCE_STOP"])
def test_supervisor_failure_wins_over_buffered_result(
    http_setup, calculation_setup, package, failure
):
    app, driver, bridge, calculated = connected(http_setup, calculation_setup, package)
    driver.events = (WorkerEvent("first", "RESULT", calculated),)
    if failure == "TIMEOUT":
        app.jobs.clock = lambda: 101
    else:
        driver.observe = lambda _: {"timestamp": 0, "rss": 10001, "mps": 1}
    bridge.tick()
    record = app.get("first")
    assert record["state"] == "FAILED" and record["outcome"] == failure
    assert record["result"] == () and "query" not in record


@pytest.mark.parametrize(
    "bad", ["foreign", "regression", "invalid_result", "missing_result", "unknown_owner"]
)
def test_bad_worker_never_publishes_result(http_setup, calculation_setup, package, bad):
    app, driver, bridge, calculated = connected(http_setup, calculation_setup, package)
    if bad == "foreign":
        driver.events = (WorkerEvent("other", "RESULT", calculated),)
    elif bad == "regression":
        driver.events = (
            WorkerEvent("first", "STAGE", "LOCALIZATION"),
            WorkerEvent("first", "STAGE", "RANKING"),
            WorkerEvent("first", "STAGE", "EMBEDDING"),
        )
    elif bad == "invalid_result":
        driver.events = (WorkerEvent("first", "RESULT", replace(calculated, results=())),)
    elif bad == "missing_result":
        driver.done = True
    else:
        driver.owned = False
        driver.events = (WorkerEvent("first", "RESULT", calculated),)
    bridge.tick()
    record = app.get("first")
    assert record["state"] == "FAILED" and record["outcome"] == "TECHNICAL_ERROR"
    assert record["result"] == () and "query" not in record
    if bad == "unknown_owner":
        assert driver.reads == 0 and app.jobs.active == "first"
        assert record["cleanup_status"] == "UNCONFIRMED"


def test_history_failure_preserves_live_stage_and_failure(http_setup, calculation_setup, package):
    app, driver, bridge, _ = connected(http_setup, calculation_setup, package)
    app.history.fail_save = True
    driver.events = (
        WorkerEvent("first", "STAGE", "LOCALIZATION"),
        WorkerEvent("first", "ERROR", "REGION_COUNT_LIMIT"),
    )
    bridge.tick()
    record = app.get("first")
    assert record["state"] == "FAILED" and record["stage"] == "LOCALIZATION"
    assert record["outcome"] == "REGION_COUNT_LIMIT" and record["history_status"] == "FAILED"
    assert record["cleanup_status"] == "CONFIRMED"


def test_all_events_buffered_before_process_exit_still_complete(
    http_setup, calculation_setup, package
):
    app, driver, bridge, calculated = connected(http_setup, calculation_setup, package)
    driver.done = True
    driver.events = (
        WorkerEvent("first", "STAGE", "LOCALIZATION"),
        WorkerEvent("first", "STAGE", "EMBEDDING"),
        WorkerEvent("first", "STAGE", "RANKING"),
        WorkerEvent("first", "RESULT", calculated),
    )
    bridge.tick()
    assert app.get("first")["state"] == "COMPLETED"


def test_cleanup_retry_cannot_promote_unsaved_query_to_saved(
    http_setup, calculation_setup, package, monkeypatch
):
    app, driver, bridge, calculated = connected(http_setup, calculation_setup, package)
    driver.confirmed = False

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(app.artifacts, "publish_query", fail)
    driver.events = (
        WorkerEvent("first", "STAGE", "LOCALIZATION"),
        WorkerEvent("first", "STAGE", "EMBEDDING"),
        WorkerEvent("first", "STAGE", "RANKING"),
        WorkerEvent("first", "RESULT", calculated),
    )
    bridge.tick()
    driver.confirmed = True
    bridge.tick()
    assert app.get("first")["cleanup_status"] == "CONFIRMED"
    assert app.get("first")["history_status"] == "FAILED"


def test_worker_entry_point_runs_calculator_only_after_durable_accept(
    http_setup, calculation_setup, package
):
    from product_search.search.nail_contracts import PhotoInput
    from tests.test_stand_api import image_bytes, upload
    from tests.test_stand_calculation import calculate_initial

    client, app, _ = http_setup
    app.context["catalog_photo_ids"] = ("1", "2")
    driver = EventDriver()
    jobs = StandJobs(driver, lambda: 0, verified(package))
    app.jobs = jobs

    def start(check_id, command):
        assert app.history.records[check_id]["state"] == "QUEUED"
        photo = PhotoInput(1, "a" * 32, command["photo_sha"])

        def calculate(report):
            return calculate_initial(
                photo,
                calculation_setup.processor,
                calculation_setup.embedding,
                calculation_setup.profile,
                calculation_setup.catalog,
                "frozen",
                report,
                max_solver_states=16384,
            )

        events = []
        run_initial(check_id, calculate, events.append)
        driver.events = tuple(events)
        driver.done = True

    driver.start = start
    assert upload(client, data=image_bytes(size=(3, 2))).status_code == 202
    StandWorkerBridge(app, jobs).tick()
    record = client.get("/api/photo_check/first").json()
    assert record["state"] == "COMPLETED" and record["query"]["completeness"] == "COMPLETE"
    assert len(calculation_setup.embedding.calls) == 3


@pytest.mark.parametrize("mode", ["overflow", "transport", "after_terminal"])
def test_invalid_event_batch_is_fail_closed(http_setup, calculation_setup, package, mode):
    app, driver, bridge, _ = connected(http_setup, calculation_setup, package)
    if mode == "overflow":
        driver.events = (WorkerEvent("first", "STAGE", "LOCALIZATION"),) * 9
    elif mode == "after_terminal":
        driver.events = (
            WorkerEvent("first", "ERROR", "REGION_COUNT_LIMIT"),
            WorkerEvent("first", "STAGE", "LOCALIZATION"),
        )
    else:

        def broken(_):
            raise OSError("private transport")

        driver.take_events = broken
    bridge.tick()
    assert app.get("first")["outcome"] == "TECHNICAL_ERROR"
    assert app.get("first")["cleanup_status"] == "CONFIRMED"


def test_calculator_resource_stop_retains_factual_outcome():
    events = []

    def calculate(report):
        raise StandError("RESOURCE_STOP")

    run_initial("first", calculate, events.append)
    assert events == [WorkerEvent("first", "ERROR", "RESOURCE_STOP")]


def test_unknown_ownership_retries_cleanup_after_ownership_is_proven(
    http_setup, calculation_setup, package
):
    app, driver, bridge, _ = connected(http_setup, calculation_setup, package)
    driver.owned = False
    bridge.tick()
    assert app.get("first")["state"] == "FAILED"
    driver.owned = True
    bridge.tick()
    assert app.jobs.active is None and app.status()["can_start"] is True
    assert app.get("first")["cleanup_status"] == "CONFIRMED"


@pytest.mark.parametrize("outcome", ["REGION_COUNT_LIMIT", "RESOURCE_STOP", "TECHNICAL_ERROR"])
def test_error_event_preserves_allowed_outcome(http_setup, calculation_setup, package, outcome):
    app, driver, bridge, _ = connected(http_setup, calculation_setup, package)
    driver.events = (WorkerEvent("first", "ERROR", outcome),)
    bridge.tick()
    assert app.get("first")["outcome"] == outcome
    assert app.get("first")["cleanup_status"] == "CONFIRMED"


def test_worker_entry_rejects_execution_without_owned_session_and_lease():
    from product_search.infrastructure.stand_worker import run_stand_worker

    with pytest.raises(StandError, match="STAND_NOT_READY"):
        run_stand_worker(None, {}, None, None, None, None, lease_fd=-1)


def test_decode_cannot_accept_result_after_job_deadline(http_setup, calculation_setup, package):
    app, driver, bridge, calculated = connected(http_setup, calculation_setup, package)
    clock = [0]
    app.jobs.clock = lambda: clock[0]
    driver.done = True

    def events(_):
        clock[0] = 101
        return (
            WorkerEvent("first", "STAGE", "LOCALIZATION"),
            WorkerEvent("first", "STAGE", "EMBEDDING"),
            WorkerEvent("first", "STAGE", "RANKING"),
            WorkerEvent("first", "RESULT", calculated),
        )

    driver.take_events = events
    bridge.tick()
    assert app.get("first")["state"] == "FAILED"
    assert app.get("first")["outcome"] == "TIMEOUT"


def test_stage_save_cannot_accept_result_after_deadline(http_setup, calculation_setup, package):
    app, driver, bridge, calculated = connected(http_setup, calculation_setup, package)
    clock = [0]
    app.jobs.clock = lambda: clock[0]
    stage = app.worker_stage

    def slow(check_id, value):
        result = stage(check_id, value)
        clock[0] = 101
        return result

    app.worker_stage = slow
    driver.events = (
        WorkerEvent("first", "STAGE", "LOCALIZATION"),
        WorkerEvent("first", "STAGE", "EMBEDDING"),
        WorkerEvent("first", "STAGE", "RANKING"),
        WorkerEvent("first", "RESULT", calculated),
    )
    bridge.tick()
    assert app.get("first")["state"] == "FAILED"
    assert app.get("first")["outcome"] == "TIMEOUT"
