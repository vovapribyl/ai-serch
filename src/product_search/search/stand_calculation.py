"""Reusable calculation policy, independent of the worker host and result storage."""

from dataclasses import dataclass

from .nail_contracts import (
    MODEL_DIMENSIONS,
    EmbeddingProfile,
    NailLocalization,
    NailProcessingError,
    PhotoEmbeddings,
    PhotoInput,
    ProcessedPhoto,
)
from .nail_matching import prepare_vector
from .stand_contracts import StandError
from .stand_ranking import CombinationResult, rank


@dataclass(frozen=True)
class CalculatedPhoto:
    processed: ProcessedPhoto
    embeddings: PhotoEmbeddings | None
    results: tuple[CombinationResult, ...]
    outcome: str
    embedding_revisions: tuple = ()


def calculate_initial(
    photo,
    processor,
    embedding,
    profile,
    catalog,
    corpus_version,
    report_stage,
    *,
    max_solver_states,
):
    if not isinstance(photo, PhotoInput) or not isinstance(profile, EmbeddingProfile):
        raise StandError("INVALID_REQUEST")
    if type(max_solver_states) is not int or not 0 < max_solver_states <= 16384:
        raise StandError("RESOURCE_STOP")
    report_stage("LOCALIZATION")
    processed = processor.process(photo)
    if not isinstance(processed, ProcessedPhoto) or (
        processed.photo_ordinal,
        processed.input_sha256,
    ) != (photo.photo_ordinal, photo.input_sha256):
        raise StandError("INVALID_OUTPUT")
    if len(processed.regions) > 10:
        raise StandError("REGION_COUNT_LIMIT")
    if processed.status == "NO_NAILS":
        return CalculatedPhoto(processed, None, (), "NO_NAILS", profile.revisions)
    report_stage("EMBEDDING")
    crops = tuple(region.rgb_crop for region in processed.regions)
    vectors = []
    for key, dimension in MODEL_DIMENSIONS:
        rows = embedding.encode(key, crops, profile)
        try:
            if (
                type(rows) is not tuple
                or len(rows) != len(crops)
                or any(type(row) is not tuple for row in rows)
            ):
                raise ValueError()
            for row in rows:
                prepare_vector(row, dimension)
        except (NailProcessingError, ValueError, TypeError):
            raise StandError("INVALID_OUTPUT") from None
        vectors.append((key, rows))
    query = PhotoEmbeddings(
        photo.photo_ordinal,
        photo.input_sha256,
        tuple(r.ordinal for r in processed.regions),
        tuple(vectors),
    )
    report_stage("RANKING")
    products = iter(catalog.iter_products(corpus_version))
    try:
        results = rank(query, products, max_states=max_solver_states)
    finally:
        close = getattr(products, "close", None)
        if close is not None:
            close()
    return CalculatedPhoto(processed, query, results, "OK", profile.revisions)


class StandLocalization:
    """Reject excessive regions before the shared processor constructs any crops."""

    def __init__(self, delegate):
        self.delegate = delegate

    def localize(self, image, profile):
        result = self.delegate.localize(image, profile)
        if not isinstance(result, NailLocalization):
            raise StandError("INVALID_OUTPUT")
        if len(result.regions) > 10:
            raise StandError("REGION_COUNT_LIMIT")
        return result


@dataclass(frozen=True)
class RecalculatedPhoto:
    results: tuple[CombinationResult, ...]
    outcome: str = "OK"


def calculate_recalculation(
    query, catalog, corpus_version, selection, report_stage, *, max_solver_states=16384
):
    report_stage("RANKING")
    products = iter(catalog.iter_products(corpus_version))
    try:
        return RecalculatedPhoto(rank(query, products, selection, max_states=max_solver_states))
    finally:
        close = getattr(products, "close", None)
        if close is not None:
            close()
