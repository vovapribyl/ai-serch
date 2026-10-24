"""Explicit opt-in, short subprocess probes without SDK, corpus or production DB."""

import os
import sys
import time
from pathlib import Path

import pytest

from product_search.infrastructure.stand_jobs import StandJobs
from product_search.infrastructure.stand_process import StandProcessDriver
from product_search.search.stand_contracts import StandError
from tests.test_stand_api import setup as http_setup
from tests.test_stand_jobs import package, verified

__all__ = ["http_setup", "package"]
pytestmark = pytest.mark.skipif(
    os.environ.get("STAND_ALLOW_PROCESS_TESTS") != "1",
    reason="requires approved bounded fake-process probes",
)


@pytest.fixture
def driver(tmp_path, package):
    root = tmp_path / "runtime"
    root.mkdir(mode=0o700)
    expected = (sys.executable, "-I", "-B", "-c", "import time; time.sleep(2)")
    d = StandProcessDriver(
        root,
        verified(package),
        command=lambda owner, command, end_at, fd: expected,
        validate_argv=lambda argv: argv == expected,
        observe=lambda owner, child: {"timestamp": time.monotonic(), "rss": 0, "mps": 0},
        events=lambda owner, child: (),
    )
    d.open()
    try:
        yield d
    finally:
        if d.is_ready() and d.check_id is not None:
            assert d.stop(d.check_id, 1, 1), "owned process cleanup not confirmed"
        d.close()


def test_process_session_and_inherited_lease_block_second_owner(driver):
    driver.start("first", {})
    assert os.getpgid(driver.child.pid) == driver.child.pid
    assert driver.owns("first") is True and driver.owns("other") is False
    from product_search.infrastructure.replenishment_supervisor import ModeLease

    with pytest.raises(ValueError, match="BUSY"):
        ModeLease(driver.root)
    assert driver.stop("first", 1, 1) is True
    driver.close()
    with ModeLease(driver.root):
        pass


def test_driver_rejects_invalid_runtime_before_os_io(tmp_path):
    with pytest.raises(StandError, match="STAND_NOT_READY"):
        StandProcessDriver(
            tmp_path / "absent", None, command=None, validate_argv=None, observe=None, events=None
        )


def test_unknown_id_is_never_stopped_or_observed(driver):
    driver.start("first", {})
    assert driver.stop("foreign", 1, 1) is False
    with pytest.raises(StandError):
        driver.observe("foreign")
    assert driver.child.poll() is None


def test_natural_exit_and_cleanup_preserve_event_transport(driver):
    driver.start("first", {})
    driver.child.wait(timeout=4)
    assert driver.observe("first")["done"] is True
    assert driver.stop("first", 1, 1) is True
    assert driver.take_events("first") == ()


def test_jobs_timeout_reaps_owned_process(driver, package):
    now = [0]
    jobs = StandJobs(driver, lambda: now[0], verified(package))
    jobs.submit("first", {})
    child = driver.child
    now[0] = 101
    assert jobs.poll() == "TIMEOUT"
    assert child.poll() is not None and jobs.active is None


def test_parent_loss_keeps_inherited_lease_until_child_exits(tmp_path):
    root = tmp_path / "runtime"
    root.mkdir(mode=0o700)
    marker = tmp_path / "ready"
    # This helper dies naturally; its isolated child inherits the owned lease.
    code = (
        "import os,subprocess,sys; from pathlib import Path; "
        "from product_search.infrastructure.replenishment_supervisor import ModeLease; "
        "lease=ModeLease(sys.argv[1]); "
        "child=subprocess.Popen((sys.executable,'-I','-B','-c',"
        '"import time; time.sleep(1)"),pass_fds=(lease.fd,),start_new_session=True,'
        "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); "
        "Path(sys.argv[2]).write_text(str(child.pid))"
    )
    import subprocess

    subprocess.run(
        (sys.executable, "-B", "-c", code, str(root), str(marker)), timeout=4, check=True
    )
    from product_search.infrastructure.replenishment_supervisor import ModeLease

    with pytest.raises(ValueError, match="BUSY"):
        ModeLease(root)
    deadline = time.monotonic() + 4
    while True:
        try:
            lease = ModeLease(root)
            lease.close()
            break
        except ValueError:
            assert time.monotonic() < deadline
            time.sleep(0.02)


