"""Concrete Mac process/pressure/MPS observation; no SDK imports or implicit IO."""

import os
from time import monotonic

from product_search.search.replenishment_contracts import Ownership
from product_search.search.stand_contracts import StandError

from .nail_build_composition import publish_private_json
from .nail_runtime import validate_runtime_root
from .replenishment_runtime_binding import MacResourceObserver
from .stand_jobs import _finite
from .stand_runtime import VerifiedRuntime
from .stand_worker import read_private_snapshot


class StandMacObservation:
    def __init__(self, runtime, path_for_owner, *, command=None, clock=monotonic):
        if not isinstance(runtime, VerifiedRuntime) or not callable(path_for_owner):
            raise StandError("STAND_NOT_READY")
        self.runtime, self.path_for_owner = runtime, path_for_owner
        self.command, self.clock = command, clock
        self.owner = self.observer = self.last = None

    def __call__(self, owner, child):
        if not isinstance(owner, Ownership):
            raise StandError("RESOURCE_STOP")
        if owner != self.owner:
            self.owner, self.last = owner, None

            def read(path, **kwargs):
                return read_private_snapshot(path, max_bytes=self.runtime.package.max_wire_bytes)

            self.observer = MacResourceObserver(
                self.runtime.package,
                controller_pid=os.getpid(),
                owned_worker=lambda: (child.pid, self.path_for_owner(owner), owner.owner_token),
                command=self.command,
                clock=self.clock,
                read_telemetry=read,
            )
        # A reaped leader cannot supply fresh telemetry. Retain only an existing
        # timestamped sample; supervisor checks its age and still proves cleanup.
        if child.poll() is not None:
            if self.last is None:
                raise StandError("RESOURCE_STOP")
            return dict(self.last)
        observation = self.observer()
        sample = self.observer.last_sample
        if observation.status not in ("OK", "WARNING") or sample is None:
            raise StandError("RESOURCE_STOP")
        self.last = {
            "timestamp": observation.observed_at,
            "rss": sample["rss_bytes"],
            "mps": sample["mps_bytes"],
        }
        return dict(self.last)


def publish_mps_telemetry(path, owner, runtime, torch, *, clock=monotonic):
    """Called inside the explicitly admitted worker, with its already loaded SDK."""
    try:
        if not isinstance(runtime, VerifiedRuntime) or not isinstance(owner, Ownership):
            raise TypeError()
        validate_runtime_root(path.parent)
        if torch.backends.mps.is_available() is not True:
            raise ValueError()
        allocated, now = torch.mps.driver_allocated_memory(), clock()
        if (
            type(allocated) is not int
            or not 0 <= allocated <= runtime.package.mps_ceiling_bytes
            or not _finite(now)
        ):
            raise ValueError()
        value = {
            "pid": os.getpid(),
            "nonce": owner.owner_token,
            "observed_at": now,
            "mps_bytes": allocated,
        }
        import json

        if len(json.dumps(value).encode()) > runtime.package.max_wire_bytes:
            raise ValueError()
        publish_private_json(path, value)
        return value
    except Exception:  # noqa: BLE001 -- absent or invalid SDK telemetry never becomes zero usage.
        raise StandError("RESOURCE_STOP") from None


class StandMpsPulse:
    """Explicit worker heartbeat. No SDK is imported by this adapter."""

    def __init__(self, path, owner, runtime, *, permit, sdk, poll_seconds, clock=monotonic):
        from threading import Event

        if (
            not isinstance(runtime, VerifiedRuntime)
            or not isinstance(owner, Ownership)
            or not all(callable(v) for v in (permit, sdk, clock))
            or not _finite(poll_seconds)
            or not 0 < poll_seconds <= runtime.package.observation_max_age_seconds / 2
        ):
            raise StandError("STAND_NOT_READY")
        self.path, self.owner, self.runtime = path, owner, runtime
        self.permit, self.sdk, self.poll_seconds, self.clock = permit, sdk, poll_seconds, clock
        self.stopping, self.failed = Event(), Event()
        self.thread = None
        self.saw_sdk = False

    def _sample(self):
        if self.permit() is not True:
            raise StandError("RESOURCE_STOP")
        module = self.sdk()
        if module is not None:
            self.saw_sdk = True
            return publish_mps_telemetry(
                self.path, self.owner, self.runtime, module, clock=self.clock
            )
        if self.saw_sdk:
            raise StandError("RESOURCE_STOP")
        # Only the SDK-free bootstrap can report zero. A partially loaded module
        # is sampled normally and cannot keep refreshing a fabricated zero.
        now = self.clock()
        if not _finite(now):
            raise StandError("RESOURCE_STOP")
        validate_runtime_root(self.path.parent)
        value = {
            "pid": os.getpid(),
            "nonce": self.owner.owner_token,
            "observed_at": now,
            "mps_bytes": 0,
        }
        import json

        if len(json.dumps(value).encode()) > self.runtime.package.max_wire_bytes:
            raise StandError("RESOURCE_STOP")
        publish_private_json(self.path, value)
        return value

    def _run(self):
        while not self.stopping.wait(self.poll_seconds):
            try:
                self._sample()
            except Exception:  # noqa: BLE001 -- no stale zero refresh after a failed MPS probe.
                self.failed.set()
                return

    def start(self):
        from threading import Thread

        if self.thread is not None:
            raise StandError("BUSY")
        self._sample()
        self.thread = Thread(target=self._run, name="stand-mps", daemon=True)
        self.thread.start()

    def close(self):
        self.stopping.set()
        if self.thread is not None:
            self.thread.join(timeout=self.runtime.package.cleanup_reserve_seconds)
            if self.thread.is_alive():
                raise StandError("CLEANUP_UNCONFIRMED")
