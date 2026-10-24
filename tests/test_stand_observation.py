import os
from types import SimpleNamespace

import pytest

from product_search.infrastructure.nail_build_composition import publish_private_json
from product_search.infrastructure.stand_observation import (
    StandMacObservation,
    publish_mps_telemetry,
)
from product_search.search.replenishment_contracts import Ownership
from product_search.search.stand_contracts import StandError
from tests.test_stand_jobs import package, verified

__all__ = ["package"]


@pytest.fixture
def telemetry(tmp_path, package):
    tmp_path.chmod(0o700)
    path = tmp_path / "telemetry.json"
    owner = Ownership("first", "nonce", 1)
    child = SimpleNamespace(pid=123, poll=lambda: None)

    def command(argv, **kwargs):
        if argv[0] == "/bin/ps":
            return SimpleNamespace(
                returncode=0, stdout=f"{os.getpid()} 1 {os.getpid()} 1\n123 {os.getpid()} 123 1\n"
            )
        return SimpleNamespace(returncode=0, stdout="1")

    sample = StandMacObservation(
        verified(package), lambda owner: path, command=command, clock=lambda: 1
    )
    return SimpleNamespace(path=path, owner=owner, child=child, sample=sample)


def test_mac_host_sample_is_bound_to_owned_pid_and_nonce(telemetry):
    t = telemetry
    publish_private_json(t.path, {"pid": 123, "nonce": "nonce", "observed_at": 1, "mps_bytes": 12})
    sample = t.sample(t.owner, t.child)
    assert sample == {"timestamp": 1, "rss": 2048, "mps": 12}


@pytest.mark.parametrize("bad", ["missing", "pid", "nonce", "stale", "nan", "limit"])
def test_unknown_or_wrong_worker_telemetry_is_never_zero(telemetry, bad):
    t = telemetry
    value = {"pid": 123, "nonce": "nonce", "observed_at": 1, "mps_bytes": 12}
    if bad == "pid":
        value["pid"] = 456
    if bad == "nonce":
        value["nonce"] = "foreign"
    if bad == "stale":
        value["observed_at"] = -10
    if bad == "nan":
        value["observed_at"] = float("nan")
    if bad == "limit":
        value["mps_bytes"] = 10001
    if bad != "missing":
        publish_private_json(t.path, value)
    with pytest.raises(StandError, match="RESOURCE_STOP"):
        t.sample(t.owner, t.child)


def test_child_exit_preserves_only_recent_last_sample_without_inventing_zero(telemetry):
    t = telemetry
    t.child.poll = lambda: 0
    with pytest.raises(StandError, match="RESOURCE_STOP"):
        t.sample(t.owner, t.child)
    t.child.poll = lambda: None
    publish_private_json(t.path, {"pid": 123, "nonce": "nonce", "observed_at": 1, "mps_bytes": 12})
    previous = t.sample(t.owner, t.child)
    t.child.poll = lambda: 0
    assert t.sample(t.owner, t.child) == previous


def test_publish_mps_telemetry_reads_real_sdk_method_without_import(telemetry, package):
    t = telemetry
    torch = SimpleNamespace(
        backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda: True)),
        mps=SimpleNamespace(driver_allocated_memory=lambda: 13),
    )
    publish_mps_telemetry(t.path, t.owner, verified(package), torch, clock=lambda: 1)
    from product_search.infrastructure.stand_worker import read_private_snapshot

    value = read_private_snapshot(t.path, max_bytes=1024)
    assert value == {"pid": os.getpid(), "nonce": "nonce", "observed_at": 1, "mps_bytes": 13}


def test_worker_mps_pulse_refreshes_only_explicit_sdk_sample(telemetry, package):
    from threading import Event

    from product_search.infrastructure.stand_observation import StandMpsPulse
    from product_search.infrastructure.stand_worker import read_private_snapshot

    t = telemetry
    sampled = Event()

    def allocated():
        sampled.set()
        return 15

    sdk = SimpleNamespace(
        backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda: True)),
        mps=SimpleNamespace(driver_allocated_memory=allocated),
    )
    pulse = StandMpsPulse(
        t.path,
        t.owner,
        verified(package),
        permit=lambda: True,
        sdk=lambda: sdk,
        poll_seconds=0.01,
        clock=lambda: 1,
    )
    pulse.start()
    try:
        assert sampled.wait(1)
        value = read_private_snapshot(t.path, max_bytes=1024)
        assert value["mps_bytes"] == 15 and value["nonce"] == "nonce"
    finally:
        pulse.close()
    assert not pulse.thread.is_alive()