def test_real_process_events_reach_http_without_manual_tick(tmp_path, package):
    from fastapi.testclient import TestClient

    from product_search.infrastructure.stand_worker import (
        StandEventReader,
        StandWorkerBridge,
        StandWorkerLifecycle,
    )
    from product_search.search.stand_application import StandApplication
    from product_search.web.stand_api import create_stand_app
    from tests.test_stand_application import History

    root = tmp_path / "runtime"
    root.mkdir(mode=0o700)
    script = root / "worker.py"
    script.write_text(
        "import json,os,sys; p=sys.argv[1]; "
        "v={'check_id':sys.argv[2],'owner_token':sys.argv[3],'epoch':int(sys.argv[4]),"
        "'pid':os.getpid(),'events':[{'kind':'STAGE','value':'LOCALIZATION'},"
        "{'kind':'ERROR','value':'REGION_COUNT_LIMIT'}]}; "
        "fd=os.open(p+'.tmp',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); "
        "os.write(fd,json.dumps(v).encode());os.close(fd);os.replace(p+'.tmp',p)"
    )

    def command(owner, data, end_at, fd):
        return (
            sys.executable,
            "-I",
            "-B",
            str(script),
            str(root / (owner.owner_token + ".json")),
            owner.run_ref,
            owner.owner_token,
            str(owner.epoch),
        )

    reader = StandEventReader(
        lambda owner: root / (owner.owner_token + ".json"),
        max_bytes=1024,
        decode_result=lambda value: value,
    )
    d = StandProcessDriver(
        root,
        verified(package),
        command=command,
        validate_argv=lambda argv: argv[:4] == (sys.executable, "-I", "-B", str(script)),
        observe=lambda owner, child: {"timestamp": time.monotonic(), "rss": 0, "mps": 0},
        events=reader,
    )
    jobs = StandJobs(d, time.monotonic, verified(package))
    app = StandApplication(
        History(),
        jobs,
        lambda: "first",
        lambda: "2026-10-22T10:00:00Z",
        {
            "catalog_ready": True,
            "models_ready": True,
            "storage_ready": True,
            "corpus_version": "synthetic",
            "processing_id": "synthetic",
            "catalog_photo_ids": ("1",),
        },
    )
    lifecycle = StandWorkerLifecycle(StandWorkerBridge(app, jobs), poll_seconds=0.01)
    with TestClient(create_stand_app(app, lambda: True, worker_lifecycle=lifecycle)) as client:
        app.accept_initial("key", "synthetic", "a" * 64)
        deadline = time.monotonic() + 4
        while app.get("first")["state"] in ("QUEUED", "RUNNING"):
            assert time.monotonic() < deadline
            time.sleep(0.01)
        # The minimal context is intentionally not a complete public processing snapshot.
        record = app.get("first")
        assert record["stage"] == "LOCALIZATION" and record["outcome"] == "REGION_COUNT_LIMIT", (
            record["state"],
            record["outcome"],
            jobs.reason,
            d.child.poll() if d.child else None,
            len(list(root.glob("*.json"))),
        )
        # Terminal calculation state and physical cleanup are independent.
        while app.get("first")["cleanup_status"] != "CONFIRMED":
            assert time.monotonic() < deadline
            time.sleep(0.01)
        assert client.get("/api/status").status_code == 200
    assert d.child.poll() is not None and not d.is_ready()


def test_dead_leader_with_live_descendant_does_not_confirm_cleanup(driver):
    # The leader deliberately exits first. Never signal an unproven reused PGID.
    fd = driver.lease.fd
    code = (
        "import subprocess,sys; subprocess.Popen((sys.executable,'-I','-B','-c',"
        '"import time; time.sleep(0.7)"),pass_fds=(' + str(fd) + ",))"
    )
    argv = (sys.executable, "-I", "-B", "-c", code)
    driver.command = lambda *args: argv
    driver.validate_argv = lambda args: args == argv
    driver.start("first", {})
    driver.child.wait(timeout=4)
    assert driver.stop("first", 0.01, 0.01) is False
    deadline = time.monotonic() + 4
    while not driver.stop("first", 0.01, 0.01):
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_term_ignoring_owned_process_is_killed_within_supplied_bounds(driver):
    marker = driver.root / "ready"
    code = (
        "import signal,time; from pathlib import Path; "
        "signal.signal(signal.SIGTERM,signal.SIG_IGN); "
        "Path(" + repr(str(marker)) + ").touch(mode=0o600); time.sleep(2)"
    )
    argv = (sys.executable, "-I", "-B", "-c", code)
    driver.command = lambda *args: argv
    driver.validate_argv = lambda args: args == argv
    driver.start("first", {})
    deadline = time.monotonic() + 4
    while not marker.exists():
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert driver.stop("first", 0.05, 1) is True
    assert driver.child.returncode == -9


def test_new_session_descendant_keeps_cleanup_unconfirmed(driver):
    code = (
        "import os,time\npid=os.fork()\nif pid==0:\n os.setsid()\n time.sleep(0.8)\n os._exit(0)\n"
    )
    argv = (sys.executable, "-I", "-B", "-c", code)
    driver.command = lambda *args: argv
    driver.validate_argv = lambda args: args == argv
    driver.start("first", {})
    driver.child.wait(timeout=4)
    assert driver.stop("first", 0.01, 0.01) is False
    deadline = time.monotonic() + 4
    while not driver.stop("first", 0.01, 0.01):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert driver.is_ready() is True


