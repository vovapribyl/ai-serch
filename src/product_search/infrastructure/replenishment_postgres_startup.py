"""Bounded readiness evidence for one labelled disposable PostgreSQL; no container creation."""

import json
import math
import os
import re
import subprocess
import time
from pathlib import Path

import psycopg

from product_search.infrastructure.nail_build_composition import publish_private_json
from product_search.infrastructure.nail_runtime import validate_runtime_root

INSPECT = (
    '{"id":{{json .Id}},"image":{{json .Image}},'
    '"marker":{{json (index .Config.Labels "corpus-replenishment-probe")}},'
    '"running":{{json .State.Running}},"status":{{json .State.Status}},'
    '"exit_code":{{json .State.ExitCode}},"oom_killed":{{json .State.OOMKilled}},'
    '"error":{{json .State.Error}},"ports":{{json .NetworkSettings.Ports}}}'
)


class OwnedPostgresStartup:
    def __init__(
        self,
        config,
        *,
        container_id,
        marker,
        image,
        evidence_root,
        connect=psycopg.connect,
        run=subprocess.run,
        clock=time.monotonic,
        sleep=time.sleep,
    ):
        if (
            not re.fullmatch("[a-f0-9]{64}", container_id)
            or not re.fullmatch("[a-f0-9]{32}", marker)
            or not re.fullmatch("sha256:[a-f0-9]{64}", image)
            or config.get("host") != "127.0.0.1"
            or type(config.get("port")) is not int
            or not 1 <= config["port"] <= 65535
            or config.get("user") != config.get("dbname")
            or config.get("user") != "probe_" + marker[:12]
            or not isinstance(config.get("password"), str)
            or not config["password"]
        ):
            raise ValueError("Invalid owned PostgreSQL target")
        self.config = dict(config)
        self.cid, self.marker, self.image = container_id, marker, image
        self.root = validate_runtime_root(Path(evidence_root))
        self.connect, self.run, self.clock, self.sleep = connect, run, clock, sleep

    def _redact(self, text):
        for key in ("password", "user", "dbname"):
            text = text.replace(self.config[key], f"[{key.upper()}]")
        return re.sub(r"(?i)(password\s*=\s*)[^\s]+", r"\1[REDACTED]", text)

    def _write(self, name, value):
        # No env, connection configuration or raw inspect payload is ever published.
        def redact(item):
            if isinstance(item, str):
                return self._redact(item)
            if isinstance(item, dict):
                return {key: redact(child) for key, child in item.items()}
            if isinstance(item, list):
                return [redact(child) for child in item]
            return item

        value = redact(value)
        text = json.dumps(value, ensure_ascii=False)
        if len(text.encode()) > 128 * 1024:
            raise ValueError("Database evidence cap exceeded")
        publish_private_json(self.root / name, value)
        fd = os.open(self.root, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _docker(self, *args):
        return self.run(
            ["docker", "--context", "colima", *args],
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        )

    def _inspect(self):
        raw = self._docker("inspect", "--format", INSPECT, self.cid).stdout
        if len(raw) > 65536:
            raise ValueError("Database inspect cap exceeded")
        state = json.loads(raw)
        if (
            state.get("id") != self.cid
            or state.get("image") != self.image
            or state.get("marker") != self.marker
            or (
                state.get("running") is True
                and (state.get("ports") or {}).get("5432/tcp")
                != [{"HostIp": "127.0.0.1", "HostPort": str(self.config["port"])}]
            )
        ):
            raise RuntimeError("DB_TARGET_MISMATCH")
        return state

    def capture(self, phase):
        if phase not in {"startup", "before-cleanup"}:
            raise ValueError("Invalid capture phase")
        state = self._inspect()  # Verify identity before requesting logs.
        self._write("container-" + phase + ".json", state)
        logs = self._docker("logs", "--tail", "100", self.cid)
        tail = (
            self._redact(logs.stdout + "\n" + logs.stderr)
            .encode()[-65536:]
            .decode("utf-8", errors="ignore")
        )
        self._write(
            "postgres-" + phase + ".json", {"tail": tail, "max_lines": 100, "max_text_bytes": 65536}
        )
        return state

    def wait(self, *, seconds=15):
        if (
            type(seconds) not in (int, float)
            or not math.isfinite(seconds)
            or not 2 <= seconds <= 60
        ):
            raise ValueError("Invalid database readiness interval")
        started = self.clock()
        deadline = started + seconds
        report = {
            "status": "WAITING",
            "reason": None,
            "attempts": 0,
            "errors": [],
            "budget_seconds": seconds,
        }
        try:
            while self.clock() < deadline - 1:
                state = self._inspect()
                if state.get("running") is not True:
                    raise RuntimeError("DB_CONTAINER_EXITED")
                report["attempts"] += 1
                try:
                    remaining = deadline - self.clock()
                    if remaining < 1:
                        break
                    with self.connect(
                        **self.config,
                        connect_timeout=1,
                        options="-c statement_timeout=250 -c lock_timeout=250",
                    ) as connection:
                        identity = connection.execute(
                            "SELECT current_database(),current_user"
                        ).fetchone()
                        if identity != (self.config["dbname"], self.config["user"]):
                            raise RuntimeError("DB_TARGET_MISMATCH")
                        if connection.execute(
                            "SELECT count(*) FROM pg_tables WHERE schemaname='public'"
                        ).fetchone() != (0,):
                            raise RuntimeError("DB_NOT_EMPTY")
                    report["status"] = "READY"
                    return report
                except psycopg.OperationalError as error:
                    text = str(error)
                    state = getattr(error, "sqlstate", None)
                    category = "OPERATIONAL_ERROR"
                    if "connection refused" in text.lower():
                        category = "CONNECTION_REFUSED"
                    elif "server closed the connection unexpectedly" in text.lower():
                        category = "CONNECTION_DROPPED"
                    elif "timeout" in text.lower():
                        category = "CONNECTION_TIMEOUT"
                    if (
                        state and state.startswith("28")
                    ) or "password authentication failed" in text.lower():
                        category = "AUTHENTICATION_FAILED"
                    if state == "3D000":
                        category = "DATABASE_MISSING"
                    report["errors"].append(
                        {
                            "type": type(error).__name__,
                            "sqlstate": state,
                            "category": category,
                            "message": self._redact(text)[:1024],
                        }
                    )
                    report["errors"] = report["errors"][-32:]
                    if category == "AUTHENTICATION_FAILED":
                        raise RuntimeError("DB_AUTH_FAILED") from None
                    if category == "DATABASE_MISSING":
                        raise RuntimeError("DB_DATABASE_MISSING") from None
                    self.sleep(min(0.2, max(0, deadline - self.clock())))
            raise RuntimeError("DB_READINESS_FAILED")
        except Exception as error:  # noqa: BLE001 -- preserve safe reason, never connection secrets.
            report.update(
                status="FAILED",
                reason=str(error)
                if isinstance(error, RuntimeError) and str(error).startswith("DB_")
                else "DB_READINESS_OBSERVATION_FAILED",
            )
            raise RuntimeError(report["reason"]) from None
        finally:
            report["elapsed_seconds"] = max(0, self.clock() - started)
            try:
                self.capture("startup")
            except Exception as error:  # noqa: BLE001 -- retain primary failure if capture also fails.
                report["capture_error_type"] = type(error).__name__
                if report["status"] == "READY":
                    report.update(status="FAILED", reason="DB_READINESS_OBSERVATION_FAILED")
            self._write("db-readiness.json", report)
            if (
                report.get("capture_error_type")
                and report["reason"] == "DB_READINESS_OBSERVATION_FAILED"
            ):
                raise RuntimeError(report["reason"])
