"""Immutable stand values; no delivery, storage, image or SDK dependencies."""

import hashlib
import json
from dataclasses import dataclass


class StandError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _ordinals(values, *, nonempty=False):
    return (
        type(values) is tuple
        and (bool(values) or not nonempty)
        and all(type(n) is int and n > 0 for n in values)
        and len(set(values)) == len(values)
    )


@dataclass(frozen=True)
class Selection:
    query_enabled_region_ordinals: tuple[int, ...]
    candidate_overrides: tuple[tuple[str, tuple[int, ...]], ...] = ()

    def __post_init__(self):
        if self.query_enabled_region_ordinals == ():
            raise StandError("EMPTY_QUERY_SELECTION")
        if not _ordinals(self.query_enabled_region_ordinals, nonempty=True):
            raise StandError("INVALID_MASK_SELECTION")
        if type(self.candidate_overrides) is not tuple or any(
            type(item) is not tuple
            or len(item) != 2
            or type(item[0]) is not str
            or not item[0]
            or not _ordinals(item[1])
            for item in self.candidate_overrides
        ):
            raise StandError("INVALID_MASK_SELECTION")
        if len({p for p, _ in self.candidate_overrides}) != len(self.candidate_overrides):
            raise StandError("INVALID_MASK_SELECTION")

    def validate(self, query_ordinals, candidates):
        if not set(self.query_enabled_region_ordinals) <= set(query_ordinals) or any(
            p not in candidates or not set(v) <= set(candidates[p])
            for p, v in self.candidate_overrides
        ):
            raise StandError("INVALID_MASK_SELECTION")

    def fingerprint(self):
        value = (
            sorted(self.query_enabled_region_ordinals),
            sorted((p, sorted(v)) for p, v in self.candidate_overrides),
        )
        return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def validate_image_input(size, image_format, width, height):
    if type(size) is not int or size <= 0:
        raise StandError("INVALID_PHOTO")
    if size > 20971520:
        raise StandError("PHOTO_TOO_LARGE")
    if image_format not in ("JPEG", "PNG"):
        raise StandError("UNSUPPORTED_PHOTO_FORMAT")
    if any(type(v) is not int or v <= 0 for v in (width, height)) or width * height > 2359296:
        raise StandError("INVALID_PHOTO")


def validate_query(processed, embeddings, processing_id):
    from .nail_contracts import PhotoEmbeddings, ProcessedPhoto

    if (
        not isinstance(processed, ProcessedPhoto)
        or type(processing_id) is not str
        or not processing_id
    ):
        raise StandError("INVALID_OUTPUT")
    if len(processed.regions) > 10 or any(
        r.mask.width * r.mask.height > 2359296 for r in processed.regions
    ):
        raise StandError("INVALID_OUTPUT")
    if processed.status == "NO_NAILS":
        if embeddings is not None:
            raise StandError("INVALID_OUTPUT")
    elif not isinstance(embeddings, PhotoEmbeddings) or (
        embeddings.photo_ordinal,
        embeddings.input_sha256,
        embeddings.region_ordinals,
    ) != (
        processed.photo_ordinal,
        processed.input_sha256,
        tuple(r.ordinal for r in processed.regions),
    ):
        raise StandError("INVALID_OUTPUT")