def test_model_binding_and_full_result_cross_owned_process_to_http(http_setup, tmp_path, package):
    from dataclasses import asdict, replace

    from fastapi.testclient import TestClient

    from product_search.infrastructure.nail_build_composition import publish_private_json
    from product_search.infrastructure.stand_exchange import StandCalculationExchange
    from product_search.infrastructure.stand_worker import (
        StandEventReader,
        StandWorkerBridge,
        StandWorkerLifecycle,
    )
    from product_search.web.stand_api import create_stand_app
    from tests.test_nail_native_bindings import MODELS
    from tests.test_stand_api import image_bytes, upload
    from tests.test_stand_views import Catalog

    _, app, files = http_setup
    app.context["catalog_photo_ids"] = ("1", "2")
    for row, model in zip(app.context["processing"]["models"], MODELS):
        row["revision"], row["manifest_digest"] = model.revision, model.manifest_sha256
    app.catalog = Catalog(2)
    root = tmp_path / "runtime"
    root.mkdir(mode=0o700)
    child_root = tmp_path / "child"
    child_root.mkdir(mode=0o700)
    script = root / "calculate.py"
    repo = Path(__file__).resolve().parents[1]
    import python_multipart

    parser_root = Path(python_multipart.__file__).resolve().parents[1]
    script.write_text(
        "import sys; from pathlib import Path; "
        + "sys.path[:0]="
        + repr([str(repo / "src"), str(repo), str(parser_root)])
        + "; "
        + "from product_search.infrastructure.stand_worker import read_private_snapshot,run_stand_worker; "
        "from product_search.infrastructure.stand_models import StandModelCalculator; "
        "from product_search.infrastructure.stand_exchange import StandCalculationExchange; "
        "from product_search.infrastructure.stand_artifacts import StandArtifacts; "
        "from product_search.infrastructure.stand_runtime import VerifiedRuntime; "
        "from product_search.search.replenishment_contracts import ExecutionPackage,Ownership; "
        "from tests.test_stand_models import binding; from tests.test_stand_calculation import setup; "
        "c=read_private_snapshot(Path(sys.argv[1]),max_bytes=1048576); "
        "sys.excepthook=lambda t,v,tb:Path(c['child_root'],'error.txt').write_text(t.__name__+':'+str(v)[:160]); "
        "r=VerifiedRuntime(ExecutionPackage(**c['package'])); o=Ownership(**c['owner']); "
        "b=binding.__wrapped__(Path(c['child_root']),setup.__wrapped__(),r.package); "
        "f=StandArtifacts(Path(c['artifact_root'])); b.config.update(runtime=r,artifacts=f); "
        "calc=StandModelCalculator(**b.config); "
        "e=StandCalculationExchange(f,r,check_id=o.run_ref,processing_id='profile',"
        "photo_sha=c['command']['photo_sha'],catalog_photo_ids=('1','2'),"
        "embedding_revisions=calc.profile.revisions); "
        "run_stand_worker(o,c['command'],calc,e,Path(c['event_path']),r,lease_fd=c['lease_fd'],end_at=c['end_at'])"
    )
    runtime = verified(replace(package, max_wire_bytes=1048576, max_vector_bytes=1048576))
    exchanges = {}

    def command(owner, data, end_at, fd):
        exchanges[owner.run_ref] = StandCalculationExchange(
            files,
            runtime,
            check_id=owner.run_ref,
            processing_id="profile",
            photo_sha=data["photo_sha"],
            catalog_photo_ids=("1", "2"),
            embedding_revisions=tuple((m.model_key, m.revision) for m in MODELS),
        )
        control = root / (owner.owner_token + "-control.json")
        publish_private_json(
            control,
            {
                "owner": asdict(owner),
                "command": data,
                "package": asdict(runtime.package),
                "lease_fd": fd,
                "end_at": end_at - runtime.package.cleanup_reserve_seconds,
                "artifact_root": str(files.root),
                "child_root": str(child_root),
                "event_path": str(root / (owner.owner_token + "-events.json")),
            },
        )
        return (sys.executable, "-I", "-B", str(script), str(control))

    reader = StandEventReader(
        lambda owner: root / (owner.owner_token + "-events.json"),
        max_bytes=1048576,
        decode_result=lambda ref: exchanges["first"].read(ref),
    )
    driver = StandProcessDriver(
        root,
        runtime,
        command=command,
        validate_argv=lambda a: a[:4] == (sys.executable, "-I", "-B", str(script)),
        observe=lambda owner, child: {"timestamp": time.monotonic(), "rss": 1, "mps": 0},
        events=reader,
    )
    jobs = StandJobs(driver, time.monotonic, runtime)
    app.jobs = jobs
    lifecycle = StandWorkerLifecycle(StandWorkerBridge(app, jobs), poll_seconds=0.01)
    with TestClient(create_stand_app(app, lambda: True, worker_lifecycle=lifecycle)) as client:
        assert upload(client, data=image_bytes(size=(3, 2))).status_code == 202
        deadline = time.monotonic() + 6
        while app.get("first")["state"] in ("QUEUED", "RUNNING"):
            assert time.monotonic() < deadline
            time.sleep(0.01)
        record = app.get("first")
        error_path = child_root / "error.txt"
        assert record["state"] == "COMPLETED", (
            record.get("outcome"),
            record["stage"],
            driver.child.poll(),
            error_path.read_text() if error_path.exists() else "no child exception",
        )
        assert len(record["result"]) == 7
        assert client.get("/api/photo_check/first").json()["query"]["completeness"] == "COMPLETE"
    assert driver.child.poll() is not None


