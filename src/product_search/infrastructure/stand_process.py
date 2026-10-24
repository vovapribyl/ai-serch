"""Owned POSIX process adapter. Commands/telemetry/transport are explicit bindings.

Reuse the existing inherited mode lease and process registry; never adopt PIDs.
No models or processes are started by importing or constructing this adapter.
"""

import secrets
import time
from copy import deepcopy

from product_search.search.replenishment_contracts import Ownership
from product_search.search.stand_contracts import StandError

from .nail_runtime import validate_runtime_root
from .replenishment_supervisor import ModeLease, OwnedProcesses
from .stand_runtime import VerifiedRuntime


class StandProcessDriver:
    def __init__(
        self,
        root,
        runtime,
        *,
        command,
        validate_argv,
        observe,
        events,
        clock=time.monotonic,
        admitted=None,
        ready=None,
    ):
        if not isinstance(runtime, VerifiedRuntime):
            raise StandError("STAND_NOT_READY")
        if not all(callable(v) for v in (command, validate_argv, observe, events, clock)):
            raise StandError("STAND_NOT_READY")
        self.root, self.runtime = root, runtime
        self.command, self.validate_argv = command, validate_argv
        self.sample, self.events, self.clock = observe, events, clock
        self.admitted, self.ready = admitted or (lambda: True), ready
        self.lease = self.registry = self.child = self.owner = self.check_id = None
        self.stopped = True
        self.awaiting_lease = False
        self.epoch = 0

    def open(self):
        if self.lease is not None:
            raise StandError("BUSY")
        self.root = validate_runtime_root(self.root)
        self.lease = ModeLease(self.root)

    def _has_lease(self):
        return self.lease is not None and self.lease.fd >= 0

    def is_ready(self):
        try:
            return self._has_lease() and self.admitted() is True
        except Exception:  # noqa: BLE001 -- authorization failure closes admission, not ownership.
            return False

    def recovery_ready(self):
        return self.is_ready() and self.check_id is None and self.stopped

    def start(self, check_id, command):
        if not self.is_ready():
            raise StandError("STAND_NOT_READY")
        if not self.stopped:
            raise StandError("BUSY")
        if type(check_id) is not str or not check_id:
            raise StandError("INVALID_REQUEST")
        self.epoch += 1
        self.check_id = check_id
        self.owner = Ownership(check_id, secrets.token_hex(32), self.epoch)
        self.registry = OwnedProcesses(
            self.lease, validate_argv=self.validate_argv, max_children=1, clock=self.clock
        )
        self.child = None
        self.stopped = False
        end_at = self.clock() + self.runtime.package.overall_seconds
        argv = self.command(self.owner, deepcopy(command), end_at, self.lease.fd)
        self.child = self.registry.launch(argv, self.owner, end_at)
        if self.ready is not None:
            self.ready(self.owner, self.child, end_at)

    def owns(self, check_id):
        return (
            check_id == self.check_id
            and self.child is not None
            and self.owner is not None
            and (self._has_lease() or self.awaiting_lease)
        )

    def observe(self, check_id):
        if not self.owns(check_id):
            raise StandError("CLEANUP_UNCONFIRMED")
        if self.admitted() is not True:
            raise StandError("RESOURCE_STOP")
        observation = dict(self.sample(self.owner, self.child))
        observation["done"] = self.child.poll() is not None
        return observation

    def take_events(self, check_id):
        if not self.owns(check_id):
            raise StandError("CLEANUP_UNCONFIRMED")
        return self.events(self.owner, self.child)

    def stop(self, check_id, grace, kill):
        if not self.owns(check_id):
            return False
        if self.stopped:
            return True
        if not self.awaiting_lease:
            end_at = self.clock() + grace + kill
            if not self.registry.stop(end_at, grace, kill):
                return False
            # Close our reference without LOCK_UN. A descendant may have escaped
            # the original PGID and still retain the inherited open description.
            self.lease.close()
            self.awaiting_lease = True
        try:
            self.lease = ModeLease(self.root)
        except ValueError:
            return False
        self.awaiting_lease = False
        self.stopped = True
        return True

    def close(self):
        if not self.stopped:
            raise StandError("CLEANUP_UNCONFIRMED")
        if self.lease is not None:
            self.lease.close()
            self.lease = None
