"""Read-only reader of the existing partitioned export, pinned before use."""

import hashlib
import os
import re
import stat
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType

from product_search.infrastructure.nail_runtime import validate_runtime_root
from product_search.infrastructure.replenishment_cli import _json
from product_search.search.nail_contracts import (
    MODEL_DIMENSIONS,
    CatalogPhoto,
    CatalogProduct,
    PhotoEmbeddings,
)
from product_search.search.stand_contracts import StandError

CAP = 40 * 1024**2


def asset_ref(value):
    """Hide legacy storage paths behind flat private asset names; keep existing tokens."""
    if type(value) is not str or not value:
        raise StandError("CATALOG_NOT_READY")
    if re.fullmatch("[A-Za-z0-9_-]{1,128}", value):
        return value
    return hashlib.sha256(value.encode()).hexdigest()


def _pinned(path, digest):
    if type(digest) is not str or re.fullmatch("[0-9a-f]{64}", digest) is None:
        raise StandError("CATALOG_NOT_READY")
    validate_runtime_root(path.parent)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_nlink != 1
            or info.st_size > CAP
        ):
            raise StandError("CATALOG_NOT_READY")
        raw = stream.read(CAP + 1)
    if len(raw) > CAP or hashlib.sha256(raw).hexdigest() != digest:
        raise StandError("CATALOG_NOT_READY")
    return _json(raw)


def _child(root, name):
    if type(name) is not str or Path(name).name != name or name in ("", ".", ".."):
        raise StandError("CATALOG_NOT_READY")
    return root / name


@dataclass(frozen=True)
class FrozenCatalog:
    root: Path
    partitions: tuple
    source_rows: object
    input_shas: object
    profile: object
    states: object
    entries: tuple = ()
    source_states: object = None

    def read_part(self, partition):
        data = _pinned(_child(self.root, partition["path"]), partition["sha256"])
        if data["profile"] != dict(self.profile):
            raise StandError("CATALOG_NOT_READY")
        for key in ("photos", "regions", "vectors"):
            if len(data[key]) != partition[key]:
                raise StandError("CATALOG_NOT_READY")
        photo_ids = {row[0] for row in data["photos"]}
        if any(row[0] not in photo_ids for key in ("regions", "vectors") for row in data[key]):
            raise StandError("CATALOG_NOT_READY")
        for photo_id, _, photo_ordinal, sha in data["photos"]:
            if (
                photo_id not in self.source_rows
                or self.input_shas[photo_id] != sha
                or self.states[photo_id] != "READY"
            ):
                raise StandError("CATALOG_NOT_READY")
            regions = [row[1] for row in data["regions"] if row[0] == photo_id]
            vectors = [row for row in data["vectors"] if row[0] == photo_id]
            if not 1 <= len(regions) <= 10 or regions != list(range(1, len(regions) + 1)):
                raise StandError("CATALOG_NOT_READY")
            expected = {(n, k) for n in regions for k, _ in MODEL_DIMENSIONS}
            if len(vectors) != len(expected) or {(row[1], row[2]) for row in vectors} != expected:
                raise StandError("CATALOG_NOT_READY")
            values = {(row[1], row[2]): _json(row[3]) for row in vectors}
            PhotoEmbeddings(
                photo_ordinal,
                sha,
                tuple(regions),
                tuple(
                    (key, tuple(tuple(values[n, key]) for n in regions))
                    for key, _ in MODEL_DIMENSIONS
                ),
            )
        return data


