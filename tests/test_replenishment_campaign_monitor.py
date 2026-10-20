import hashlib
import json
from types import SimpleNamespace

import pytest

from product_search.infrastructure.replenishment_campaign_monitor import (
    AlertTracker,
    CampaignMonitor,
    notify_macos,
    render_campaign,
)
from tests.test_replenishment_monitor import fixture


def write(path, data):
    path.write_text(json.dumps(data))
    path.chmod(0o600)


@pytest.fixture
def campaign(tmp_path):
    tmp_path.chmod(0o700)
    artifact = tmp_path / "artifact"
    artifact.mkdir(mode=0o700)
    runtime = tmp_path / "runtime"
    runtime.mkdir(mode=0o700)
    groups = {}
    for name in ["G01", "G02"]:
        group = runtime / name
        group.mkdir(mode=0o700)
        phase = group / "N01"
        phase.mkdir(mode=0o700)
        package = {"fixture": name}
        digest = hashlib.sha256(
            json.dumps(package, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        ).hexdigest()
        write(phase / "execution-package.proposed.json", package)
        write(
            group / "sequence-prepared.json",
            {"phases": {"N01": {"root": str(phase), "photos": 5, "package_sha": digest}}},
        )
        groups[name] = {"root": str(group), "photos": 5}
    write(runtime / "all-prepared.json", {"photos": 10, "groups": groups})
    write(artifact / "prepared-summary.json", {"root": str(runtime)})
    return artifact, runtime


def complete_first(runtime):
    phase = runtime / "G01/N01"
    package = json.loads((phase / "execution-package.proposed.json").read_text())
    digest = hashlib.sha256(
        json.dumps(package, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    write(
        phase / "probe050-result.json",
        {
            "checks_passed": True,
            "package_sha": digest,
            "answer": {"status": "OK", "summary": {"reason": "COMPLETED"}},
            "phase_summary": {"ready": 3, "deferred": 1, "no_nails": 1, "total": 5},
        },
    )


def running_second(runtime, *, resources=None):
    p = runtime / "G02/N01"
    return fixture(
        p,
        [
            {
                "sequence": 1,
                "event": "batch",
                "phase": "before",
                "monotonic": 10,
                "total_photos": 5,
            },
            {
                "sequence": 2,
                "event": "stage",
                "phase": "before",
                "monotonic": 11,
                "stage_key": "localization",
                "model_key": "",
            },
        ],
        resources or {"status": "OK", "observed_at": 14, "sample": {}},
    )


def test_global_counts_are_not_reset_or_replaced_by_stale_ledger(campaign):
    artifact, runtime = campaign
    complete_first(runtime)
    running_second(runtime)
    write(artifact / "source-progress.json", {"counts": {"NOT_ATTEMPTED": 10, "READY": 0}})
    view = CampaignMonitor(artifact).snapshot(now=15)
    assert view["state"] == "RUNNING"
    assert view["verified_photos"] == 5 and view["ready"] == 3
    assert view["deferred"] == view["no_nails"] == 1
    assert view["total_photos"] == 10 and view["remaining_photos"] == 5
    assert view["active_group"] == "G02" and view["active_phase"] == "N01"
    assert "private-" not in render_campaign(view)


def test_stop_is_reported_even_when_final_collector_never_writes_result(campaign):
    artifact, runtime = campaign
    complete_first(runtime)
    phase = running_second(runtime)
    write(phase / "probe050-answer.json", {"status": "STOPPED", "reason": "WAIT_TIMEOUT"})
    write(
        runtime / "G02/sequence-result.json",
        {"status": "FAILED", "evidence_archive_error": "FileNotFoundError"},
    )
    view = CampaignMonitor(artifact).snapshot(now=15)
    assert view["state"] == "STOPPED" and view["reason"] == "WAIT_TIMEOUT"
    assert view["report_status"] == "ARCHIVE_FAILED"
    alerts = AlertTracker().update(view)
    assert {a["code"] for a in alerts} >= {"STOPPED", "ARCHIVE_FAILED"}


def test_terminal_counts_are_not_confused_with_current_partial_phase(campaign):
    artifact, runtime = campaign
    complete_first(runtime)
    write(
        artifact / "campaign-result.json",
        {
            "status": "STOP",
            "reason": "WAIT_TIMEOUT",
            "evidence_archive_recovered": True,
            "counts": {
                "READY": 3,
                "DEFERRED": 1,
                "NO_NAILS": 1,
                "ERROR": 0,
                "INTERRUPTED": 2,
                "NOT_ATTEMPTED": 3,
            },
        },
    )
    view = CampaignMonitor(artifact).snapshot(now=15)
    assert view["ready"] == 3 and view["interrupted"] == 2 and view["not_attempted"] == 3
    assert view["state"] == "STOPPED" and view["report_status"] == "RECOVERED"
    assert not any(a["code"] == "HEARTBEAT_STALE" for a in AlertTracker().update(view))


def test_warning_and_stale_heartbeat_are_alerted_once_per_episode(campaign):
    artifact, runtime = campaign
    running_second(runtime, resources={"status": "WARNING", "observed_at": 14, "sample": {}})
    monitor, alerts = CampaignMonitor(artifact), AlertTracker()
    view = monitor.snapshot(now=15)
    assert [a["code"] for a in alerts.update(view)] == ["MEMORY_WARNING"]
    assert alerts.update(view) == []
    stale = monitor.snapshot(now=25)
    assert [a["code"] for a in alerts.update(stale)] == ["HEARTBEAT_STALE"]


def test_malformed_summary_does_not_invent_zero_or_completion(campaign):
    artifact, runtime = campaign
    complete_first(runtime)
    write(artifact / "campaign-result.json", {"status": "OK", "counts": {"READY": 10}})
    with pytest.raises(ValueError):
        CampaignMonitor(artifact).snapshot(now=15)


def test_forged_phase_summary_is_rejected(campaign):
    artifact, runtime = campaign
    complete_first(runtime)
    path = runtime / "G01/N01/probe050-result.json"
    data = json.loads(path.read_text())
    data["package_sha"] = "0" * 64
    write(path, data)
    with pytest.raises(ValueError):
        CampaignMonitor(artifact).snapshot(now=15)


def test_notification_arguments_are_not_shell_code_and_failure_is_visible():
    calls = []
    alert = {"title": "Корпус", "message": "Остановка WAIT_TIMEOUT"}

    def run(argv, **kw):
        calls.append((argv, kw))
        return SimpleNamespace(returncode=0)

    assert notify_macos(alert, run=run)
    assert calls[0][0][-2:] == [alert["title"], alert["message"]]
    assert calls[0][1]["shell"] is False and calls[0][1]["timeout"] == 3
    assert not notify_macos(alert, run=lambda *a, **k: (_ for _ in ()).throw(OSError("private")))


def test_saved_terminal_counts_do_not_hide_archive_failure(campaign):
    artifact, runtime = campaign
    complete_first(runtime)
    write(
        runtime / "G01/sequence-result.json",
        {"status": "FAILED", "evidence_archive_error": "FileNotFoundError"},
    )
    write(
        artifact / "campaign-result.json",
        {
            "status": "STOP",
            "reason": "WAIT_TIMEOUT",
            "counts": {
                "READY": 3,
                "DEFERRED": 1,
                "NO_NAILS": 1,
                "ERROR": 0,
                "INTERRUPTED": 0,
                "NOT_ATTEMPTED": 5,
            },
        },
    )
    assert CampaignMonitor(artifact).snapshot(now=15)["report_status"] == "ARCHIVE_FAILED"


def test_native_stop_does_not_end_monitor_before_archive_result(campaign):
    artifact, runtime = campaign
    phase = running_second(runtime)
    write(phase / "probe050-answer.json", {"status": "STOPPED", "reason": "WAIT_TIMEOUT"})
    view = CampaignMonitor(artifact).snapshot(now=15)
    assert view["state"] == "STOPPED" and not view["terminal"]


def test_watch_alerts_on_later_archive_failure_and_suppresses_repeat_stop(monkeypatch):
    import io

    from product_search.infrastructure import replenishment_campaign_monitor as module

    base = {
        "state": "STOPPED",
        "reason": "WAIT_TIMEOUT",
        "ready": 3,
        "deferred": 1,
        "no_nails": 1,
        "verified_photos": 5,
        "total_photos": 10,
        "remaining_photos": 5,
        "interrupted": None,
        "not_attempted": None,
        "active_group": "G01",
        "active_phase": "N01",
        "batch": None,
        "report_status": "COLLECTING",
        "terminal": False,
    }
    views = iter([base, {**base, "report_status": "ARCHIVE_FAILED", "terminal": True}])
    monkeypatch.setattr(
        module, "CampaignMonitor", lambda root: SimpleNamespace(snapshot=lambda: next(views))
    )
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    calls = []
    monkeypatch.setattr(module, "notify_macos", lambda alert: calls.append(alert["code"]) or True)
    args = SimpleNamespace(
        seconds=10, interval=1, campaign_root="fixture", watch=True, json=False, notify_macos=True
    )
    stdout = io.StringIO()
    assert module.watch_campaign(args, stdout=stdout, stderr=io.StringIO()) == 0
    assert calls == ["STOPPED", "ARCHIVE_FAILED"]


def test_bad_monitor_root_reports_notification_without_exposing_path(monkeypatch):
    import io

    from product_search.infrastructure import replenishment_campaign_monitor as module
    from product_search.infrastructure.replenishment_monitor import main

    calls = []
    monkeypatch.setattr(module, "notify_macos", lambda alert: calls.append(alert) or True)
    stdout, stderr = io.StringIO(), io.StringIO()
    assert (
        main(
            ["--campaign-root", "/does-not-exist-private", "--notify-macos"],
            stdout=stdout,
            stderr=stderr,
        )
        == 5
    )
    assert len(calls) == 1 and "does-not-exist-private" not in str(calls)
    assert stderr.getvalue() == "MONITOR_UNAVAILABLE\n"


def test_watch_reads_real_file_updates_across_phases_without_ml(campaign, monkeypatch):
    import io
    import time

    from product_search.infrastructure import replenishment_campaign_monitor as module

    artifact, runtime = campaign
    fixture(
        runtime / "G01/N01",
        [
            {
                "sequence": 1,
                "event": "batch",
                "phase": "before",
                "monotonic": time.monotonic(),
                "total_photos": 5,
            },
        ],
        {"status": "OK", "observed_at": time.monotonic(), "sample": {}},
    )
    cycles = []

    def advance(_):
        cycles.append(1)
        if len(cycles) == 1:
            complete_first(runtime)
            running_second(
                runtime, resources={"status": "OK", "observed_at": time.monotonic(), "sample": {}}
            )
        else:
            path = runtime / "G02/N01"
            package = json.loads((path / "execution-package.proposed.json").read_text())
            digest = hashlib.sha256(
                json.dumps(
                    package, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                ).encode()
            ).hexdigest()
            write(
                path / "probe050-result.json",
                {
                    "checks_passed": True,
                    "package_sha": digest,
                    "answer": {"status": "OK", "summary": {"reason": "COMPLETED"}},
                    "phase_summary": {"ready": 4, "deferred": 0, "no_nails": 1, "total": 5},
                },
            )
            write(
                artifact / "campaign-result.json",
                {
                    "status": "OK",
                    "counts": {
                        "READY": 7,
                        "DEFERRED": 1,
                        "NO_NAILS": 2,
                        "ERROR": 0,
                        "INTERRUPTED": 0,
                        "NOT_ATTEMPTED": 0,
                    },
                },
            )

    monkeypatch.setattr(module.time, "sleep", advance)
    args = SimpleNamespace(
        seconds=30, interval=1, campaign_root=artifact, watch=True, json=True, notify_macos=False
    )
    stdout = io.StringIO()
    assert module.watch_campaign(args, stdout=stdout, stderr=io.StringIO()) == 0
    frames = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert [f["ready"] for f in frames] == [0, 3, 7]
    assert [f["verified_photos"] for f in frames] == [0, 5, 10]
    assert frames[-1]["state"] == "COMPLETED" and frames[-1]["terminal"]


def test_resource_stop_alert_does_not_wait_for_outer_summary(campaign):
    artifact, runtime = campaign
    running_second(
        runtime,
        resources={
            "status": "STOP",
            "observed_at": 14,
            "sample": {},
            "diagnostic": {
                "reason": "PRESSURE_CRITICAL",
                "check": "RESOURCE_LIMITS",
                "sample_current": True,
            },
            "sample_observed_at": 14,
        },
    )
    view = CampaignMonitor(artifact).snapshot(now=15)
    assert [a["code"] for a in AlertTracker().update(view)] == ["RESOURCE_STOP"]


def test_runner_diagnostics_stop_reason_is_explained(campaign):
    artifact, runtime = campaign
    complete_first(runtime)
    write(
        artifact / "campaign-result.json",
        {
            "status": "STOP",
            "reason": "RuntimeError:SAM_DIAGNOSTICS",
            "counts": {
                "READY": 3,
                "DEFERRED": 1,
                "NO_NAILS": 1,
                "ERROR": 0,
                "INTERRUPTED": 0,
                "NOT_ATTEMPTED": 5,
            },
        },
    )
    view = CampaignMonitor(artifact).snapshot()
    assert view["reason"] == "SAM_DIAGNOSTICS"
    assert "диагностик" in render_campaign(view).lower()


def test_completed_phase_does_not_finish_campaign_before_final_result(campaign, monkeypatch):
    artifact, runtime = campaign
    phase = running_second(runtime)
    import product_search.infrastructure.replenishment_campaign_monitor as module

    monkeypatch.setattr(
        module,
        "snapshot",
        lambda *a, **k: {
            "state": "COMPLETED",
            "closed": True,
            "failure": None,
        },
    )
    monitor = CampaignMonitor(artifact)
    view = monitor.snapshot()
    assert view["state"] == "RUNNING"
    assert view["terminal"] is False
    assert not any(alert["code"] == "COMPLETED" for alert in AlertTracker().update(view))
    complete_first(runtime)
    write(
        phase / "probe050-result.json",
        json.loads((runtime / "G01/N01/probe050-result.json").read_text()),
    )
    # Second group has its own package identity.
    result = json.loads((phase / "probe050-result.json").read_text())
    manifest = json.loads((runtime / "G02/sequence-prepared.json").read_text())
    result["package_sha"] = manifest["phases"]["N01"]["package_sha"]
    write(phase / "probe050-result.json", result)
    write(
        artifact / "campaign-result.json",
        {
            "status": "OK",
            "reason": None,
            "counts": {
                "READY": 6,
                "DEFERRED": 2,
                "NO_NAILS": 2,
                "ERROR": 0,
                "INTERRUPTED": 0,
                "NOT_ATTEMPTED": 0,
            },
        },
    )
    final = monitor.snapshot()
    assert final["state"] == "COMPLETED" and final["terminal"] is True
    assert [a["code"] for a in AlertTracker().update(final)] == ["COMPLETED"]


@pytest.mark.parametrize("reason", ["DB_READINESS_FAILED", "DB_CONTAINER_EXITED", "DB_AUTH_FAILED"])
def test_database_startup_failure_has_a_known_reason(campaign, reason):
    artifact, _runtime = campaign
    write(
        artifact / "campaign-result.json",
        {
            "status": "STOP",
            "reason": "RuntimeError:" + reason,
            "counts": {
                "READY": 0,
                "DEFERRED": 0,
                "NO_NAILS": 0,
                "ERROR": 0,
                "INTERRUPTED": 0,
                "NOT_ATTEMPTED": 10,
            },
        },
    )
    view = CampaignMonitor(artifact).snapshot()
    assert view["state"] == "STOPPED" and view["reason"] == reason
    assert "БД" in render_campaign(view)
