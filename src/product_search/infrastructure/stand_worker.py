"""Explicit worker entry point and parent-side event pump; imports start no IO.

The process driver must bind its transport to its owned job, return an already
bounded tuple from take_events, and retain buffered events until taken, even
when stop closes the process. Native command/telemetry bindings remain an explicit composition responsibility.
"""

from dataclasses import dataclass

from product_search.search.nail_contracts import NailProcessingError
from product_search.search.stand_contracts import StandError


@dataclass(frozen=True)
class WorkerEvent:
    check_id: str
    kind: str
    value: object


def run_initial(check_id, calculate, emit):
    """Execute an injected calculator inside the explicitly started worker."""
    try:
        result = calculate(lambda stage: emit(WorkerEvent(check_id, "STAGE", stage)))
    except (StandError, NailProcessingError) as error:
        code = (
            error.code
            if error.code in ("REGION_COUNT_LIMIT", "RESOURCE_STOP", "TIMEOUT")
            else "TECHNICAL_ERROR"
        )
        emit(WorkerEvent(check_id, "ERROR", code))
    except Exception:  # noqa: BLE001 -- private native errors never cross the worker boundary.
        emit(WorkerEvent(check_id, "ERROR", "TECHNICAL_ERROR"))
    else:
        emit(WorkerEvent(check_id, "RESULT", result))


class StandWorkerBridge:
    """Pump one active job under the same admission guard; no waiting queue."""

    def __init__(self, application, jobs):
        if application.jobs is not jobs:
            raise StandError("INVALID_REQUEST")
        self.application, self.jobs = application, jobs

    def _deadline(self, check_id):
        reason = self.jobs.deadline_reason()
        if reason is None:
            return False
        if self.jobs.active is not None:
            self.jobs.stop(reason)
        self.application.worker_failed(check_id, reason)
        return True

    def tick(self):
        jobs, app = self.jobs, self.application
        with jobs.guard:
            check_id = jobs.active
            if check_id is None:
                return
            # Resource/deadline decisions take precedence over buffered success.
            reason = jobs.poll()
            record = app.get(check_id)
            if record["state"] not in ("QUEUED", "RUNNING"):
                app.sync_cleanup(check_id)
                return
            if reason in ("TIMEOUT", "RESOURCE_STOP") or jobs.reason in (
                "TIMEOUT",
                "RESOURCE_STOP",
            ):
                app.worker_failed(check_id, jobs.reason)
                return
            if reason == "CLEANUP_UNCONFIRMED" and jobs.reason is None:
                jobs.stop("TECHNICAL_ERROR")
                app.worker_failed(check_id, "TECHNICAL_ERROR")
                return
            try:
                events = jobs.driver.take_events(check_id)
                if type(events) is not tuple or len(events) > 8:
                    raise StandError("INVALID_OUTPUT")
                if self._deadline(check_id):
                    return
                terminal = False
                for event in events:
                    if (
                        not isinstance(event, WorkerEvent)
                        or event.check_id != check_id
                        or terminal
                        or event.kind not in ("STAGE", "RESULT", "ERROR")
                    ):
                        raise StandError("INVALID_OUTPUT")
                    terminal = event.kind in ("RESULT", "ERROR")
                for event in events:
                    if self._deadline(check_id):
                        return
                    if event.kind == "STAGE":
                        app.worker_stage(check_id, event.value)
                        continue
                    if jobs.active is not None:
                        jobs.stop("COMPLETED" if event.kind == "RESULT" else "TECHNICAL_ERROR")
                    if event.kind == "RESULT":
                        app.finish_calculation(check_id, event.value)
                    else:
                        outcome = event.value
                        if outcome not in (
                            "REGION_COUNT_LIMIT",
                            "RESOURCE_STOP",
                            "TIMEOUT",
                            "TECHNICAL_ERROR",
                        ):
                            outcome = "TECHNICAL_ERROR"
                        app.worker_failed(check_id, outcome)
                if not terminal and jobs.reason == "COMPLETED":
                    raise StandError("INVALID_OUTPUT")
            except Exception:  # noqa: BLE001 -- bad/failed transport must release only owned processes.
                if jobs.active is not None:
                    jobs.stop("TECHNICAL_ERROR")
                if app.get(check_id)["state"] in ("QUEUED", "RUNNING"):
                    app.worker_failed(check_id, "TECHNICAL_ERROR")
            app.sync_cleanup(check_id)