def load_catalog(index_path, index_sha, ledger_sha):
    try:
        path = Path(index_path)
        index = _pinned(path, index_sha)
        ledger = _pinned(_child(path.parent, index["source_ledger"]), ledger_sha)
        rows, shas, states, source_seen = {}, {}, {}, set()
        for row in ledger:
            source = row["source_row"]
            if type(source) is not int or source <= 0 or source in source_seen:
                raise StandError("CATALOG_NOT_READY")
            source_seen.add(source)
            origin = row.get("source", {})
            if type(origin) is not dict:
                raise StandError("CATALOG_NOT_READY")
            for alias in (
                row.get("photo_ref"),
                row.get("runtime_photo_ref"),
                origin.get("catalog_photo_id"),
            ):
                if alias is None:
                    continue
                if type(alias) is not str or not alias or (alias in rows and rows[alias] != source):
                    raise StandError("CATALOG_NOT_READY")
                rows[alias], shas[alias], states[alias] = source, row["input_sha"], row["state"]
        parts = index["partitions"]
        if (
            len(parts) != 22
            or len({p["path"] for p in parts}) != 22
            or index["source_photos"] != len(ledger)
        ):
            raise StandError("CATALOG_NOT_READY")
        catalog = FrozenCatalog(
            path.parent,
            tuple(MappingProxyType(p) for p in parts),
            MappingProxyType(rows),
            MappingProxyType(shas),
            MappingProxyType(index["profile"]),
            MappingProxyType(states),
        )
        seen = set()
        seen_sources = set()
        entries = []
        asset_sources = {}

        def register_asset(value):
            token = asset_ref(value)
            if token in asset_sources and asset_sources[token] != value:
                raise StandError("CATALOG_NOT_READY")
            asset_sources[token] = value
            return token

        originals = {row["source_row"]: row.get("photo_ref") for row in ledger}
        for part in parts:
            data = catalog.read_part(part)
            for photo_id, product_id, photo_ordinal, input_sha in data["photos"]:
                if photo_id in seen or rows[photo_id] in seen_sources:
                    raise StandError("CATALOG_NOT_READY")
                original_ref = originals[rows[photo_id]]
                if type(original_ref) is not str or not original_ref:
                    raise StandError("CATALOG_NOT_READY")
                entries.append(
                    {
                        "photo_id": photo_id,
                        "candidate_id": hashlib.sha256(
                            (index_sha + ":" + photo_id).encode()
                        ).hexdigest(),
                        "product_id": product_id,
                        "photo_ordinal": photo_ordinal,
                        "source_row": rows[photo_id],
                        "original_ref": register_asset(original_ref),
                        "input_sha": input_sha,
                        "partition": part["path"],
                        "regions": tuple(
                            MappingProxyType(
                                {
                                    "ordinal": n,
                                    "mask_ref": register_asset(mask),
                                    "crop_ref": register_asset(crop),
                                }
                            )
                            for ref, n, mask, crop, _ in data["regions"]
                            if ref == photo_id
                        ),
                    }
                )
                seen.add(photo_id)
                seen_sources.add(rows[photo_id])
        if len(seen) != index["ready_photos"]:
            raise StandError("CATALOG_NOT_READY")
        return replace(
            catalog,
            entries=tuple(MappingProxyType(e) for e in entries),
            source_states=MappingProxyType({row["source_row"]: row["state"] for row in ledger}),
        )
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        raise StandError("CATALOG_NOT_READY") from None


class StandCatalog:
    """Translate a verified export to the application Catalog role, preserving its version."""

    def __init__(self, version, frozen, images):
        if type(version) is not str or not version or not isinstance(frozen, FrozenCatalog):
            raise StandError("CATALOG_NOT_READY")
        self.version, self.frozen, self.images = version, frozen, images

    def _version(self, version):
        if version != self.version:
            raise StandError("CATALOG_NOT_READY")

    def snapshot(self, version):
        self._version(version)
        photos = tuple(
            {
                **{k: v for k, v in e.items() if k not in ("partition", "input_sha", "regions")},
                "regions": tuple(dict(r) for r in e["regions"]),
            }
            for e in self.frozen.entries
        )
        return {
            "version": version,
            "photos": photos,
            "source_states": dict(self.frozen.source_states),
        }

    def iter_products(self, version):
        self._version(version)
        by_product = {}
        partitions = {p["path"]: p for p in self.frozen.partitions}
        for entry in self.frozen.entries:
            by_product.setdefault(entry["product_id"], []).append(entry)
        # Keep one decoded shard; products spanning shards may reread, never retain the full corpus.
        cached_path, data = None, None
        for product_id in sorted(by_product):
            photos = []
            for entry in sorted(by_product[product_id], key=lambda e: e["photo_ordinal"]):
                path = entry["partition"]
                if cached_path != path:
                    data = self.frozen.read_part(partitions[path])
                    cached_path = path
                photo_id = entry["photo_id"]
                regions = tuple(r["ordinal"] for r in entry["regions"])
                rows = {
                    (row[1], row[2]): _json(row[3]) for row in data["vectors"] if row[0] == photo_id
                }
                embeddings = PhotoEmbeddings(
                    entry["photo_ordinal"],
                    entry["input_sha"],
                    regions,
                    tuple(
                        (key, tuple(tuple(rows[n, key]) for n in regions))
                        for key, _ in MODEL_DIMENSIONS
                    ),
                )
                photos.append(CatalogPhoto(photo_id, embeddings))
            yield CatalogProduct(product_id, tuple(photos))

    def read_image(self, version, ref):
        self._version(version)
        originals = {e["original_ref"]: e["input_sha"] for e in self.frozen.entries}
        refs = set(originals)
        for e in self.frozen.entries:
            for region in e["regions"]:
                refs.update((region["mask_ref"], region["crop_ref"]))
        if ref not in refs or self.images is None:
            raise StandError("ASSET_UNAVAILABLE")
        try:
            payload = self.images.read(ref)
            if type(payload) is not bytes or not payload or len(payload) > 20971520:
                raise ValueError()
            if ref in originals and hashlib.sha256(payload).hexdigest() != originals[ref]:
                raise ValueError()
            return payload
        except Exception:  # noqa: BLE001 -- image store errors remain private and fail closed.
            raise StandError("ASSET_UNAVAILABLE") from None
