import json
from types import SimpleNamespace

import psycopg
import pytest

from product_search.infrastructure.replenishment_postgres_startup import OwnedPostgresStartup


class Connection:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql):
        return SimpleNamespace(
            fetchone=lambda: (
                ("probe_" + "b" * 12, "probe_" + "b" * 12) if "current_database" in sql else (0,)
            )
        )


def startup(tmp_path, *, connect=None, running=True, marker="b" * 32):
    tmp_path.chmod(0o700)
    state = {
        "id": "a" * 64,
        "image": "sha256:" + "c" * 64,
        "marker": marker,
        "running": running,
        "status": "running" if running else "exited",
        "exit_code": 0 if running else 1,
        "oom_killed": False,
        "error": "",
        "ports": {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "5555"}]},
    }
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(state) if "inspect" in argv else "password-secret server log",
            stderr="",
        )

    now = [0.0]
    obj = OwnedPostgresStartup(
        {
            "host": "127.0.0.1",
            "port": 5555,
            "user": "probe_" + "b" * 12,
            "dbname": "probe_" + "b" * 12,
            "password": "password-secret",
        },
        container_id="a" * 64,
        marker="b" * 32,
        image="sha256:" + "c" * 64,
        evidence_root=tmp_path,
        connect=connect or (lambda **kw: Connection()),
        run=run,
        clock=lambda: now[0],
        sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
    )
    return obj, calls


def test_refused_connection_then_ready_persists_attempts_and_redacts(tmp_path):
    attempts = []

    def connect(**kwargs):
        attempts.append(kwargs)
        if len(attempts) == 1:
            raise psycopg.OperationalError("connection refused password-secret")
        return Connection()

    obj, _calls = startup(tmp_path, connect=connect)
    report = obj.wait(seconds=15)
    assert report["status"] == "READY" and report["attempts"] == 2
    assert report["errors"][0]["category"] == "CONNECTION_REFUSED"
    assert "password-secret" not in "".join(p.read_text() for p in tmp_path.iterdir())
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in tmp_path.iterdir())


def test_dead_container_stops_without_connecting(tmp_path):
    def connect(**kwargs):
        pytest.fail("must not connect to stopped container")

    obj, calls = startup(tmp_path, connect=connect, running=False)
    with pytest.raises(RuntimeError, match="DB_CONTAINER_EXITED"):
        obj.wait(seconds=15)
    report = json.loads((tmp_path / "db-readiness.json").read_text())
    assert report["reason"] == "DB_CONTAINER_EXITED"
    assert any("logs" in args for args in calls)


def test_permanent_auth_failure_does_not_retry(tmp_path):
    class Auth(psycopg.OperationalError):
        sqlstate = "28P01"

    def connect(**kwargs):
        raise Auth("password authentication failed password-secret")

    obj, _ = startup(tmp_path, connect=connect)
    with pytest.raises(RuntimeError, match="DB_AUTH_FAILED"):
        obj.wait(seconds=15)
    report = json.loads((tmp_path / "db-readiness.json").read_text())
    assert report["attempts"] == 1 and report["errors"][0]["sqlstate"] == "28P01"


def test_timeout_retains_last_error_and_container_evidence(tmp_path):
    def connect(**kwargs):
        raise psycopg.OperationalError("connection refused")

    obj, _ = startup(tmp_path, connect=connect)
    with pytest.raises(RuntimeError, match="DB_READINESS_FAILED"):
        obj.wait(seconds=3)
    report = json.loads((tmp_path / "db-readiness.json").read_text())
    assert report["errors"][-1]["category"] == "CONNECTION_REFUSED"
    assert (tmp_path / "postgres-startup.json").exists()


def test_mismatched_container_never_connects_or_reads_logs(tmp_path):
    def connect(**kwargs):
        pytest.fail("foreign database")

    obj, calls = startup(tmp_path, connect=connect, marker="d" * 32)
    with pytest.raises(RuntimeError, match="DB_TARGET_MISMATCH"):
        obj.wait(seconds=15)
    assert not any("logs" in args for args in calls)


def test_capture_failure_cannot_be_reported_as_ready(tmp_path):
    obj, _ = startup(tmp_path)

    def unavailable(phase):
        raise OSError("private-message")

    obj.capture = unavailable
    with pytest.raises(RuntimeError, match="DB_READINESS_OBSERVATION_FAILED"):
        obj.wait(seconds=15)
    report = json.loads((tmp_path / "db-readiness.json").read_text())
    assert report["status"] == "FAILED" and report["capture_error_type"] == "OSError"
    assert "private-message" not in json.dumps(report)


def test_connection_auth_failure_without_sqlstate_is_permanent(tmp_path):
    def connect(**kwargs):
        raise psycopg.OperationalError("FATAL: password authentication failed for user")

    obj, _ = startup(tmp_path, connect=connect)
    with pytest.raises(RuntimeError, match="DB_AUTH_FAILED"):
        obj.wait(seconds=15)
    assert json.loads((tmp_path / "db-readiness.json").read_text())["attempts"] == 1


def test_redaction_handles_json_escaped_password(tmp_path):
    obj, _ = startup(tmp_path)
    secret = 'quoted"password\\with\nnewline'
    obj.config["password"] = secret
    obj._write("escaped.json", {"message": secret})
    saved = json.loads((tmp_path / "escaped.json").read_text())
    assert saved["message"] == "[PASSWORD]"
