"""Private native stage entry point. SDK imports occur only after profile verification."""

import argparse
import gc
import json
import math
from pathlib import Path

from .lens_local import (
    admit_stage,
    compact_box,
    fragment_groups,
    load_profile,
    nail_orders,
    validated_catalog,
)


def localize(profile, run):
    import torch
    from PIL import Image, ImageOps

    from experiments.nail_localization.config import freeze_config
    from product_search.search.nail_contracts import LocalizationProfile, RgbImage
    from services.candidate_i.binding import CandidateIBinding

    cfg = profile["localizer"]
    config = freeze_config(
        json.loads(Path(cfg["config"]).read_text()), lock_bytes=Path(cfg["lock"]).read_bytes()
    )
    if not torch.backends.mps.is_available():
        raise ValueError("MPS_UNAVAILABLE")
    torch.mps.set_per_process_memory_fraction(
        min(1.0, profile["limits"]["mps_bytes"] / torch.mps.recommended_max_memory())
    )
    image = ImageOps.exif_transpose(Image.open(run / "query.png")).convert("RGB")
    binding = CandidateIBinding(
        config=config,
        expected_extractor_fingerprint=cfg["fingerprint"],
        gdino_snapshot_path=Path(cfg["gdino"]),
        sam_checkpoint_path=Path(cfg["sam"]),
        gdino_allowed_files=frozenset(p.name for p in Path(cfg["gdino"]).iterdir()),
    )
    result = binding(
        RgbImage(image.width, image.height, image.tobytes()),
        LocalizationProfile(cfg["fingerprint"]),
    )
    if torch.mps.driver_allocated_memory() > profile["limits"]["mps_bytes"]:
        raise ValueError("RESOURCE_STOP")
    status = "REGION_LIMIT" if len(result.regions) > 10 else result.status
    masks = []
    crops = []
    if status == "OK":
        for region in result.regions:
            if (region.mask.width, region.mask.height) != image.size:
                raise ValueError("INVALID_OUTPUT")
            mask = Image.frombytes("L", image.size, region.mask.pixels)
            box = mask.getbbox()
            if box is None:
                raise ValueError("INVALID_OUTPUT")
            crop = Image.composite(
                image.crop(box),
                Image.new("RGB", (box[2] - box[0], box[3] - box[1]), "white"),
                mask.crop(box),
            )
            name = "region-" + str(region.ordinal) + ".png"
            crop.save(run / name)
            (run / name).chmod(0o600)
            masks.append((region.ordinal, list(box)))
            crops.append(name)
    return {
        "status": status,
        "size": image.size,
        "masks": masks,
        "crops": crops,
        "regions": len(result.regions),
        "mps_peak_observed": torch.mps.driver_allocated_memory(),
    }


