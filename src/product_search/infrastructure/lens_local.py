"""Pinned, one-shot local ML coordinator. Importing it never imports model SDKs."""

import hashlib
import itertools
import json
import math
import os
import signal
import stat
import subprocess
import threading
import time
from pathlib import Path
from secrets import token_hex


def digest(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        value = hashlib.file_digest(stream, "sha256").hexdigest()
        after = os.fstat(stream.fileno())
    if (before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
        after.st_ino,
        after.st_size,
        after.st_mtime_ns,
        after.st_ctime_ns,
    ):
        raise ValueError("PROFILE_CHANGED")
    return value


def load_profile(path, sha):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_uid != os.getuid()
            or stat.S_IMODE(before.st_mode) != 0o600
            or before.st_nlink != 1
            or before.st_size > 8388608
        ):
            raise ValueError("PROFILE_CHANGED")
        raw = stream.read(8388609)
        after = os.fstat(stream.fileno())
    if hashlib.sha256(raw).hexdigest() != sha or (
        before.st_ino,
        before.st_size,
        before.st_mtime_ns,
        before.st_ctime_ns,
    ) != (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
        raise ValueError("PROFILE_CHANGED")
    data = json.loads(raw)
    if data["schema"] != 1:
        raise ValueError("PROFILE_CHANGED")
    for ref in data["code"] + data["pins"]:
        if Path(ref["path"]).is_symlink() or digest(ref["path"]) != ref["sha256"]:
            raise ValueError("PROFILE_CHANGED")
    return data


def compact_box(size, masks):
    if not masks:
        return None
    masks = dict(masks)

    def distance(group):
        centres = [
            ((masks[n][0] + masks[n][2]) / 2, (masks[n][1] + masks[n][3]) / 2) for n in group
        ]
        return math.fsum(math.dist(a, b) for a, b in itertools.combinations(centres, 2))

    selected = min(itertools.combinations(sorted(masks), min(3, len(masks))), key=distance)
    boxes = [masks[n] for n in selected]
    left = min(b[0] for b in boxes)
    top = min(b[1] for b in boxes)
    right = max(b[2] for b in boxes)
    bottom = max(b[3] for b in boxes)
    margin = (max(right - left, bottom - top) + 9) // 10
    return selected, (
        max(0, left - margin),
        max(0, top - margin),
        min(size[0], right + margin),
        min(size[1], bottom + margin),
    )


def fragment_groups(size, masks):
    area = lambda b: (b[2] - b[0]) * (b[3] - b[1])
    kept = []
    for n, b in sorted(masks, key=lambda x: (-area(x[1]), x[0])):
        if any(
            10
            * max(0, min(b[2], q[2]) - max(b[0], q[0]))
            * max(0, min(b[3], q[3]) - max(b[1], q[1]))
            >= 9 * area(b)
            for _, q in kept
        ):
            continue
        kept.append((n, b))
    first = compact_box(size, kept)
    if first is None:
        return []
    second = compact_box(size, [(n, b) for n, b in kept if n not in first[0]])
    return [g[1] for g in (first, second) if g]


def observation(pid=None):
    pressure = int(
        subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"], text=True, timeout=3
        )
    )
    text = subprocess.check_output(["/usr/bin/vm_stat"], text=True, timeout=3)
    import re

    pages = int(re.search(r"page size of (\d+)", text)[1])
    values = {k: int(v) for k, v in re.findall(r"([^\n:]+):\s+(\d+)\.", text)}
    available = pages * sum(
        values.get(k, 0) for k in ("Pages free", "Pages inactive", "Pages speculative")
    )
    rss = (
        0
        if pid is None
        else int(
            subprocess.check_output(
                ["/bin/ps", "-o", "rss=", "-p", str(pid)], text=True, timeout=3
            ).strip()
            or 0
        )
        * 1024
    )
    return {
        "pressure": pressure,
        "available": available,
        "rss": rss,
        "swapouts": values.get("Swapouts", 0),
    }


