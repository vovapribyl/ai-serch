"""Explicit production wiring. No connections, models or workers at import time."""

import hashlib
import json
import os
import platform
import re
import stat
import sys
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url

from product_search.search.model_manifest import read_manifest, verify_manifest
from product_search.search.nail_contracts import DecodeProfile, LocalizationProfile, ModelIdentity
from product_search.search.stand_application import StandApplication, selection_value
from product_search.search.stand_contracts import StandError
from product_search.web.stand_api import create_stand_app

from .nail_build_composition import publish_private_json
from .stand_artifacts import StandArtifacts
from .stand_catalog import StandCatalog, load_catalog
from .stand_exchange import StandCalculationExchange
from .stand_jobs import StandJobs, _finite
from .stand_models import StandModelCalculator, StandVectorCalculator
from .stand_observation import StandMacObservation
from .stand_process import StandProcessDriver
from .stand_profile import CONTROL_LIMIT, canonical, load_stand_profile
from .stand_repository import StandHistory, metadata
from .stand_worker import (
    StandEventReader,
    StandWorkerBridge,
    StandWorkerLifecycle,
    read_private_snapshot,
    run_stand_worker,
)

REPOSITORY = Path(__file__).resolve().parents[3]
DEPENDENCY_LOCK_LIMIT = 1024 * 1024


def _source_bytes(path, sha, cap):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > cap:
            raise StandError("STAND_NOT_READY")
        raw = stream.read(info.st_size + 1)
        if len(raw) != info.st_size or hashlib.sha256(raw).hexdigest() != sha:
            raise StandError("STAND_NOT_READY")
        return raw


def verify_localization(profile, *, construct=False):
    from experiments.nail_localization.config import freeze_config
    from services.candidate_i.binding import CandidateIBinding
    from services.candidate_i.bootstrap import (
        CODE_FILES,
        GDINO_FILES,
        installed_inventory,
        installed_vcs,
    )

    doc = profile.documents["localization_runtime_ref"]
    manifest, files = doc["manifest"], {k: Path(v) for k, v in doc["files"].items()}
    runtime = profile.documents["runtime_environment_ref"]
    actual = {
        "python": platform.python_version(),
        "machine": platform.machine(),
        "device": "mps",
        "dtype": "float32",
        "operator_fallback": os.environ.get("PYTORCH_ENABLE_MPS_FALLBACK"),
    }
    if (
        set(manifest) != {"files", "packages", "vcs", "runtime"}
        or set(files) != set(manifest["files"])
        or sorted(installed_inventory()) != runtime["packages"]
        or installed_vcs() != runtime["vcs"]
        or {k: runtime[k] for k in actual} != actual
        or manifest["packages"] != runtime["packages"]
        or manifest["vcs"] != runtime["vcs"]
        or manifest["runtime"] != actual
    ):
        raise StandError("STAND_NOT_READY")
    fingerprint = hashlib.sha256(canonical(manifest)).hexdigest()
    if (
        fingerprint
        != profile.documents["processing_snapshot_ref"]["localization_profile"][
            "extractor_fingerprint"
        ]
    ):
        raise StandError("STAND_NOT_READY")
    gdino = files["model/gdino/config.json"].parent
    required = {"code/" + name: REPOSITORY / name for name in CODE_FILES}
    required.update({"model/gdino/" + name: gdino / name for name in GDINO_FILES})
    required["model/sam"] = files["model/sam"]
    if any(files.get(k) != v for k, v in required.items()):
        raise StandError("STAND_NOT_READY")
    data = {}
    for name, path in files.items():
        if not path.is_absolute():
            raise StandError("STAND_NOT_READY")
        entry = manifest["files"][name]
        if type(entry["size"]) is not int or entry["size"] < 0:
            raise StandError("STAND_NOT_READY")
        # Stream large weights with a pinned size, never deserialize them here.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size != entry["size"]:
                raise StandError("STAND_NOT_READY")
            digest = hashlib.sha256()
            remaining = info.st_size
            while remaining:
                chunk = stream.read(min(1048576, remaining))
                if not chunk:
                    raise StandError("STAND_NOT_READY")
                digest.update(chunk)
                remaining -= len(chunk)
            if stream.read(1) or digest.hexdigest() != entry["sha256"]:
                raise StandError("STAND_NOT_READY")
        if name in ("config", "lock", "runtime_profile"):
            cap = DEPENDENCY_LOCK_LIMIT if name == "lock" else CONTROL_LIMIT
            data[name] = _source_bytes(path, entry["sha256"], cap)
    config = freeze_config(json.loads(data["config"]), lock_bytes=data["lock"])
    limits = json.loads(data["runtime_profile"])
    package = profile.runtime.package
    if (
        config.data["python_version"] != platform.python_version()
        or any(
            name + "==" + version not in runtime["packages"]
            for name, version in config.data["dependencies"].items()
        )
        or limits["dtype"] != "float32"
        or limits["max_decoded_pixels"] > package.max_pixels
        or limits["max_region_count"] > package.max_regions
        or limits["max_response_bytes"] > package.max_wire_bytes
    ):
        raise StandError("STAND_NOT_READY")
    if construct:
        binding = CandidateIBinding(
            config=config,
            expected_extractor_fingerprint=fingerprint,
            gdino_snapshot_path=gdino,
            sam_checkpoint_path=files["model/sam"],
            gdino_allowed_files=GDINO_FILES,
        )
        return SimpleNamespace(localize=binding)
    return True