class StandWorkerLifecycle:
    """Explicit FastAPI lifespan: one bounded polling thread, no queued jobs."""

    def __init__(self, bridge, *, poll_seconds, startup_recovery=None):
        import math
        from threading import Event

        package = bridge.jobs.package
        if (
            package is None
            or type(poll_seconds) not in (int, float)
            or not math.isfinite(poll_seconds)
            or not 0 < poll_seconds <= package.observation_max_age_seconds / 2
        ):
            raise StandError("STAND_NOT_READY")
        self.bridge, self.poll_seconds = bridge, poll_seconds
        self.startup_recovery = startup_recovery
        if self.startup_recovery is None and callable(
            getattr(bridge.jobs.driver, "recovery_ready", None)
        ):
            self.startup_recovery = bridge.application.recover_after_restart
        if self.startup_recovery is not None and not callable(self.startup_recovery):
            raise StandError("STAND_NOT_READY")
        self.stopping, self.failed = Event(), Event()
        self.thread = None
        self.running = False

    def _shutdown_job(self):
        jobs, app = self.bridge.jobs, self.bridge.application
        with jobs.guard:
            check_id = jobs.active
            if check_id is None:
                return
            jobs.stop("TECHNICAL_ERROR")
            if app.get(check_id)["state"] in ("QUEUED", "RUNNING"):
                app.worker_failed(check_id, "TECHNICAL_ERROR")
            app.sync_cleanup(check_id)

    def _run(self):
        try:
            while not self.stopping.wait(self.poll_seconds):
                self.bridge.tick()
        except Exception:  # noqa: BLE001 -- a dead pump can never leave admission ready.
            self.bridge.jobs.available = False
            try:
                self._shutdown_job()
            finally:
                self.failed.set()
        finally:
            self.running = False

    def start(self):
        from threading import Thread

        if self.thread is not None:
            raise StandError("BUSY")
        jobs = self.bridge.jobs
        jobs.available = False
        open_driver = getattr(jobs.driver, "open", None)
        if open_driver is not None:
            open_driver()
        try:
            if self.startup_recovery is not None:
                self.startup_recovery()
        except Exception as error:
            close_driver = getattr(jobs.driver, "close", None)
            if close_driver is not None:
                close_driver()
            if isinstance(error, StandError):
                raise
            raise StandError("STORAGE_ERROR") from None
        self.running = True
        self.thread = Thread(target=self._run, name="stand-events", daemon=True)
        try:
            jobs.available = True
            self.thread.start()
        except Exception:
            jobs.available = False
            self.running = False
            self.thread = None
            self.close()
            raise

    def close(self):
        jobs = self.bridge.jobs
        jobs.available = False
        self.stopping.set()
        if self.thread is not None:
            self.thread.join(timeout=jobs.package.cleanup_reserve_seconds)
            if self.thread.is_alive():
                raise StandError("CLEANUP_UNCONFIRMED")
        self._shutdown_job()
        close_driver = getattr(jobs.driver, "close", None)
        if close_driver is not None:
            close_driver()

    def lifespan(self, app):
        from contextlib import asynccontextmanager

        from starlette.concurrency import run_in_threadpool

        @asynccontextmanager
        async def manage():
            await run_in_threadpool(self.start)
            try:
                yield
            finally:
                await run_in_threadpool(self.close)

        return manage()


class StandEventReader:
    """Bounded private JSON snapshot transport; cumulative prefix is immutable.

    RESULT values are references/plain JSON decoded by the explicit composition
    binding. Never unpickle child bytes. Byte limits apply before allocation.
    """

    def __init__(self, path_for_owner, *, max_bytes, decode_result):
        if (
            type(max_bytes) is not int
            or max_bytes <= 0
            or not callable(path_for_owner)
            or not callable(decode_result)
        ):
            raise StandError("STAND_NOT_READY")
        self.path_for_owner, self.max_bytes = path_for_owner, max_bytes
        self.decode_result = decode_result
        self.owner, self.seen = None, []

    def __call__(self, owner, child):
        if owner != self.owner:
            self.owner, self.seen = owner, []
        path = self.path_for_owner(owner)
        try:
            path.lstat()
        except FileNotFoundError:
            if self.seen:
                raise StandError("INVALID_OUTPUT") from None
            return ()
        try:
            value = read_private_snapshot(path, max_bytes=self.max_bytes)
            if (
                value["check_id"] != owner.run_ref
                or value["owner_token"] != owner.owner_token
                or type(value["epoch"]) is not int
                or value["epoch"] != owner.epoch
                or type(value["pid"]) is not int
                or value["pid"] != child.pid
            ):
                raise ValueError()
            events = value["events"]
            if (
                type(events) is not list
                or len(events) > 8
                or events[: len(self.seen)] != self.seen
                or any(
                    type(e) is not dict
                    or set(e) != {"kind", "value"}
                    or e["kind"] not in ("STAGE", "RESULT", "ERROR")
                    for e in events
                )
            ):
                raise ValueError()
            fresh = events[len(self.seen) :]
            result = tuple(
                WorkerEvent(
                    owner.run_ref,
                    e["kind"],
                    self.decode_result(e["value"]) if e["kind"] == "RESULT" else e["value"],
                )
                for e in fresh
            )
            self.seen = events
            return result
        except Exception:  # noqa: BLE001 -- malformed private transport cannot leak details or authorize output.
            raise StandError("INVALID_OUTPUT") from None


