"""Private local transactional file adapter; never deserializes executable objects."""

import base64
import fcntl
import json
import os
import time
from pathlib import Path

from product_search.lens import Lens

from .lens_images import validate_photo


def encode(value):
    if isinstance(value, dict):
        return {"dict": [[encode(k), encode(v)] for k, v in value.items()]}
    if isinstance(value, tuple):
        return {"tuple": [encode(v) for v in value]}
    if isinstance(value, bytes):
        return {"bytes": base64.b64encode(value).decode()}
    if isinstance(value, list):
        return [encode(v) for v in value]
    return value


def decode(value):
    if isinstance(value, list):
        return [decode(v) for v in value]
    if isinstance(value, dict):
        if "dict" in value:
            return {decode(k): decode(v) for k, v in value["dict"]}
        if "tuple" in value:
            return tuple(decode(v) for v in value["tuple"])
        if "bytes" in value:
            return base64.b64decode(value["bytes"], validate=True)
        raise ValueError("INVALID_STATE")
    return value


class LensFileApplication:
    synthetic = False
    _delegated = frozenset(
        name for name in dir(Lens) if not name.startswith("_") or name == "_user"
    )

    # ponytail: single-file/global lock; replace with transactional storage for multi-host service.
    def __init__(self, path, *, catalog, clock=time.time):
        self.path = Path(path)
        self.catalog = catalog
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._service = Lens(catalog=catalog, clock=clock, photo_validator=validate_photo)

    @property
    def store(self):
        return self._service.store

    @property
    def available(self):
        return self._service.available

    def __getattr__(self, name):
        if name not in self._delegated:
            raise AttributeError(name)

        def execute(*args, **kwargs):
            lock = os.open(str(self.path) + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
                state = decode(json.loads(self.path.read_text())) if self.path.exists() else None
                self._service = Lens(
                    catalog=self.catalog,
                    clock=self.clock,
                    store=state,
                    photo_validator=validate_photo,
                )
                try:
                    result = getattr(self._service, name)(*args, **kwargs)
                finally:
                    tmp = self.path.with_suffix(".tmp")
                    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd, "w") as stream:
                        json.dump(encode(self._service.store), stream)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(tmp, self.path)
                return result
            finally:
                os.close(lock)

        return execute


class LensTransactionalApplication:
    """Application facade over a serializable state transaction port, not a YDB SDK."""

    synthetic = False
    _delegated = LensFileApplication._delegated

    def __init__(self, transactions, *, catalog, clock=time.time):
        self.transactions = transactions
        self.catalog = catalog
        self.clock = clock
        self._snapshot = {}

    @property
    def store(self):
        return self._snapshot

    @property
    def available(self):
        return {"smart", "fragment", "nails"}

    def __getattr__(self, name):
        if name not in self._delegated:
            raise AttributeError(name)

        def execute(*args, **kwargs):
            def action(values):
                service = Lens(
                    catalog=self.catalog,
                    clock=self.clock,
                    store=values.get("lens"),
                    photo_validator=validate_photo,
                )
                result = None
                error = None
                try:
                    result = getattr(service, name)(*args, **kwargs)
                except ValueError as exc:
                    error = exc
                values["lens"] = service.store
                return result, error, service.store

            result, error, state = self.transactions.execute(action)
            self._snapshot = state
            if error:
                raise error
            return result

        return execute