def verify_static_inputs(profile, *, models=True):
    inventory = profile.documents["code_inventory_ref"]
    required = {
        str(p.relative_to(REPOSITORY))
        for folder in (
            "src/product_search",
            "services/candidate_i",
            "experiments/nail_localization",
        )
        for p in (REPOSITORY / folder).rglob("*.py")
    }
    required.update(("scripts/run_stand_worker.py", "scripts/run_stand_guard.py"))
    if not required <= set(inventory):
        raise StandError("STAND_NOT_READY")
    for name, sha in inventory.items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".py":
            raise StandError("STAND_NOT_READY")
        _source_bytes(REPOSITORY / relative, sha, 4 * 1024 * 1024)
    if models:
        model_root = Path(profile.data["bindings"]["model_root"])
        for model in profile.data["models"]:
            folder = model_root / model["model_key"]
            manifest = read_manifest(folder)
            if manifest.sha256 != model["manifest_sha256"]:
                raise StandError("STAND_NOT_READY")
            verify_manifest(folder, manifest)
        verify_localization(profile)
    bindings = profile.data["bindings"]
    ref = bindings["corpus_manifest_ref"]
    frozen = load_catalog(ref["path"], ref["sha256"], ref["ledger_sha256"])
    return frozen


class CorpusImages:
    def __init__(self, root):
        self.root = Path(root)

    def read(self, ref):
        if type(ref) is not str or re.fullmatch("[A-Za-z0-9_-]{1,128}", ref) is None:
            raise StandError("ASSET_UNAVAILABLE")
        directory = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fd = os.open(ref, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                StandArtifacts._info(info)
                if info.st_size > 20971520:
                    raise StandError("ASSET_UNAVAILABLE")
                raw = stream.read(info.st_size + 1)
                if len(raw) != info.st_size:
                    raise StandError("ASSET_UNAVAILABLE")
                return raw
        finally:
            os.close(directory)


def _database_identity(engine, target):
    with engine.connect() as connection:
        if tuple(connection.execute(text("SELECT current_database(),current_user")).one()) != (
            target["database"],
            target["user"],
        ):
            raise StandError("STAND_NOT_READY")
        for table in metadata.tables.values():
            connection.execute(select(table).limit(0))
    return True


def _settings_target(settings, profile):
    target = profile.documents["database_target_ref"]
    url = make_url(settings.database_url)
    if (
        url.drivername != "postgresql+psycopg"
        or url.host != target["host"]
        or url.port != target["port"]
        or url.database != target["database"]
        or url.username != target["user"]
    ):
        raise StandError("STAND_NOT_READY")
    return target


def build_stand_application(settings):
    try:
        if settings.host != "127.0.0.1":
            raise ValueError()
        profile = load_stand_profile(
            Path(os.environ["MVP_STAND_PROFILE"]),
            os.environ["MVP_STAND_PROFILE_SHA256"],
            {
                "path": os.environ["MVP_STAND_AUTHORIZATION"],
                "sha256": os.environ["MVP_STAND_AUTHORIZATION_SHA256"],
            },
        )
        return compose_stand_application(settings, profile)
    except Exception:  # noqa: BLE001 -- startup never prints profile/SQL/authorization details.
        raise StandError("STAND_NOT_READY") from None


def compose_stand_application(settings, profile):
    target = _settings_target(settings, profile)
    frozen = verify_static_inputs(profile)
    data, docs = profile.data, profile.documents
    bindings, package = data["bindings"], profile.runtime.package
    corpus_ref = bindings["corpus_manifest_ref"]
    catalog = StandCatalog(
        corpus_ref["version"], frozen, CorpusImages(bindings["corpus_assets_root"])
    )
    processing = docs["processing_snapshot_ref"]
    photo_ids = tuple(p["photo_id"] for p in catalog.snapshot(corpus_ref["version"])["photos"])
    if not photo_ids:
        raise StandError("STAND_NOT_READY")
    artifacts = StandArtifacts(Path(bindings["stand_artifact_root"]))
    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": int(package.db_seconds),
            "options": f"-c statement_timeout={int(package.db_seconds * 1000)} -c lock_timeout={int(package.db_seconds * 1000)}",
        },
    )
    engine = engine.execution_options(schema_translate_map={None: target["schema"]})
    history = StandHistory(
        engine,
        artifacts=artifacts,
        bindings={
            "corpus": {
                "corpus_version": corpus_ref["version"],
                "manifest_ref": corpus_ref["path"],
                "digest": corpus_ref["sha256"],
                "profiles": {"catalog_photo_ids": list(photo_ids), "profile": dict(frozen.profile)},
            },
            "processing": {
                "id": processing["id"],
                "fingerprint": processing["fingerprint"],
                "profiles": {k: v for k, v in processing.items() if k not in ("id", "fingerprint")},
            },
        },
    )
    runtime_root = Path(bindings["shared_runtime_root"])
    path = lambda owner, suffix: runtime_root / (owner.owner_token + suffix)
    pending = {}

    def command(owner, request, end_at, fd):
        exchange = StandCalculationExchange(
            artifacts,
            profile.runtime,
            check_id=owner.run_ref,
            processing_id=processing["id"],
            photo_sha=request["photo_sha"],
            catalog_photo_ids=photo_ids,
            embedding_revisions=tuple((m["model_key"], m["revision"]) for m in data["models"]),
            selection=selection_value(request["selection"])
            if request["kind"] == "MASK_RECALCULATION"
            else None,
        )
        pending["exchange"] = exchange
        control = {
            "owner": {
                "run_ref": owner.run_ref,
                "owner_token": owner.owner_token,
                "epoch": owner.epoch,
            },
            "command": request,
            "lease_fd": fd,
            "end_at": end_at - package.cleanup_reserve_seconds,
            "profile_path": str(profile.path),
            "profile_sha256": profile.sha256,
            "authorization": json.loads(profile._authorization),
        }
        control_path = path(owner, "-control.json")
        publish_private_json(control_path, control)
        sha = hashlib.sha256(control_path.read_bytes()).hexdigest()
        argv = (
            sys.executable,
            "-I",
            "-B",
            str(REPOSITORY / "scripts/run_stand_worker.py"),
            str(control_path),
            sha,
        )
        pending["argv"] = argv
        return argv

    observer = StandMacObservation(profile.runtime, lambda owner: path(owner, "-telemetry.json"))

    def observe(owner, child):
        value = observer(owner, child)
        publish_private_json(
            path(owner, "-observation.json"),
            dict(value, owner_token=owner.owner_token, pid=child.pid),
        )
        return value

    def ready(owner, child, end_at):
        deadline = min(
            end_at - package.cleanup_reserve_seconds,
            time.monotonic() + package.observation_max_age_seconds,
        )
        while time.monotonic() < deadline and child.poll() is None and profile.authorized():
            telemetry = path(owner, "-telemetry.json")
            if telemetry.exists():
                observe(owner, child)
                return
            time.sleep(min(0.01, max(0, deadline - time.monotonic())))
        raise StandError("STAND_NOT_READY")

    reader = StandEventReader(
        lambda owner: path(owner, "-events.json"),
        max_bytes=package.max_wire_bytes,
        decode_result=lambda ref: pending["exchange"].read(ref),
    )
    driver = StandProcessDriver(
        runtime_root,
        profile.runtime,
        command=command,
        validate_argv=lambda argv: argv == pending.get("argv"),
        observe=observe,
        events=reader,
        admitted=profile.authorized,
        ready=ready,
    )
    jobs = StandJobs(driver, time.monotonic, profile.runtime)
    app = StandApplication(
        history,
        jobs,
        lambda: uuid4().hex,
        lambda: datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        {
            "corpus_version": corpus_ref["version"],
            "processing_id": processing["id"],
            "processing": processing,
            "catalog_photo_ids": photo_ids,
            "catalog_ready": True,
            "models_ready": True,
            "storage_ready": True,
            "recalculation_ready": "MASK_RECALCULATION" in docs["claims_ref"]["actions"],
        },
        artifacts=artifacts,
        catalog=catalog,
    )

    def startup():
        _database_identity(engine, target)
        app.recover_after_restart()

    lifecycle = StandWorkerLifecycle(
        StandWorkerBridge(app, jobs),
        poll_seconds=min(package.observation_max_age_seconds / 2, package.stop_grace_seconds),
        startup_recovery=startup,
    )

    @asynccontextmanager
    async def lifespan(api):
        try:
            async with lifecycle.lifespan(api):
                yield
        finally:
            engine.dispose()

    api = create_stand_app(
        app,
        lambda: _database_identity(engine, target),
        worker_lifecycle=SimpleNamespace(lifespan=lifespan),
    )
    api.state.stand, api.state.stand_profile = app, profile
    return api