def check_resources(run, stage, sample, limits, swapouts, log_size):
    allowed = (1, 2) if limits.get("allow_pressure_warning") is True else (1,)
    for metric, observed, limit, violated in (
        ("pressure", sample["pressure"], allowed[-1], sample["pressure"] not in allowed),
        (
            "available",
            sample["available"],
            limits["min_available_bytes"],
            sample["available"] < limits["min_available_bytes"],
        ),
        ("rss", sample["rss"], limits["rss_bytes"], sample["rss"] > limits["rss_bytes"]),
        ("swapouts", sample["swapouts"], swapouts, sample["swapouts"] > swapouts),
        ("log_bytes", log_size, 1048576, log_size > 1048576),
    ):
        if violated:
            try:
                fd = os.open(run / "stop.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as stream:
                    json.dump(
                        {"stage": stage, "metric": metric, "observed": observed, "limit": limit},
                        stream,
                    )
            except OSError:
                pass
            raise ValueError("RESOURCE_STOP")


def nail_orders(query, catalog):
    from product_search.search.nail_matching import match_photos

    scores = {}
    old = {}
    for pid, other in catalog.items():
        match = match_photos(query, other, 16384)
        assigned = sum(n is not None for n in match.pairs)
        old[pid] = match.score
        scores[pid] = match.score * len(query.region_ordinals) / assigned
    return sorted(scores, key=lambda p: (-scores[p], p)), sorted(old, key=lambda p: (-old[p], p))


class CatalogImages:
    def __init__(self, version, entries):
        self.version, self.entries = version, entries

    def read(self, version, product):
        if version != self.version or product not in self.entries:
            raise ValueError("NOT_FOUND")
        ref = self.entries[product]
        path = Path(ref["path"])
        if path.is_symlink() or path.stat().st_size > 1048576 or digest(path) != ref["sha256"]:
            raise ValueError("PROFILE_CHANGED")
        from PIL import Image

        with Image.open(path) as image:
            mime = Image.MIME[image.format]
        return path.read_bytes(), mime


def private_json(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_nlink != 1
            or info.st_size > 8192
        ):
            raise ValueError("EXECUTION_NOT_AUTHORIZED")
        raw = stream.read(8193)
        after = os.fstat(stream.fileno())
    if (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (
        after.st_ino,
        after.st_size,
        after.st_mtime_ns,
        after.st_ctime_ns,
    ):
        raise ValueError("EXECUTION_NOT_AUTHORIZED")
    return raw, json.loads(raw)


def verify_grant(profile, path, expected_sha, profile_sha, input_sha, *, now):
    try:
        raw, g = private_json(path)
        interactive = profile.get("interactive") is True
        if interactive:
            if (
                g["action"] != "LENS_LOCAL_INTERACTIVE"
                or g["input_sha256"] is not None
                or g["max_admissions"] is not None
            ):
                raise ValueError()
        elif (
            g["action"] != "LENS_LOCAL_SEARCH_ONCE"
            or g["input_sha256"] != input_sha
            or type(g["max_admissions"]) is not int
            or g["max_admissions"] != 1
        ):
            raise ValueError()
        issued = g["issued_at"]
        expiry = g["expires_at"]
        if (
            not expected_sha
            or hashlib.sha256(raw).hexdigest() != expected_sha
            or g["status"] != "APPROVED_BY_OWNER"
            or g["profile_sha256"] != profile_sha
            or g["grant_id"] != profile["grant_id"]
            or type(issued) not in (int, float)
            or type(expiry) not in (int, float)
            or not math.isfinite(issued + expiry)
            or not issued <= now < expiry
            or expiry - issued > profile["max_grant_seconds"]
        ):
            raise ValueError()
        return g
    except (OSError, ValueError, TypeError, KeyError):
        raise ValueError("EXECUTION_NOT_AUTHORIZED") from None


def state_path(profile):
    suffix = "-" + profile["grant_id"] if profile.get("interactive") is True else ""
    return Path(profile["runtime_root"]).parent / ("lens-state" + suffix + ".json")


def claim_path(profile, nonce):
    suffix = (
        "-" + hashlib.sha256(nonce.encode()).hexdigest()
        if profile.get("interactive") is True
        else ""
    )
    return Path(profile["runtime_root"]) / (profile["grant_id"] + suffix + ".claim")


def admit_stage(profile, sha, fd, stage, run):
    try:
        raw = os.read(fd, 8193)
    finally:
        os.close(fd)
    ticket = json.loads(raw)
    if (
        ticket["stage"] != stage
        or ticket["profile_sha256"] != sha
        or ticket["parent_pid"] != os.getppid()
        or Path(ticket["run"]) != run
        or run.parent.resolve() != Path(profile["runtime_root"]).resolve()
    ):
        raise ValueError("EXECUTION_NOT_AUTHORIZED")
    verify_grant(
        profile,
        ticket["grant_path"],
        ticket["grant_sha"],
        sha,
        ticket["input_sha"],
        now=time.time(),
    )
    _, claim = private_json(claim_path(profile, ticket["nonce"]))
    if (
        claim["parent_pid"] != ticket["parent_pid"]
        or claim["grant_sha"] != ticket["grant_sha"]
        or claim["profile_sha256"] != sha
        or claim["input_sha"] != ticket["input_sha"]
        or claim["nonce_sha"] != hashlib.sha256(ticket["nonce"].encode()).hexdigest()
        or digest(run / "query.png") != ticket["input_sha"]
    ):
        raise ValueError("EXECUTION_NOT_AUTHORIZED")
    marker = os.open(
        run / (stage + ".admission"), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
    )
    os.close(marker)
    return ticket


class IsolatedMacCalculator:
    supports_heartbeat = True

    def __init__(self, profile, sha, grant, *, grant_sha=None):
        self.path, self.sha, self.grant, self.grant_sha = Path(profile), sha, Path(grant), grant_sha
        self.cancelled = threading.Event()

    def cancel(self):
        self.cancelled.set()

    def _authorize(self, profile, input_sha):
        if self.cancelled.is_set():
            raise ValueError("RESOURCE_STOP")
        grant = verify_grant(
            profile, self.grant, self.grant_sha, self.sha, input_sha, now=time.time()
        )
        if profile.get("interactive") is not True and input_sha not in profile["allowed_inputs"]:
            raise ValueError("INPUT_NOT_AUTHORIZED")
        return grant

    def calculate(self, work, *, heartbeat=None):
        profile = load_profile(self.path, self.sha)
        raw = work["photo"]
        input_sha = hashlib.sha256(raw).hexdigest()
        self._authorize(profile, input_sha)
        if work["catalog"] != profile["catalog_version"] or any(
            profile["versions"].get(m) != v for m, v in work["versions"].items()
        ):
            raise ValueError("INCOMPATIBLE_PROFILE")
        from .lens_images import validate_photo
        from .nail_runtime import FileLease, validate_runtime_root

        validate_photo(raw)
        sample = observation()
        limits = profile["limits"]
        if sample["pressure"] != 1 or sample["available"] < limits["min_available_bytes"]:
            raise ValueError("RESOURCE_STOP")
        lease = FileLease(Path(profile["shared_runtime_root"]), "device.lock")
        if not lease.try_acquire():
            raise ValueError("RESOURCE_BUSY")
        run = None
        try:
            root = Path(profile["runtime_root"])
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            validate_runtime_root(root)
            self._authorize(profile, input_sha)
            nonce = token_hex(24)
            fd = os.open(
                claim_path(profile, nonce),
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
            )
            with os.fdopen(fd, "w") as stream:
                json.dump(
                    {
                        "input_sha": input_sha,
                        "profile_sha256": self.sha,
                        "grant_sha": self.grant_sha,
                        "parent_pid": os.getpid(),
                        "nonce_sha": hashlib.sha256(nonce.encode()).hexdigest(),
                    },
                    stream,
                )
            run = root / token_hex(12)
            run.mkdir(mode=0o700)
            fd = os.open(
                run / "query.png", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
            )
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
            started = time.monotonic()
            peak = 0
            executed = []
            for stage in ("localize", "legacy", "classify"):
                self._authorize(profile, input_sha)
                if heartbeat:
                    heartbeat()
                if (
                    stage == "classify"
                    and json.loads((run / "localize.json").read_text())["status"] != "OK"
                ):
                    (run / "classify.json").write_text(
                        '{"category":"NAILS","skipped":"FULL_ONLY_FALLBACK"}'
                    )
                    (run / "classify.json").chmod(0o600)
                    continue
                peak = max(
                    peak,
                    self._stage(
                        profile,
                        stage,
                        run,
                        started,
                        sample["swapouts"],
                        input_sha,
                        nonce,
                        heartbeat,
                    ),
                )
                executed.append(stage)
            result = json.loads((run / "legacy.json").read_text())
            result.update(json.loads((run / "classify.json").read_text()))
            result.update(catalog=work["catalog"], versions=work["versions"])
            evidence = {
                "status": "CALCULATED",
                "profile_sha256": self.sha,
                "input_sha256": input_sha,
                "seconds": time.monotonic() - started,
                "peak_child_rss": peak,
                "stages": executed,
                "new_query_inference": True,
                "catalog_count": len(result["full"]),
                "localization": json.loads((run / "localize.json").read_text()),
            }
            target = run / "evidence.json"
            target.write_text(json.dumps(evidence, indent=2))
            target.chmod(0o600)
            self.last_evidence = target
            return result
        except FileExistsError:
            raise ValueError("EXECUTION_WINDOW_CONSUMED") from None
        finally:
            failed = False
            try:
                if run is not None:
                    for path in run.glob("*.png"):
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            failed = True
                    evidence_path = run / "evidence.json"
                    if evidence_path.exists():
                        evidence = json.loads(evidence_path.read_text())
                        evidence.update(
                            status="CLEANUP_FAILED" if failed else "PASS",
                            query_pixels_removed=not failed,
                        )
                        evidence_path.write_text(json.dumps(evidence, indent=2))
                        evidence_path.chmod(0o600)
            finally:
                lease.release()
            if failed:
                raise ValueError("QUERY_CLEANUP_FAILED")

    def _stage(self, profile, stage, run, started, swapouts, input_sha, nonce, heartbeat):
        self._authorize(profile, input_sha)
        if heartbeat:
            heartbeat()
        interpreter = profile["interpreters"]["native" if stage == "classify" else "legacy"]["path"]
        read_fd, write_fd = os.pipe()
        ticket = {
            "stage": stage,
            "profile_sha256": self.sha,
            "parent_pid": os.getpid(),
            "run": str(run),
            "grant_path": str(self.grant),
            "grant_sha": self.grant_sha,
            "input_sha": input_sha,
            "nonce": nonce,
        }
        os.write(write_fd, json.dumps(ticket).encode())
        os.close(write_fd)
        command = [
            "/usr/bin/sandbox-exec",
            "-p",
            "(version 1)(allow default)(deny network*)",
            interpreter,
            "-B",
            "-m",
            "product_search.infrastructure.lens_native_stage",
            "--profile",
            str(self.path),
            "--sha",
            self.sha,
            "--stage",
            stage,
            "--run",
            str(run),
            "--ticket-fd",
            str(read_fd),
        ]
        env = {
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": str(Path.home()),
            "PYTHONPATH": profile["source_root"] + "/src:" + profile["source_root"],
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "HF_DATASETS_OFFLINE": "1",
            "TOKENIZERS_PARALLELISM": "false",
            "OMP_NUM_THREADS": "4",
            "MKL_NUM_THREADS": "4",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        output = run / (stage + ".log")
        next_renew = time.monotonic() + 15
        peak = 0
        child = None
        try:
            with output.open("wb") as log:
                output.chmod(0o600)
                self._authorize(profile, input_sha)
                child = subprocess.Popen(
                    command,
                    env=env,
                    cwd=profile["source_root"],
                    stdout=log,
                    stderr=log,
                    start_new_session=True,
                    pass_fds=(read_fd,),
                )
                os.close(read_fd)
                read_fd = None
                while child.poll() is None:
                    self._authorize(profile, input_sha)
                    if time.monotonic() - started > profile["limits"]["seconds"]:
                        raise ValueError("RESOURCE_STOP")
                    try:
                        s = observation(child.pid)
                    except subprocess.CalledProcessError:
                        if child.poll() is not None:
                            break
                        raise ValueError("RESOURCE_OBSERVATION_FAILED") from None
                    peak = max(peak, s["rss"])
                    check_resources(
                        run, stage, s, profile["limits"], swapouts, output.stat().st_size
                    )
                    if heartbeat and time.monotonic() >= next_renew:
                        heartbeat()
                        next_renew = time.monotonic() + 15
                    time.sleep(0.5)
                if child.returncode != 0:
                    raise ValueError("NATIVE_STAGE_FAILED")
                result = run / (stage + ".json")
                if not result.is_file() or result.stat().st_size > 8388608:
                    raise ValueError("INVALID_NATIVE_OUTPUT")
        finally:
            if read_fd is not None:
                os.close(read_fd)
            if child is not None and child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=5)
        return peak


def validated_catalog(profile):
    from product_search.search.nail_contracts import MODEL_DIMENSIONS, CatalogPhoto, PhotoEmbeddings

    root = Path(profile["indices"]["catalog_root"])
    index = json.loads((root / "catalog-index.json").read_bytes())
    ledger = json.loads((root / "source-ledger.json").read_bytes())
    ready = {x["source"]["catalog_photo_id"]: x for x in ledger if x["state"] == "READY"}
    geometry = {
        x["product_id"]: x for x in json.loads(Path(profile["indices"]["geometry"]).read_bytes())
    }
    if {x["source"]["product_record_id"] for x in ready.values()} != set(
        profile["expected_ids"]
    ) or set(geometry) != set(profile["expected_ids"]):
        raise ValueError("CATALOG_MISMATCH")
    result = {}
    for part in index["partitions"]:
        path = root / part["path"]
        if path.resolve().parent != root.resolve() or digest(path) != part["sha256"]:
            raise ValueError("CATALOG_MISMATCH")
        data = json.loads(path.read_bytes())
        if data["profile"] != index["profile"]:
            raise ValueError("CATALOG_MISMATCH")
        photos = {row[0]: row for row in data["photos"]}
        vectors = {}
        for ref, n, key, raw in data["vectors"]:
            if ref not in ready:
                continue
            model = vectors.setdefault(ref, {}).setdefault(key, {})
            if n in model:
                raise ValueError("CATALOG_MISMATCH")
            model[n] = json.loads(raw) if isinstance(raw, str) else raw
        for ref, models in vectors.items():
            entry = ready[ref]
            pid = entry["source"]["product_record_id"]
            g = geometry[pid]
            count = len(g["masks"])
            if (
                pid in result
                or ref != g["photo_id"]
                or photos[ref][3] != g["photo_sha256"]
                or entry["input_sha"] != g["photo_sha256"]
                or set(models) != {key for key, _ in MODEL_DIMENSIONS}
            ):
                raise ValueError("CATALOG_MISMATCH")
            for key, dim in MODEL_DIMENSIONS:
                if set(models[key]) != set(range(1, count + 1)) or any(
                    len(row) != dim
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in row)
                    for row in models[key].values()
                ):
                    raise ValueError("CATALOG_MISMATCH")
            embedded = PhotoEmbeddings(
                1,
                g["photo_sha256"],
                tuple(range(1, count + 1)),
                tuple(
                    (key, tuple(tuple(row) for _, row in sorted(models[key].items())))
                    for key, _ in MODEL_DIMENSIONS
                ),
            )
            result[pid] = CatalogPhoto(ref, embedded)
    if set(result) != set(profile["expected_ids"]):
        raise ValueError("CATALOG_MISMATCH")
    return result