def test_independent_guard_stops_owned_group_at_absolute_deadline(driver):
    repo = Path(__file__).resolve().parents[1]
    guard = repo / "scripts/run_stand_guard.py"
    # The worker itself is blocked; its guard has an independent interpreter.
    code = (
        "import os,sys,time,subprocess; r,w=os.pipe(); "
        "g=subprocess.Popen((sys.executable,'-I','-B',sys.argv[1],str(os.getpid()),"
        "str(os.getppid()),str(time.monotonic()+0.2),'0.05','0.02',str(r)),"
        "pass_fds=(r,int(sys.argv[2])),stdout=subprocess.PIPE); "
        "os.close(r);assert g.stdout.readline()==b'READY\\n';time.sleep(3)"
    )
    argv = (sys.executable, "-I", "-B", "-c", code, str(guard), str(driver.lease.fd))
    driver.command = lambda *args: argv
    driver.validate_argv = lambda a: a == argv
    driver.start("first", {})
    driver.child.wait(timeout=3)
    assert driver.child.returncode in (-15, -9)
    deadline = time.monotonic() + 3
    while not driver.stop("first", 0.1, 0.1):
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_guard_releases_child_lease_after_controller_dies(tmp_path):
    import subprocess

    repo = Path(__file__).resolve().parents[1]
    root = tmp_path / "runtime"
    root.mkdir(mode=0o700)
    marker = root / "ready"
    guard = repo / "scripts/run_stand_guard.py"
    worker = (
        "import os,sys,time,subprocess; from pathlib import Path; r,w=os.pipe(); "
        "g=subprocess.Popen((sys.executable,'-I','-B',sys.argv[1],str(os.getpid()),"
        "str(os.getppid()),str(time.monotonic()+3),'0.02','0.02',str(r)),"
        "pass_fds=(r,int(sys.argv[2])),stdout=subprocess.PIPE); "
        "os.close(r);assert g.stdout.read(6)==bytes([82,69,65,68,89,10]); "
        "Path(sys.argv[3]).touch(mode=0o600);time.sleep(4)"
    )
    controller = root / "controller.py"
    controller.write_text(
        "import sys,subprocess,time; from pathlib import Path; "
        + "sys.path.insert(0,"
        + repr(str(repo / "src"))
        + "); "
        + "from product_search.infrastructure.replenishment_supervisor import ModeLease; "
        + "lease=ModeLease(sys.argv[1]); "
        + "child=subprocess.Popen((sys.executable,'-I','-B','-c',"
        + repr(worker)
        + ","
        + repr(str(guard))
        + ",str(lease.fd),"
        + repr(str(marker))
        + "),pass_fds=(lease.fd,),"
        + "start_new_session=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); "
        + "deadline=time.monotonic()+2\nwhile not Path("
        + repr(str(marker))
        + ").exists():\n"
        + " assert time.monotonic()<deadline\n time.sleep(.01)\n"
    )
    subprocess.run((sys.executable, "-I", "-B", str(controller), str(root)), timeout=3, check=True)
    from product_search.infrastructure.replenishment_supervisor import ModeLease

    deadline = time.monotonic() + 1.5
    while True:
        try:
            lease = ModeLease(root)
            lease.close()
            break
        except ValueError:
            assert time.monotonic() < deadline
            time.sleep(0.01)


def test_revoked_admission_does_not_forget_ownership_or_prevent_stop(driver, package):
    jobs = StandJobs(driver, time.monotonic, verified(package))
    jobs.submit("first", {})
    driver.admitted = lambda: False
    assert driver.is_ready() is False and driver.owns("first") is True
    assert jobs.poll() == "RESOURCE_STOP"
    assert jobs.active is None and driver.child.poll() is not None