def worker_main(control_path, control_sha):
    from product_search.search.replenishment_contracts import Ownership

    from .nail_runtime import FileLease

    control = read_private_snapshot(
        Path(control_path), max_bytes=CONTROL_LIMIT, expected_sha=control_sha
    )
    profile = load_stand_profile(
        Path(control["profile_path"]), control["profile_sha256"], control["authorization"]
    )
    owner = Ownership(**control["owner"])
    root = Path(profile.data["bindings"]["shared_runtime_root"])
    if Path(control_path).parent != root or not _finite(control["end_at"]):
        raise StandError("STAND_NOT_READY")
    processing = profile.documents["processing_snapshot_ref"]
    artifacts = StandArtifacts(Path(profile.data["bindings"]["stand_artifact_root"]))
    # Resolved from the verified catalog after guardian startup, before calculation.
    ids = ()

    class Deferred:
        permit = staticmethod(profile.authorized)

        def __call__(self, request, report):
            recalc = request.get("kind") == "MASK_RECALCULATION"
            if recalc and "MASK_RECALCULATION" not in profile.documents["claims_ref"]["actions"]:
                raise StandError("STAND_NOT_READY")
            frozen = verify_static_inputs(profile, models=not recalc)
            version = profile.data["bindings"]["corpus_manifest_ref"]["version"]
            catalog = StandCatalog(version, frozen, None)
            exchange.catalog_photo_ids = tuple(
                p["photo_id"] for p in catalog.snapshot(version)["photos"]
            )

            def observe():
                value = read_private_snapshot(
                    root / (owner.owner_token + "-observation.json"),
                    max_bytes=profile.runtime.package.max_wire_bytes,
                )
                if value["owner_token"] != owner.owner_token or value["pid"] != os.getpid():
                    raise StandError("RESOURCE_STOP")
                return value

            deadline = min(
                control["end_at"],
                time.monotonic() + profile.runtime.package.observation_max_age_seconds,
            )
            observation_path = root / (owner.owner_token + "-observation.json")
            while not observation_path.exists() and time.monotonic() < deadline:
                time.sleep(min(0.01, max(0, deadline - time.monotonic())))
            if recalc:
                return StandVectorCalculator(
                    runtime=profile.runtime,
                    artifacts=artifacts,
                    catalog=catalog,
                    corpus_version=version,
                    processing_id=processing["id"],
                    permit=profile.authorized,
                    observe=observe,
                )(request, report)
            self.device = FileLease(root, "device.lock")
            if not self.device.try_acquire():
                raise StandError("STAND_NOT_READY")
            # Keep this descriptor until process exit; no early LOCK_UN while SDK memory lives.
            localization = verify_localization(profile, construct=True)

            calculate = StandModelCalculator(
                runtime=profile.runtime,
                artifacts=artifacts,
                catalog=catalog,
                corpus_version=version,
                model_root=Path(profile.data["bindings"]["model_root"]),
                models=tuple(ModelIdentity(**m) for m in profile.data["models"]),
                decode_profile=DecodeProfile(**processing["decode_profile"]),
                localization_profile=LocalizationProfile(**processing["localization_profile"]),
                localization=localization,
                permit=profile.authorized,
                observe=observe,
            )
            return calculate(request, report)

    exchange = StandCalculationExchange(
        artifacts,
        profile.runtime,
        check_id=owner.run_ref,
        processing_id=processing["id"],
        photo_sha=control["command"]["photo_sha"],
        catalog_photo_ids=ids,
        embedding_revisions=tuple((m["model_key"], m["revision"]) for m in profile.data["models"]),
        selection=selection_value(control["command"]["selection"])
        if control["command"]["kind"] == "MASK_RECALCULATION"
        else None,
    )
    run_stand_worker(
        owner,
        control["command"],
        Deferred(),
        exchange,
        root / (owner.owner_token + "-events.json"),
        profile.runtime,
        lease_fd=control["lease_fd"],
        end_at=control["end_at"],
    )
