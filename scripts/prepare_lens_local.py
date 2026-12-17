"""Prepare a private Lens execution proposal. Hashing/decoding only, never model inference."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path
from secrets import token_hex

from PIL import Image, ImageOps

from product_search.infrastructure.lens_local import digest, validated_catalog
from product_search.infrastructure.nail_native_bindings import MODEL_PINS
from product_search.search.model_manifest import read_manifest, verify_manifest


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    path.chmod(0o600)


def prepare_control(source, target):
    if source.stat().st_size > 20971520:
        raise ValueError("INVALID_CONTROL_INPUT")
    with Image.open(source) as image:
        if (
            image.format not in ("JPEG", "PNG", "WEBP")
            or image.width * image.height > 2359296
            or getattr(image, "n_frames", 1) != 1
        ):
            raise ValueError("INVALID_CONTROL_INPUT")
        original = ImageOps.exif_transpose(image).convert("RGB")
    original.save(target)
    target.chmod(0o600)
    with Image.open(target) as saved:
        if saved.size != original.size or saved.convert("RGB").tobytes() != original.tobytes():
            raise ValueError("PIXELS_CHANGED")
    return original


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("artifacts/lens-local"))
    parser.add_argument("--input", type=Path, default=Path.home() / "Documents/Тест 2/179.webp")
    parser.add_argument("--allow-pressure-warning", action="store_true")
    parser.add_argument("--interactive", action="store_true")
    args = parser.parse_args()
    root = Path.cwd().resolve()
    out = args.output.resolve()
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    foreign = Path.home() / ".codex/worktrees/stand-fragment-003/Ai/artifacts"
    catalog_root = root / "artifacts/corpus-replenishment/unified-674-20261020/catalog-v2"
    read = lambda p: json.loads(Path(p).read_bytes())
    ledger = read(catalog_root / "source-ledger.json")
    ready = [x for x in ledger if x["state"] == "READY"]
    ids = [x["source"]["product_record_id"] for x in ready]
    if len(ids) != 542 or len(set(ids)) != 542:
        raise ValueError("CATALOG_MISMATCH")
    input_path = out / "control.png"
    if not args.interactive:
        prepare_control(args.input, input_path)
    input_sha = None if args.interactive else digest(input_path)
    full = read(foreign / "retrieval-three104/full-cache.json")
    classification = read(foreign / "retrieval-three104/classification.json")
    full_path = out / "full-index.json"
    write(full_path, {k: full[k] for k in ("encoder", "catalog_ids", "catalog_vectors")})
    class_path = out / "classification-text.json"
    write(
        class_path, {k: classification[k] for k in ("metadata", "text_vectors", "prompts_sha256")}
    )
    version = "unified-674-20261020-catalog-v2"
    cards = {
        x["source"]["product_record_id"]: {
            "sku": None,
            "source_row": x["source_row"],
            "title": "ID "
            + str(x["source"]["product_record_id"])
            + " · строка Excel "
            + str(x["source_row"]),
            "thumbnail": "/api/catalog/"
            + version
            + "/"
            + str(x["source"]["product_record_id"])
            + "/image",
        }
        for x in ready
    }
    public_catalog = {"version": version, "products": ids, "cards": cards}
    catalog_path = out / "catalog.json"
    write(catalog_path, public_catalog)
    thumbnails = {
        x["source"]["product_record_id"]: {
            "path": str(catalog_root / x["thumbnail_ref"]),
            "sha256": digest(catalog_root / x["thumbnail_ref"]),
        }
        for x in ready
    }
    thumb_path = out / "thumbnail-bindings.json"
    write(thumb_path, thumbnails)
    config = Path.home() / ".local/share/product-search-stand/config"
    localconfig = read(config / "localizer-config.json")
    local_manifest = read(foreign / "stand-fragment-profile/localization-runtime.proposed.json")
    interpreters = {
        "legacy": Path.home() / ".local/share/product-search-stand/python/bin/python",
        "native": Path.home() / ".codex/worktrees/e727/Ai/.venv/bin/python",
    }
    runtime = {}
    command = "import json,platform;from importlib.metadata import distributions;print(json.dumps({'python':platform.python_version(),'machine':platform.machine(),'packages':{d.metadata['Name']:d.version for d in distributions()}}))"
    for key, path in interpreters.items():
        runtime[key] = {
            "path": str(path),
            **json.loads(
                subprocess.check_output([str(path), "-B", "-c", command], text=True, timeout=20)
            ),
        }
    siglip = MODEL_PINS[2]
    if (
        full["encoder"]["model_manifest_sha256"] != siglip[2]
        or classification["metadata"]["model_manifest_sha256"] != siglip[2]
        or full["encoder"]["transformers_version"] != runtime["legacy"]["packages"]["transformers"]
        or classification["metadata"]["transformers"]
        != runtime["native"]["packages"]["transformers"]
        or set(full["catalog_ids"]) != set(ids)
        or any(len(row) != 768 for row in full["catalog_vectors"])
        or len(classification["text_vectors"]) < 9
        or any(len(row) != 768 for row in classification["text_vectors"])
    ):
        raise ValueError("INDEX_PROFILE_MISMATCH")
    model_root = Path.home() / ".local/share/ai-serch-mvp/gate3/models"
    pins = set()
    for key, rev, sha, dim in MODEL_PINS:
        model = model_root / key
        manifest = read_manifest(model)
        if manifest.sha256 != sha:
            raise ValueError("MODEL_MISMATCH")
        verify_manifest(model, manifest)
        pins.update(p for p in model.iterdir() if p.is_file())
    model_files = {k: Path(v) for k, v in local_manifest["files"].items() if k.startswith("model/")}
    pins.update(model_files.values())
    pins.update(
        [
            config / "localizer-config.json",
            config / "localization-dependencies.lock",
            *([] if args.interactive else [input_path]),
            full_path,
            class_path,
            catalog_path,
            thumb_path,
            catalog_root / "catalog-index.json",
            catalog_root / "source-ledger.json",
            foreign / "stand-fragment-profile/sources-in-experiment-order.json",
            root / "artifacts/three-search-probes/catalog-groups.npz",
            foreign / "catalog-second-fragment/second-index.npz",
        ]
    )
    pins.update(
        catalog_root / p["path"] for p in read(catalog_root / "catalog-index.json")["partitions"]
    )
    pins.update(Path(x["path"]) for x in thumbnails.values())
    source = (
        set(root.glob("src/product_search/**/*.py"))
        | set(root.glob("services/candidate_i/*.py"))
        | set(root.glob("experiments/nail_localization/*.py"))
    )
    source.update(
        root / "scripts" / name for name in ("prepare_lens_local.py", "run_lens_local.py")
    )
    source.update(
        p
        for p in (root / "src/product_search/web/static/lens").iterdir()
        if p.suffix in (".js", ".mjs", ".css", ".html")
    )
    profile = {
        "schema": 1,
        "grant_id": token_hex(16),
        "interactive": args.interactive,
        "max_grant_seconds": 28800 if args.interactive else 1800,
        "allowed_inputs": [] if args.interactive else [input_sha],
        "source_input_sha256": None if args.interactive else digest(args.input),
        "source_root": str(root),
        "runtime_root": str(out / "runtime"),
        "shared_runtime_root": str(config.parent / "runtime"),
        "model_root": str(model_root),
        "catalog_version": version,
        "expected_ids": ids,
        "catalog": str(catalog_path),
        "thumbnails": str(thumb_path),
        "control_input": None if args.interactive else str(input_path),
        "interpreters": runtime,
        "versions": {"smart": "v1", "fragment": "v1", "nails": "v1"},
        "limits": {
            "seconds": 1200,
            "rss_bytes": 6 * 1024**3,
            "mps_bytes": 6 * 1024**3,
            "allow_pressure_warning": args.allow_pressure_warning,
            "min_available_bytes": 2 * 1024**3,
        },
        "localizer": {
            "config": str(config / "localizer-config.json"),
            "lock": str(config / "localization-dependencies.lock"),
            "gdino": str(model_files["model/gdino/config.json"].parent),
            "sam": str(model_files["model/sam"]),
            "fingerprint": hashlib.sha256(
                json.dumps(
                    {
                        "config": localconfig,
                        "source": [
                            digest(p) for p in sorted(source) if p.parent.name == "candidate_i"
                        ],
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest(),
        },
        "indices": {
            "fragment": str(root / "artifacts/three-search-probes/catalog-groups.npz"),
            "second": str(foreign / "catalog-second-fragment/second-index.npz"),
            "full": str(full_path),
            "classification": str(class_path),
            "catalog_root": str(catalog_root),
            "geometry": str(foreign / "stand-fragment-profile/sources-in-experiment-order.json"),
        },
        "code": [{"path": str(p), "sha256": digest(p)} for p in sorted(source)],
        "pins": [{"path": str(p), "sha256": digest(p)} for p in sorted(pins)],
    }
    validated_catalog(profile)
    output = out / "profile.json"
    write(output, profile)
    print(
        json.dumps(
            {
                "profile": str(output),
                "profile_sha256": digest(output),
                "grant_id": profile["grant_id"],
                "input_sha256": input_sha,
                "catalog_count": len(ids),
                "code_files": len(source),
                "pins": len(pins),
                "models_started": False,
                "limits": profile["limits"],
            }
        )
    )


if __name__ == "__main__":
    main()
