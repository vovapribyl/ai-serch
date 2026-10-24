"""One owned job, no waiting queue. Driver owns OS details and physical cleanup."""

import math
from copy import deepcopy
from threading import RLock

from product_search.search.stand_contracts import StandError

from .stand_runtime import VerifiedRuntime


def _finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


class StandJobs:
    def __init__(self, driver, clock, package):
        self.driver, self.clock, self.runtime = driver, clock, package
        self.package = package.package if isinstance(package, VerifiedRuntime) else None
        self.available = True
        self.active = None
        self.cleanup_status = "NOT_REQUIRED"
        self.guard = RLock()
        self.started = None
        self.reason = None

    def is_ready(self):
        try:
            return (
                self.available
                and isinstance(self.runtime, VerifiedRuntime)
                and getattr(self.driver, "runtime", self.runtime) == self.runtime
                and _finite(self.clock())
                and getattr(self.driver, "is_ready", lambda: True)() is True
            )
        except Exception:  # noqa: BLE001 -- failed clock/runtime is not ready.
            return False

    def check_admission(self):
        with self.guard:
            if self.cleanup_status == "UNCONFIRMED":
                raise StandError("CLEANUP_UNCONFIRMED")
            if self.active is not None:
                raise StandError("BUSY")
            now = self.clock()
            if not _finite(now) or not self.is_ready():
                raise StandError("STAND_NOT_READY")
            return now

    def submit(self, check_id, command):
        with self.guard:
            now = self.check_admission()
            self.active, self.started, self.reason = check_id, now, None
            self.cleanup_status = "NOT_STARTED"
            try:
                self.driver.start(check_id, deepcopy(command))
            except Exception:  # noqa: BLE001 -- unknown port failures must close admission or redact storage details.
                self.cleanup_status = "UNCONFIRMED"
                raise StandError("CLEANUP_UNCONFIRMED") from None

    def _stop(self, reason):
        self.reason = reason
        self.cleanup_status = "IN_PROGRESS"
        try:
            owned = self.driver.owns(self.active) is True
            confirmed = (
                owned
                and self.driver.stop(
                    self.active, self.package.stop_grace_seconds, self.package.kill_wait_seconds
                )
                is True
            )
        except Exception:  # noqa: BLE001 -- unknown port failures must close admission or redact storage details.
            confirmed = False
        if not confirmed:
            self.cleanup_status = "UNCONFIRMED"
            return "CLEANUP_UNCONFIRMED"
        self.active = None
        self.cleanup_status = "CONFIRMED"
        return reason

    def poll(self):
        with self.guard:
            if self.active is None:
                return None
            if self.reason is not None:
                return self._stop(self.reason)
            try:
                if self.driver.owns(self.active) is not True:
                    self.cleanup_status = "UNCONFIRMED"
                    return "CLEANUP_UNCONFIRMED"
                now = self.clock()
                if not _finite(now) or now < self.started:
                    return self._stop("RESOURCE_STOP")
                if now - self.started >= (
                    self.package.overall_seconds - self.package.cleanup_reserve_seconds
                ):
                    return self._stop("TIMEOUT")
                obs = self.driver.observe(self.active)
                observed_now = self.clock()
                if not _finite(observed_now) or observed_now < now:
                    return self._stop("RESOURCE_STOP")
                now = observed_now
                if now - self.started >= (
                    self.package.overall_seconds - self.package.cleanup_reserve_seconds
                ):
                    return self._stop("TIMEOUT")
                timestamp, rss, mps = obs["timestamp"], obs["rss"], obs["mps"]
                if (
                    not all(_finite(v) for v in (timestamp, rss, mps))
                    or not 0 <= now - timestamp <= self.package.observation_max_age_seconds
                    or not 0 <= rss <= self.package.rss_ceiling_bytes
                    or not 0 <= mps <= self.package.mps_ceiling_bytes
                ):
                    return self._stop("RESOURCE_STOP")
                if obs.get("done") is True:
                    return self._stop("COMPLETED")
                return None
            except Exception:  # noqa: BLE001 -- unknown port failures must close admission or redact storage details.
                return self._stop("RESOURCE_STOP")

    def deadline_reason(self):
        now = self.clock()
        if not _finite(now) or not _finite(self.started) or now < self.started:
            return "RESOURCE_STOP"
        if (
            now - self.started
            >= self.package.overall_seconds - self.package.cleanup_reserve_seconds
        ):
            return "TIMEOUT"
        return None

    def stop(self, reason):
        """Stop only the admitted owned job; cleanup never follows from an event."""
        if reason not in (
            "COMPLETED",
            "TECHNICAL_ERROR",
            "REGION_COUNT_LIMIT",
            "TIMEOUT",
            "RESOURCE_STOP",
        ):
            raise StandError("INVALID_REQUEST")
        with self.guard:
            if self.active is None:
                raise StandError("INVALID_REQUEST")
            return self._stop(reason)

    def recover(self, check_id):
        with self.guard:
            if self.active not in (None, check_id):
                raise StandError("BUSY")
            self.active = check_id
            if self._stop("RESTART_INTERRUPTED") == "CLEANUP_UNCONFIRMED":
                raise StandError("CLEANUP_UNCONFIRMED")
