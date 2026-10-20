"""Show the latest started finite replenishment campaign; never starts processing."""

import math
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO)]

from product_search.infrastructure import replenishment_campaign_monitor as campaign
from product_search.infrastructure.replenishment_monitor import _json
from product_search.infrastructure.replenishment_monitor import main as monitor_main


def latest_campaign(base):
    candidates = []
    for summary in base.glob("*/prepared-summary.json"):
        data = _json(summary)
        runtime = data.get("root")
        if not isinstance(runtime, str) or not Path(runtime).is_absolute():
            continue
        marker = Path(runtime) / "campaign-started.json"
        if not marker.exists():
            marker = summary.parent / "launch.json"
        if not marker.exists():
            continue
        started = _json(marker).get("started_at")
        if type(started) not in (int, float) or not math.isfinite(started) or started <= 0:
            raise ValueError("Некорректное время запуска")
        candidates.append((started, summary.parent))
    if not candidates:
        raise ValueError("Нет запущенных пакетов пополнения")
    return max(candidates, key=lambda pair: pair[0])[1]


def campaign_state(view):
    # The batch may finish while campaign verification and later batches remain.
    if view["state"] == "COMPLETED" and not view["terminal"]:
        view = {**view, "state": "RUNNING"}
    return view


class LatestCampaignMonitor(campaign.CampaignMonitor):
    def snapshot(self, **kwargs):
        return campaign_state(super().snapshot(**kwargs))


class SystemNotifications:
    """Only actionable OS alerts; terminal diagnostics retain every event."""

    def __init__(self, send, *, clock=time.monotonic):
        self.send, self.clock = send, clock
        self.last_pressure = None
        self.interruption_sent = False

    def __call__(self, alert):
        code = alert.get("code")
        if code == "MEMORY_WARNING":
            now = self.clock()
            if self.last_pressure is not None and now - self.last_pressure < 300:
                return True
            self.last_pressure = now
        elif code in {"RESOURCE_STOP", "STOPPED", "ERROR"}:
            if self.interruption_sent:
                return True
            self.interruption_sent = True
        else:
            return True
        return self.send(alert)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    once = "--once" in args
    if once:
        args.remove("--once")
    try:
        root = latest_campaign(REPO / "artifacts/corpus-replenishment")
    except (OSError, ValueError, KeyError) as error:
        print(f"Монитор недоступен: {type(error).__name__}.", file=sys.stderr)
        return 5
    if "--json" not in args:
        print(f"Последний запущенный пакет: {root.name}", flush=True)
    campaign.CampaignMonitor = LatestCampaignMonitor
    campaign.notify_macos = SystemNotifications(campaign.notify_macos)
    return monitor_main(["--campaign-root", str(root), *([] if once else ["--watch"]), *args])


if __name__ == "__main__":
    raise SystemExit(main())
