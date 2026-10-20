import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "latest_monitor",
    Path(__file__).resolve().parents[1] / "scripts/monitor_latest_replenishment.py",
)
module = importlib.util.module_from_spec(spec)


def test_selects_latest_started_campaign_even_if_finished(tmp_path):
    spec.loader.exec_module(module)
    for name, started in [("old", 10), ("new", 20), ("prepared_only", None)]:
        artifact = tmp_path / name
        artifact.mkdir(mode=0o700)
        runtime = artifact / "runtime"
        runtime.mkdir(mode=0o700)
        for path, data in [(artifact / "prepared-summary.json", {"root": str(runtime)})]:
            path.write_text(json.dumps(data))
            path.chmod(0o600)
        if started is not None:
            path = runtime / "campaign-started.json"
            path.write_text(json.dumps({"started_at": started}))
            path.chmod(0o600)
        if name == "new":
            (artifact / "campaign-result.json").write_text("{}")
    assert module.latest_campaign(tmp_path).name == "new"
    (tmp_path / "new/launch.json").write_text(json.dumps({"started_at": 20}))
    (tmp_path / "new/launch.json").chmod(0o600)
    (tmp_path / "new/runtime/campaign-started.json").unlink()
    assert module.latest_campaign(tmp_path).name == "new"


def test_no_campaign_is_an_explicit_error(tmp_path):
    spec.loader.exec_module(module)
    with pytest.raises(ValueError, match="Нет запущенных"):
        module.latest_campaign(tmp_path)


def test_viewer_distinguishes_completed_batch_from_completed_campaign():
    spec.loader.exec_module(module)
    view = {"state": "COMPLETED", "terminal": False}
    assert module.campaign_state(view)["state"] == "RUNNING"
    view["terminal"] = True
    assert module.campaign_state(view)["state"] == "COMPLETED"


def test_system_notifications_only_pressure_and_interruption():
    spec.loader.exec_module(module)
    sent = []
    gate = module.SystemNotifications(lambda alert: sent.append(alert["code"]) or True)
    for code in ["HEARTBEAT_STALE", "COMPLETED", "ARCHIVE_FAILED", "FINAL_SUMMARY_MISSING", None]:
        assert gate({"code": code}) is True
    assert sent == []
    assert gate({"code": "MEMORY_WARNING"}) is True
    assert gate({"code": "RESOURCE_STOP"}) is True
    assert gate({"code": "STOPPED"}) is True
    assert gate({"code": "ERROR"}) is True
    assert sent == ["MEMORY_WARNING", "RESOURCE_STOP"]


def test_pressure_notifications_have_cooldown_across_batches():
    spec.loader.exec_module(module)
    sent = []
    now = [10]
    gate = module.SystemNotifications(
        lambda alert: sent.append(alert) or True, clock=lambda: now[0]
    )
    for tick in [10, 13, 15, 30, 309, 310]:
        now[0] = tick
        gate({"code": "MEMORY_WARNING"})
    assert len(sent) == 2


def test_main_installs_system_notification_filter(tmp_path, monkeypatch):
    spec.loader.exec_module(module)
    sent = []
    monkeypatch.setattr(module, "latest_campaign", lambda _: tmp_path)
    monkeypatch.setattr(module.campaign, "notify_macos", lambda alert: sent.append(alert) or True)
    # Restore both mutations made by main after this test.
    monkeypatch.setattr(module.campaign, "CampaignMonitor", module.campaign.CampaignMonitor)

    def watch(args):
        assert "--notify-macos" in args
        for code in ["HEARTBEAT_STALE", "MEMORY_WARNING", "COMPLETED", "STOPPED"]:
            module.campaign.notify_macos({"code": code})
        return 0

    monkeypatch.setattr(module, "monitor_main", watch)
    assert module.main(["--once", "--notify-macos"]) == 0
    assert [alert["code"] for alert in sent] == ["MEMORY_WARNING", "STOPPED"]
