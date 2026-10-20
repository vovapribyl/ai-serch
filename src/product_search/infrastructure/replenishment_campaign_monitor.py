"""Series view over bounded private evidence; no DB, SDK or worker control."""

import hashlib
import json
import re
import subprocess
import time
from pathlib import Path

from .nail_runtime import validate_runtime_root
from .replenishment_monitor import REASON_DESCRIPTIONS, STOP_REASONS, _json, snapshot


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid aggregate")
    return value


def _label(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Invalid phase label")
    return value


class CampaignMonitor:
    """Keep completed small summaries cached; read journals only for the active phase."""

    def __init__(self, root):
        self.root = validate_runtime_root(Path(root))
        self.runtime = Path(_json(self.root / "prepared-summary.json")["root"])
        self.cache = {}

    def _read(self, path):
        info = path.lstat()
        signature = (info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size)
        cached = self.cache.get(path)
        if cached is None or cached[0] != signature:
            self.cache[path] = (signature, _json(path))
        return self.cache[path][1]

    def _path(self, declared):
        relative = Path(declared).relative_to(self.runtime)
        for root in (self.runtime, self.root / "runtime-results", self.root / "prepared"):
            path = root / relative
            if path.exists():
                if path.is_symlink() or any(p == ".." for p in relative.parts):
                    raise ValueError("Invalid campaign path")
                return validate_runtime_root(path)
        raise ValueError("Missing campaign evidence")

    def snapshot(self, *, now=None):
        manifest_root = self.runtime if self.runtime.exists() else self.root / "prepared"
        manifest = self._read(manifest_root / "all-prepared.json")
        total = _count(manifest["photos"])
        view = {
            "state": "WAITING",
            "reason": None,
            "total_photos": total,
            "verified_photos": 0,
            "ready": 0,
            "deferred": 0,
            "no_nails": 0,
            "interrupted": None,
            "not_attempted": None,
            "active_group": None,
            "active_phase": None,
            "batch": None,
            "report_status": "PENDING",
            "terminal": False,
        }
        phase_total = phases = 0
        group_failure = None
        failure_age = None
        for name, group in manifest["groups"].items():
            _label(name)
            group_root = self._path(group["root"])
            group_manifest = self._read(group_root / "sequence-prepared.json")
            for label, phase in group_manifest["phases"].items():
                _label(label)
                phases += 1
                if phases > 1000:
                    raise ValueError("Campaign exceeds monitor bound")
                size = _count(phase["photos"])
                phase_total += size
                phase_root = self._path(phase["root"])
                result = phase_root / "probe050-result.json"
                data = self._read(result) if result.exists() else None
                if data and data.get("checks_passed") is True:
                    package = self._read(phase_root / "execution-package.proposed.json")
                    digest = hashlib.sha256(
                        json.dumps(
                            package, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                        ).encode()
                    ).hexdigest()
                    if digest != phase["package_sha"] or data.get("package_sha") != digest:
                        raise ValueError("Phase identity mismatch")
                    if (
                        data.get("answer", {}).get("status") != "OK"
                        or data["answer"].get("summary", {}).get("reason") != "COMPLETED"
                    ):
                        raise ValueError("Unverified phase")
                    counts = data["phase_summary"]
                    values = [_count(counts[k]) for k in ("ready", "deferred", "no_nails")]
                    if sum(values) != size or counts["total"] != size:
                        raise ValueError("Inconsistent phase counts")
                    for key, value in zip(("ready", "deferred", "no_nails"), values):
                        view[key] += value
                    view["verified_photos"] += size
                elif (
                    list((phase_root / "operation-logs").glob("operations-*"))
                    or (phase_root / "probe050-answer.json").exists()
                ):
                    view.update(active_group=name, active_phase=label)
                    if phase_root == Path(phase["root"]):
                        view["batch"] = snapshot(phase_root, now=now)
            result = group_root / "sequence-result.json"
            if result.exists():
                result = self._read(result)
                if result.get("status") == "FAILED":
                    group_failure = result
                    failure_age = max(
                        0, time.time() - (group_root / "sequence-result.json").stat().st_mtime
                    )
        if phase_total != total:
            raise ValueError("Incomplete campaign inventory")
        batch = view["batch"]
        if batch:
            view["state"] = "RUNNING" if batch["state"] == "COMPLETED" else batch["state"]
            view["reason"] = (batch.get("failure") or {}).get("reason")
        if group_failure:
            view["state"] = "STOPPED"
            view["report_status"] = "COLLECTING"
            if group_failure.get("evidence_archive_error"):
                view.update(report_status="ARCHIVE_FAILED", terminal=True)
            elif failure_age >= 30:
                # Same cleanup reserve as the current finite ingestion composition.
                view.update(report_status="FINAL_SUMMARY_MISSING", terminal=True)
        final = self.root / "campaign-result.json"
        if final.exists():
            data = self._read(final)
            counts = data["counts"]
            required = ("READY", "DEFERRED", "NO_NAILS", "ERROR", "INTERRUPTED", "NOT_ATTEMPTED")
            if (
                any(k not in counts for k in required)
                or sum(_count(counts[k]) for k in required) != total
            ):
                raise ValueError("Incomplete final counts")
            if data["status"] not in {"OK", "STOP"}:
                raise ValueError("Unknown campaign outcome")
            if data["status"] == "OK" and (
                any(counts[k] for k in ("ERROR", "INTERRUPTED", "NOT_ATTEMPTED"))
                or view["verified_photos"] != total
            ):
                raise ValueError("Unverified campaign completion")
            view.update(
                state="COMPLETED" if data["status"] == "OK" else "STOPPED",
                ready=counts["READY"],
                deferred=counts["DEFERRED"],
                no_nails=counts["NO_NAILS"],
                interrupted=counts["INTERRUPTED"],
                not_attempted=counts["NOT_ATTEMPTED"],
                terminal=True,
                report_status="ARCHIVE_FAILED"
                if group_failure and group_failure.get("evidence_archive_error")
                else "SAVED",
            )
            if data.get("evidence_archive_recovered") is True:
                view["report_status"] = "RECOVERED"
            reason = data.get("reason")
            if isinstance(reason, str) and reason.startswith("RuntimeError:"):
                reason = reason.removeprefix("RuntimeError:")
            if reason in STOP_REASONS:
                view["reason"] = reason
        view["reason"] = view["reason"] if view["reason"] in STOP_REASONS else "UNKNOWN"
        view["remaining_photos"] = total - view["verified_photos"]
        return view


def render_campaign(view):
    batch = view["batch"] or {}
    explanation = REASON_DESCRIPTIONS.get(view["reason"], "причина не установлена")
    reason = (
        "—" if view["state"] in {"WAITING", "COMPLETED"} else f"{explanation} ({view['reason']})"
    )
    lines = [
        f"Серия: {view['state']}; причина: {reason}",
        f"Проверено: {view['verified_photos']} / {view['total_photos']}; осталось без проверки: {view['remaining_photos']}",
        f"Готово: {view['ready']}; отложено: {view['deferred']}; NO_NAILS: {view['no_nails']}",
        f"Прерваны: {view['interrupted'] if view['interrupted'] is not None else 'UNKNOWN'}; не запускались: {view['not_attempted'] if view['not_attempted'] is not None else 'UNKNOWN'}",
        f"Группа: {view['active_group'] or '—'}; партия: {view['active_phase'] or '—'}; стадия: {batch.get('stage') or '—'}; модель: {batch.get('model') or '—'}",
        f"Итоговая сводка: {view['report_status']}",
    ]
    if batch:
        completed = batch.get("completed_photos")
        ok = batch.get("ok_photos")
        lines.append(
            f"Текущая партия: фото с итогом {completed if completed is not None else 'UNKNOWN'} / {batch.get('total_photos')}; OK: {ok if ok is not None else 'UNKNOWN'}"
        )
        lines.append(
            f"Checkpoint текущей партии: {batch.get('checkpoints')}; публикации: {batch.get('publications')}"
        )
        lines.append(
            f"На текущей стадии начато фото: {batch.get('stage_photos_started')}; завершено: {batch.get('stage_photos_finished')}"
        )
        age = batch.get("heartbeat_age_seconds")
        lines.append(f"Heartbeat: {age:.1f} с" if age is not None else "Heartbeat: UNKNOWN")
        lines.append(f"Ресурсы: {batch['resource_status']}; актуальны: {batch['resources_fresh']}")
        memory = lambda key: (
            "UNKNOWN" if batch.get(key) is None else f"{batch[key] / 1024**2:.1f} МиБ"
        )
        lines.append(
            f"RSS: {memory('rss_bytes')}; MPS: {memory('mps_bytes')}; давление: {batch.get('pressure')}"
        )
        elapsed, stage = batch.get("elapsed_seconds"), batch.get("stage_seconds")
        lines.append(
            f"Время партии: {elapsed:.1f} с" if elapsed is not None else "Время партии: UNKNOWN"
        )
        lines.append(
            f"Время стадии: {stage:.1f} с" if stage is not None else "Время стадии: UNKNOWN"
        )
    return "\n".join(lines)


class AlertTracker:
    """Edge-triggered notifications; repeats suppressed until the condition clears."""

    def __init__(self):
        self.active = set()

    def update(self, view):
        conditions = {}
        state = view["state"]
        if state in {"STOPPED", "ERROR", "COMPLETED"}:
            explanation = REASON_DESCRIPTIONS.get(view["reason"], "причина не установлена")
            conditions[state] = (
                f"{state}: {explanation} ({view['reason']}). Готово {view['ready']} из {view['total_photos']}."
                if state != "COMPLETED"
                else f"Серия завершена. Готово {view['ready']} из {view['total_photos']}."
            )
        batch = view["batch"] or {}
        if state == "RUNNING" and not batch.get("closed"):
            if batch.get("resource_status") == "STOP":
                conditions["RESOURCE_STOP"] = (
                    "Ресурсный guard потребовал остановку. Ожидается завершение и сохранение итогов."
                )
            if batch.get("resource_status") == "WARNING" and batch.get("resources_fresh"):
                conditions["MEMORY_WARNING"] = (
                    "Предупреждение ресурсного guard. Проверьте память и прогресс."
                )
            if batch.get("resource_status", "UNKNOWN") != "UNKNOWN" and not batch.get(
                "resources_fresh"
            ):
                conditions["HEARTBEAT_STALE"] = (
                    "Нет актуальных данных мониторинга. Это не доказательство зависания модели."
                )
        if view["report_status"] in {"ARCHIVE_FAILED", "FINAL_SUMMARY_MISSING"}:
            conditions[view["report_status"]] = (
                "Не сохранён полный итог серии или архив. Проверьте диагностику."
            )
        scope = (view["active_group"], view["active_phase"])
        keys = {(code, scope) for code in conditions}
        alerts = [
            {"code": code, "title": "Пополнение корпуса", "message": message}
            for code, message in conditions.items()
            if (code, scope) not in self.active
        ]
        self.active = keys
        return alerts


def notify_macos(alert, *, run=subprocess.run):
    script = (
        "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run"
    )
    try:
        result = run(
            ["osascript", "-e", script, alert["title"], alert["message"]],
            shell=False,
            capture_output=True,
            timeout=3,
            check=False,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _unavailable(args, stderr):
    stderr.write("MONITOR_UNAVAILABLE\n")
    if args.notify_macos and not notify_macos(
        {
            "title": "Пополнение корпуса",
            "message": "Монитор недоступен. Проверьте журнал; обработка не перезапускается.",
        }
    ):
        stderr.write("NOTIFICATION_UNAVAILABLE\n")
    return 5


def watch_campaign(args, *, stdout, stderr):
    seconds = 172800 if args.seconds is None else args.seconds
    if not 1 <= args.interval <= 60 or not 1 <= seconds <= 172800:
        raise ValueError("Invalid monitor bounds")
    try:
        monitor, alerts = CampaignMonitor(args.campaign_root), AlertTracker()
    except Exception:  # noqa: BLE001 -- do not expose private paths in alerts.
        return _unavailable(args, stderr)
    deadline = time.monotonic() + seconds
    while True:
        try:
            view = monitor.snapshot()
        except Exception:  # noqa: BLE001 -- private reader failures must be redacted.
            return _unavailable(args, stderr)
        if args.watch and stdout.isatty():
            stdout.write("\033[2J\033[H")
        stdout.write(
            (json.dumps(view, ensure_ascii=False) if args.json else render_campaign(view)) + "\n"
        )
        for alert in alerts.update(view):
            if not args.json:
                stdout.write(f"АЛЕРТ {alert['code']}: {alert['message']}\n")
            if args.notify_macos and not notify_macos(alert):
                stderr.write("NOTIFICATION_UNAVAILABLE\n")
        stdout.flush()
        if not args.watch or view["terminal"] or time.monotonic() >= deadline:
            return 0
        time.sleep(min(args.interval, max(0, deadline - time.monotonic())))