def legacy(profile, run):
    import numpy as np
    from PIL import Image, ImageOps

    from product_search.infrastructure.nail_native_bindings import MODEL_PINS
    from product_search.search.model_manifest import read_manifest, verify_manifest
    from product_search.search.nail_contracts import MODEL_DIMENSIONS, PhotoEmbeddings
    from product_search.search.transformers_provider import TransformersImageProvider

    loc = json.loads((run / "localize.json").read_text())
    image = ImageOps.exif_transpose(Image.open(run / "query.png")).convert("RGB")
    indices = profile["indices"]
    first = np.load(indices["fragment"])
    second = np.load(indices["second"])
    ids = first["ids"].tolist()
    V = first["v"]
    W = second["v"]
    if (
        len(ids) != 542
        or V.shape != (542, 768)
        or W.shape != V.shape
        or second["ids"].tolist() != ids
    ):
        raise ValueError("INDEX_MISMATCH")
    full = json.loads(Path(indices["full"]).read_text())
    fullids = full["catalog_ids"]
    FV = np.asarray(full["catalog_vectors"])
    if set(fullids) != set(ids) or FV.shape != (542, 768):
        raise ValueError("INDEX_MISMATCH")
    key, rev, pin, dim = MODEL_PINS[2]
    root = Path(profile["model_root"]) / key
    manifest = read_manifest(root)
    if manifest.sha256 != pin:
        raise ValueError("MODEL_MISMATCH")
    verify_manifest(root, manifest)
    model = TransformersImageProvider(key, rev, root, dim, device="cpu")
    ranking = lambda ss, products: [
        products[i] for i in sorted(range(len(products)), key=lambda i: (-ss[i], products[i]))
    ]
    fullorder = ranking(FV @ np.asarray(model.encode_image(image)), fullids)
    result = {
        "status": loc["status"],
        "full": fullorder,
        "fragment": [],
        "nails": [],
        "standalone": {},
    }
    if loc["status"] != "OK":
        return result
    boxes = fragment_groups(image.size, loc["masks"])
    single = compact_box(image.size, loc["masks"])[1]
    query = [np.asarray(model.encode_image(image.crop(box))) for box in boxes]
    scores = [np.maximum(np.einsum("ij,j->i", V, q), np.einsum("ij,j->i", W, q)) for q in query]
    result["fragment"] = list(
        dict.fromkeys(ranking(scores[0], ids)[:5] + ranking(np.maximum.reduce(scores), ids))
    )
    result["standalone"]["fragment"] = ranking(
        np.einsum("ij,j->i", V, np.asarray(model.encode_image(image.crop(single)))), ids
    )
    crop_images = [Image.open(run / name).convert("RGB") for name in loc["crops"]]
    qvectors = {key: [tuple(model.encode_image(crop)) for crop in crop_images]}
    del model
    gc.collect()
    for key, rev, pin, dim in MODEL_PINS[:2]:
        root = Path(profile["model_root"]) / key
        manifest = read_manifest(root)
        if manifest.sha256 != pin:
            raise ValueError("MODEL_MISMATCH")
        verify_manifest(root, manifest)
        if key == "openclip_b32":
            from product_search.search.openclip_provider import OpenClipImageProvider

            model = OpenClipImageProvider(rev, root, device="cpu")
        else:
            model = TransformersImageProvider(key, rev, root, dim, device="cpu")
        qvectors[key] = [tuple(model.encode_image(crop)) for crop in crop_images]
        del model
        gc.collect()
    catalog = profile["_catalog"]
    q = PhotoEmbeddings(
        1,
        "0" * 64,
        tuple(range(1, len(crop_images) + 1)),
        tuple((k, tuple(qvectors[k])) for k, _ in MODEL_DIMENSIONS),
    )
    result["nails"], result["standalone"]["nails"] = nail_orders(q, catalog)
    result["new_image_encodings"] = 1 + len(query) + 1 + 3 * len(crop_images)
    return result


def classify(profile, run):
    import numpy as np
    import torch
    from PIL import Image, ImageOps
    from transformers import AutoImageProcessor, AutoModel

    root = Path(profile["model_root"]) / "siglip2_b16_224"
    processor = AutoImageProcessor.from_pretrained(root, local_files_only=True, backend="pil")
    model, info = AutoModel.from_pretrained(root, local_files_only=True, output_loading_info=True)
    if any(
        info.get(k) for k in ("missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs")
    ):
        raise ValueError("MODEL_MISMATCH")
    image = ImageOps.exif_transpose(Image.open(run / "query.png")).convert("RGB")
    pixels = processor(images=image, return_tensors="pt")
    model = model.to("cpu").eval()
    with torch.inference_mode():
        value = model.get_image_features(**pixels)
    value = value.pooler_output if hasattr(value, "pooler_output") else value
    vector = value.detach().cpu().float().numpy().astype("float64")[0]
    vector /= np.linalg.norm(vector)
    text = np.asarray(
        json.loads(Path(profile["indices"]["classification"]).read_text())["text_vectors"]
    )
    scores = text @ vector
    nails = float(max(scores[:8]))
    accessory = float(max(scores[8:]))
    if not math.isfinite(nails + accessory):
        raise ValueError("INVALID_OUTPUT")
    return {
        "category": "ACCESSORY" if accessory > nails else "NAILS",
        "margin": accessory - nails,
        "new_image_encodings": 1,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--stage", choices=["localize", "legacy", "classify"], required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--ticket-fd", required=True, type=int)
    args = parser.parse_args()
    profile = load_profile(args.profile, args.sha)
    run = Path(args.run)
    ticket = admit_stage(profile, args.sha, args.ticket_fd, args.stage, run)
    catalog = validated_catalog(profile)
    if args.stage == "legacy":
        profile["_catalog"] = catalog
    else:
        del catalog
    expected = profile["interpreters"]["native" if args.stage == "classify" else "legacy"]
    from importlib.metadata import distributions

    if {d.metadata["Name"]: d.version for d in distributions()} != expected["packages"]:
        raise ValueError("RUNTIME_CHANGED")
    from .lens_local import verify_grant

    verify_grant(
        profile,
        ticket["grant_path"],
        ticket["grant_sha"],
        args.sha,
        ticket["input_sha"],
        now=__import__("time").time(),
    )
    import torch

    torch.set_num_threads(4)
    run = Path(args.run)
    value = {"localize": localize, "legacy": legacy, "classify": classify}[args.stage](profile, run)
    target = run / (args.stage + ".json")
    target.write_text(json.dumps(value))
    target.chmod(0o600)


if __name__ == "__main__":
    main()