def read_private_snapshot(path, *, max_bytes, expected_sha=None):
    import os
    import stat

    from .replenishment_cli import _json

    if type(max_bytes) is not int or max_bytes <= 0:
        raise ValueError("Invalid byte limit")
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parent = os.fstat(directory)
        if parent.st_uid != os.getuid() or stat.S_IMODE(parent.st_mode) != 0o700:
            raise ValueError()
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink not in (0, 1)
                or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600
                or info.st_size > max_bytes
            ):
                raise ValueError()
            raw = stream.read(info.st_size + 1)
            if len(raw) != info.st_size:
                raise ValueError()
            if expected_sha is not None:
                import hashlib

                if hashlib.sha256(raw).hexdigest() != expected_sha:
                    raise ValueError("Pinned file changed")
            return _json(raw)
    finally:
        os.close(directory)


def run_stand_worker(
    owner, command, calculate, exchange, event_path, runtime, *, lease_fd, end_at=None
):
    """Run only in the owned session, with inherited lease and an independent guard."""
    import json
    import os
    import select
    import stat
    import subprocess
    import sys
    from pathlib import Path
    from time import monotonic

    from product_search.search.replenishment_contracts import Ownership

    from .nail_build_composition import publish_private_json
    from .nail_runtime import validate_runtime_root
    from .stand_runtime import VerifiedRuntime

    if (
        not isinstance(runtime, VerifiedRuntime)
        or not isinstance(owner, Ownership)
        or type(lease_fd) is not int
        or lease_fd < 0
        or os.getpgrp() != os.getpid()
        or os.getppid() <= 1
        or not callable(calculate)
        or exchange.runtime != runtime
        or exchange.check_id != owner.run_ref
    ):
        raise StandError("STAND_NOT_READY")
    from .stand_jobs import _finite

    now = monotonic()
    if (
        not _finite(end_at)
        or not now
        < end_at
        <= now + runtime.package.overall_seconds - runtime.package.cleanup_reserve_seconds
    ):
        raise StandError("STAND_NOT_READY")
    root = validate_runtime_root(event_path.parent)
    info = os.fstat(lease_fd)
    lease = os.stat(root / "mode.lock", follow_symlinks=False)
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or stat.S_IMODE(info.st_mode) != 0o600
        or info.st_nlink != 1
        or (info.st_dev, info.st_ino) != (lease.st_dev, lease.st_ino)
    ):
        raise StandError("STAND_NOT_READY")
    read_fd, write_fd = os.pipe()
    guardian = pulse = None
    try:
        entry = Path(__file__).resolve().parents[3] / "scripts/run_stand_guard.py"
        package = runtime.package
        guardian = subprocess.Popen(
            (
                sys.executable,
                "-I",
                "-B",
                str(entry),
                str(os.getpid()),
                str(os.getppid()),
                str(end_at),
                str(package.stop_grace_seconds),
                str(min(package.observation_max_age_seconds / 2, package.stop_grace_seconds)),
                str(read_fd),
            ),
            pass_fds=(lease_fd, read_fd),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            shell=False,
        )
        os.close(read_fd)
        read_fd = -1
        ready = select.select([guardian.stdout], [], [], package.cleanup_reserve_seconds)[0]
        if not ready or os.read(guardian.stdout.fileno(), 32) != b"READY\n":
            raise StandError("STAND_NOT_READY")
        guardian.stdout.close()
        from .stand_observation import StandMpsPulse

        pulse = StandMpsPulse(
            root / (owner.owner_token + "-telemetry.json"),
            owner,
            runtime,
            permit=getattr(calculate, "permit", lambda: False),
            sdk=lambda: sys.modules.get("torch"),
            poll_seconds=min(package.observation_max_age_seconds / 2, package.stop_grace_seconds),
        )
        pulse.start()
        events = []

        def emit(event):
            if guardian.poll() is not None or pulse.failed.is_set():
                raise StandError("RESOURCE_STOP")
            events.append({"kind": event.kind, "value": event.value})
            value = {
                "check_id": owner.run_ref,
                "owner_token": owner.owner_token,
                "epoch": owner.epoch,
                "pid": os.getpid(),
                "events": events,
            }
            if len(events) > 8 or len(json.dumps(value).encode()) > package.max_wire_bytes:
                raise StandError("RESOURCE_STOP")
            publish_private_json(event_path, value)

        def encoded(report):
            return exchange.publish(calculate(command, report))

        run_initial(owner.run_ref, encoded, emit)
    finally:
        try:
            if pulse is not None:
                pulse.close()
        finally:
            if read_fd >= 0:
                os.close(read_fd)
            os.close(write_fd)  # EOF asks the guard to terminate only this owned group.
