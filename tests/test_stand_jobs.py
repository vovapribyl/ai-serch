from types import SimpleNamespace

import pytest

from product_search.infrastructure.stand_jobs import StandJobs
from product_search.infrastructure.stand_runtime import verify_runtime
from product_search.search.replenishment_contracts import ExecutionPackage
from product_search.search.stand_contracts import StandError


@pytest.fixture
def package():
    return ExecutionPackage(
        1,
        *("a" * 64 for _ in range(6)),
        "START",
        100,
        10,
        10,
        1,
        1,
        3,
        20971520,
        2359296,
        10,
        1024,
        1024,
        1,
        10000,
        10000,
        2,
    )


class Driver:
    def __init__(self):
        self.owned = True
        self.confirmed = True
        self.calls = []
        self.done = False

    def start(self, check_id, command):
        self.calls.append((check_id, command))

    def owns(self, check_id):
        return self.owned

    def observe(self, check_id):
        return {"timestamp": 0, "rss": 1, "mps": 1, "done": self.done}

    def stop(self, check_id, grace, kill):
        return self.confirmed


def test_single_admission_and_cleanup_are_separate_from_completion(package):
    driver = Driver()
    jobs = StandJobs(driver, lambda: 0, verified(package))
    jobs.submit("a", {"kind": "INITIAL"})
    assert jobs.active == "a" and len(driver.calls) == 1
    with pytest.raises(StandError, match="BUSY"):
        jobs.submit("b", {})
    driver.done = True
    driver.confirmed = False
    assert jobs.poll() == "CLEANUP_UNCONFIRMED"
    assert jobs.cleanup_status == "UNCONFIRMED"
    with pytest.raises(StandError, match="CLEANUP_UNCONFIRMED"):
        jobs.submit("b", {})
    driver.confirmed = True
    assert jobs.poll() == "COMPLETED" and jobs.active is None


def test_unknown_worker_is_never_stopped_or_released(package):
    driver = Driver()
    driver.owned = False
    jobs = StandJobs(driver, lambda: 0, verified(package))
    with pytest.raises(StandError, match="CLEANUP_UNCONFIRMED"):
        jobs.recover("old")
    assert jobs.cleanup_status == "UNCONFIRMED" and jobs.active == "old"
    assert driver.calls == []


@pytest.mark.parametrize(
    "now,obs,reason",
    [
        (101, {"timestamp": 101, "rss": 1, "mps": 1}, "TIMEOUT"),
        (10, {"timestamp": 0, "rss": 1, "mps": 1}, "RESOURCE_STOP"),
        (0, {"timestamp": 0, "rss": 10001, "mps": 1}, "RESOURCE_STOP"),
        (0, {"timestamp": 0, "rss": float("nan"), "mps": 1}, "RESOURCE_STOP"),
    ],
)
def test_deadline_or_stale_unknown_resource_stops_owned_worker(package, now, obs, reason):
    driver = Driver()
    clock = SimpleNamespace(now=0)
    jobs = StandJobs(driver, lambda: clock.now, verified(package))
    jobs.submit("a", {})
    driver.observe = lambda _: obs
    clock.now = now
    assert jobs.poll() == reason
    assert jobs.cleanup_status == "CONFIRMED"


@pytest.mark.parametrize("change", ["missing", "pins", "ceiling", "no_package"])
def test_runtime_never_invents_missing_inputs_or_expands_limits(package, change):
    pins = {
        k: getattr(package, k)
        for k in (
            "input_set_sha",
            "semantic_profile_sha",
            "code_sha",
            "model_sha",
            "runtime_sha",
            "claims_sha",
        )
    }
    caps = {
        k: getattr(package, k)
        for k in (
            "max_source_bytes",
            "max_pixels",
            "max_regions",
            "max_wire_bytes",
            "max_vector_bytes",
            "max_admissions",
            "rss_ceiling_bytes",
            "mps_ceiling_bytes",
        )
    }
    assert verify_runtime(package, pins, caps).package is package
    if change == "missing":
        caps.pop("rss_ceiling_bytes")
    if change == "pins":
        pins["code_sha"] = "b" * 64
    if change == "ceiling":
        caps["max_regions"] = 9
    if change == "no_package":
        package = None
    with pytest.raises(StandError, match="STAND_NOT_READY"):
        verify_runtime(package, pins, caps)


@pytest.mark.parametrize("package", [None, SimpleNamespace(overall_seconds=float("inf"))])
def test_invalid_runtime_is_rejected_before_driver_start(package):
    driver = Driver()
    jobs = StandJobs(driver, lambda: 0, package)
    with pytest.raises(StandError, match="STAND_NOT_READY"):
        jobs.submit("a", {})
    assert driver.calls == [] and jobs.active is None


def verified(package):
    pins = {
        k: "a" * 64
        for k in (
            "input_set_sha",
            "semantic_profile_sha",
            "code_sha",
            "model_sha",
            "runtime_sha",
            "claims_sha",
        )
    }
    caps = {
        k: getattr(package, k)
        for k in (
            "max_source_bytes",
            "max_pixels",
            "max_regions",
            "max_wire_bytes",
            "max_vector_bytes",
            "max_admissions",
            "max_wire_bytes",
            "max_vector_bytes",
            "max_admissions",
            "rss_ceiling_bytes",
            "mps_ceiling_bytes",
        )
    }
    return verify_runtime(package, pins, caps)


@pytest.mark.parametrize("after, expected", [(1, None), (101, "TIMEOUT")])
def test_resource_sample_is_compared_with_clock_after_observation(package, after, expected):
    clock = SimpleNamespace(now=0)
    driver = Driver()
    jobs = StandJobs(driver, lambda: clock.now, verified(package))
    jobs.submit("first", {})

    def sample(_):
        clock.now = after
        return {"timestamp": after, "rss": 1, "mps": 1}

    driver.observe = sample
    assert jobs.poll() == expected


def test_driver_runtime_and_orchestrator_runtime_must_match(package):
    from dataclasses import replace

    driver = Driver()
    driver.runtime = verified(replace(package, overall_seconds=99))
    jobs = StandJobs(driver, lambda: 0, verified(package))
    with pytest.raises(StandError, match="STAND_NOT_READY"):
        jobs.submit("first", {})
    assert driver.calls == []
