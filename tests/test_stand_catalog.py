import hashlib
import json

import pytest

from product_search.infrastructure.nail_build_composition import publish_private_json
from product_search.infrastructure.stand_catalog import load_catalog
from product_search.search.stand_contracts import StandError


def write(path, value):
    publish_private_json(path, value)
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def frozen(tmp_path):
    tmp_path.chmod(0o700)
    ledger = tmp_path / "ledger.json"
    ld = write(
        ledger,
        [
            {
                "photo_ref": "p",
                "runtime_photo_ref": "r",
                "source_row": 21,
                "input_sha": "a" * 64,
                "state": "READY",
            }
        ],
    )
    parts = []
    for i in range(22):
        name = f"part-{i}.json"
        body = {
            "photos": [["r", 9, 1, "a" * 64]] if i == 0 else [],
            "regions": [["r", 1, "mask", "crop", "b" * 64]] if i == 0 else [],
            "vectors": [
                ["r", 1, k, json.dumps([1.0] + [0.0] * (d - 1))]
                for k, d in [("openclip_b32", 512), ("dinov2_b14", 768), ("siglip2_b16_224", 768)]
            ]
            if i == 0
            else [],
            "photo_outcomes": [["r", 9, "OK"]] if i == 0 else [],
            "profile": {"v": "same"},
        }
        sha = write(tmp_path / name, body)
        parts.append(
            {
                "path": name,
                "sha256": sha,
                "photos": 1 if i == 0 else 0,
                "regions": 1 if i == 0 else 0,
                "vectors": 3 if i == 0 else 0,
            }
        )
    index = {
        "partitions": parts,
        "source_ledger": "ledger.json",
        "ready_photos": 1,
        "source_photos": 1,
        "profile": {"v": "same"},
    }
    ip = tmp_path / "index.json"
    sha = write(ip, index)
    return ip, sha, ld, index


def test_catalog_resolves_source_row_by_manifest_alias_not_product_id(frozen):
    ip, sha, ld, _ = frozen
    catalog = load_catalog(ip, sha, ld)
    assert catalog is not None
    assert catalog.source_rows["r"] == 21
    assert len(catalog.partitions) == 22


@pytest.mark.parametrize("change", ["digest", "escape", "profile", "duplicate", "source"])
def test_catalog_refuses_unpinned_ambiguous_or_inconsistent_source(frozen, change):
    ip, sha, ld, index = frozen
    if change == "digest":
        index["partitions"][0]["sha256"] = "0" * 64
    if change == "escape":
        index["partitions"][0]["path"] = "../outside.json"
    if change == "duplicate":
        index["partitions"][1] = index["partitions"][0]
    if change == "profile":
        index["profile"] = {"v": "other"}
    if change == "source":
        ld = write(
            ip.parent / "ledger.json",
            [
                {
                    "photo_ref": "p",
                    "runtime_photo_ref": "other",
                    "source_row": 21,
                    "input_sha": "a" * 64,
                    "state": "READY",
                }
            ],
        )
    sha = write(ip, index)
    with pytest.raises(StandError):
        load_catalog(ip, sha, ld)


@pytest.mark.parametrize("change", ["not_ready", "alias_reuse", "no_vectors", "nan_vector"])
def test_ready_admission_requires_one_complete_photo_per_source(frozen, change):
    ip, sha, ld, index = frozen
    part = ip.parent / index["partitions"][0]["path"]
    data = json.loads(part.read_bytes())
    if change == "not_ready":
        ld = write(
            ip.parent / "ledger.json",
            [
                {
                    "photo_ref": "p",
                    "runtime_photo_ref": "r",
                    "source_row": 21,
                    "input_sha": "a" * 64,
                    "state": "NO_NAILS",
                }
            ],
        )
    if change == "alias_reuse":
        data["photos"].append(["p", 10, 1, "a" * 64])
        index["partitions"][0]["photos"] = 2
        index["ready_photos"] = 2
    if change == "no_vectors":
        data["vectors"] = []
        index["partitions"][0]["vectors"] = 0
    if change == "nan_vector":
        data["vectors"][0][3] = "[NaN]"
    index["partitions"][0]["sha256"] = write(part, data)
    sha = write(ip, index)
    with pytest.raises(StandError):
        load_catalog(ip, sha, ld)


def test_catalog_port_supplies_pinned_metadata_and_typed_products(frozen):
    from product_search.infrastructure.stand_catalog import StandCatalog

    ip, sha, ld, _ = frozen
    port = StandCatalog("frozen", load_catalog(ip, sha, ld), None)
    view = port.snapshot("frozen")
    entry = view["photos"][0]
    assert view["source_states"] == {21: "READY"}
    assert entry["source_row"] == 21 and entry["product_id"] == 9 and entry["photo_id"] == "r"
    assert entry["original_ref"] == "p" and entry["regions"] == (
        {"ordinal": 1, "mask_ref": "mask", "crop_ref": "crop"},
    )
    assert entry["candidate_id"] and entry["candidate_id"] != "9"
    products = list(port.iter_products("frozen"))
    assert len(products) == 1 and products[0].product_record_id == 9
    assert products[0].photos[0].photo_id == "r"
    assert products[0].photos[0].embeddings.region_ordinals == (1,)
    entry["source_row"] = 999
    assert port.snapshot("frozen")["photos"][0]["source_row"] == 21
    with pytest.raises(StandError):
        port.snapshot("other")


def test_catalog_read_does_not_delegate_foreign_ref_and_validates_original_digest(frozen):
    from types import SimpleNamespace

    from product_search.infrastructure.stand_catalog import StandCatalog

    ip, sha, ld, _ = frozen
    calls = []

    def read(ref):
        calls.append(ref)
        return b"tampered"

    port = StandCatalog("frozen", load_catalog(ip, sha, ld), SimpleNamespace(read=read))
    with pytest.raises(StandError):
        port.read_image("frozen", "foreign")
    assert not calls
    with pytest.raises(StandError):
        port.read_image("frozen", "p")
    assert calls == ["p"]


def test_legacy_asset_paths_become_private_tokens_without_changing_frozen_files(frozen, tmp_path):
    from product_search.infrastructure.stand_catalog import StandCatalog
    from product_search.infrastructure.stand_composition import CorpusImages

    ip, _, _, index = frozen
    original, mask, crop = b"original bytes", b"mask bytes", b"crop bytes"
    digest = hashlib.sha256(original).hexdigest()
    legacy = ("source/photo.jpg", "region/mask.png", "region/crop.png")
    ledger = [
        {
            "photo_ref": legacy[0],
            "runtime_photo_ref": "r",
            "source_row": 21,
            "input_sha": digest,
            "state": "READY",
        }
    ]
    ld = write(ip.parent / "ledger.json", ledger)
    part = ip.parent / index["partitions"][0]["path"]
    data = json.loads(part.read_bytes())
    data["photos"][0][3] = digest
    data["regions"][0][2:4] = legacy[1:]
    index["partitions"][0]["sha256"] = write(part, data)
    sha = write(ip, index)
    frozen_bytes = {p: p.read_bytes() for p in (ip, part, ip.parent / "ledger.json")}
    assets = tmp_path / "assets"
    assets.mkdir(mode=0o700)
    tokens = [hashlib.sha256(ref.encode()).hexdigest() for ref in legacy]
    for token, payload in zip(tokens, (original, mask, crop)):
        target = assets / token
        target.write_bytes(payload)
        target.chmod(0o600)
    port = StandCatalog("frozen", load_catalog(ip, sha, ld), CorpusImages(assets))
    photo = port.snapshot("frozen")["photos"][0]
    assert photo["original_ref"] == tokens[0]
    assert photo["regions"][0]["mask_ref"] == tokens[1]
    assert photo["regions"][0]["crop_ref"] == tokens[2]
    for token, payload in zip(tokens, (original, mask, crop)):
        assert port.read_image("frozen", token) == payload
    with pytest.raises(StandError):
        port.read_image("frozen", legacy[0])
    for p, raw in frozen_bytes.items():
        assert p.read_bytes() == raw


def test_catalog_resolves_original_catalog_photo_alias_from_source_metadata(frozen):
    ip, _, _, index = frozen
    ledger = [
        {
            "photo_ref": "p",
            "runtime_photo_ref": "r",
            "source_row": 21,
            "input_sha": "a" * 64,
            "state": "READY",
            "source": {"catalog_photo_id": "catalog-photo-id"},
        }
    ]
    ld = write(ip.parent / "ledger.json", ledger)
    part = ip.parent / index["partitions"][0]["path"]
    data = json.loads(part.read_bytes())
    for key in ("photos", "regions", "vectors"):
        for row in data[key]:
            row[0] = "catalog-photo-id"
    index["partitions"][0]["sha256"] = write(part, data)
    sha = write(ip, index)
    catalog = load_catalog(ip, sha, ld)
    assert catalog.source_rows["catalog-photo-id"] == 21
    assert catalog.entries[0]["photo_id"] == "catalog-photo-id"


def test_catalog_rejects_different_asset_refs_that_normalize_to_same_token(frozen):
    ip, _, ld, index = frozen
    part = ip.parent / index["partitions"][0]["path"]
    data = json.loads(part.read_bytes())
    legacy = "region/mask.png"
    data["regions"][0][2:4] = [legacy, hashlib.sha256(legacy.encode()).hexdigest()]
    index["partitions"][0]["sha256"] = write(part, data)
    sha = write(ip, index)
    with pytest.raises(StandError, match="CATALOG_NOT_READY"):
        load_catalog(ip, sha, ld)
