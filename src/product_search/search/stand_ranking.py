"""Full frozen orders from saved vectors, preserving original region identities."""

import math
from dataclasses import dataclass
from itertools import combinations

from .nail_contracts import MODEL_DIMENSIONS, PhotoEmbeddings
from .nail_matching import assignment, prepare_vector
from .stand_contracts import Selection, StandError

NAMES = ("openclip", "dinov2", "siglip2")
COMBINATIONS = tuple(
    (("_".join(NAMES[i] for i in indices)), indices)
    for size in (1, 2, 3)
    for indices in combinations(range(3), size)
)
FORMULAS = ("all_query_regions", "assigned_pairs")


@dataclass(frozen=True)
class RankedItem:
    rank: int
    product_id: int
    photo_id: str
    score: float


@dataclass(frozen=True)
class Ranking:
    formula: str
    items: tuple[RankedItem, ...]


@dataclass(frozen=True)
class Match:
    product_id: int
    photo_id: str
    status: str
    pairs: tuple
    scores: tuple
    excluded_query: tuple
    excluded_candidate: tuple
    unmatched_query: tuple
    unmatched_candidate: tuple


@dataclass(frozen=True)
class CombinationResult:
    combination: str
    rankings: tuple[Ranking, ...]
    matches: tuple[Match, ...]


def _normalize(photo):
    if not isinstance(photo, PhotoEmbeddings) or len(photo.region_ordinals) > 10:
        raise StandError("INVALID_OUTPUT")
    return tuple(
        tuple(prepare_vector(row, dimension) for row in rows)
        for (_, rows), (_, dimension) in zip(photo.vectors, MODEL_DIMENSIONS)
    )


def rank(query, products, selection=None, max_states=16384):
    if type(max_states) is not int or not 0 < max_states <= 16384:
        raise StandError("RESOURCE_STOP")
    selection = selection if selection is not None else Selection(query.region_ordinals)
    if not set(selection.query_enabled_region_ordinals) <= set(query.region_ordinals):
        raise StandError("INVALID_MASK_SELECTION")
    seen_products = set()
    photo_order = {}
    candidate_ordinals = {}
    overrides = dict(selection.candidate_overrides)
    qord = tuple(n for n in query.region_ordinals if n in selection.query_enabled_region_ordinals)
    excluded_q = tuple(n for n in query.region_ordinals if n not in qord)
    qnorm = _normalize(query)
    matches = {name: [] for name, _ in COMBINATIONS}
    # One pass over candidates computes per-model matrices once for all combinations.
    for product in products:
        if product.product_record_id in seen_products:
            raise StandError("INVALID_OUTPUT")
        seen_products.add(product.product_record_id)
        for photo in product.photos:
            if photo.photo_id in photo_order:
                raise StandError("INVALID_OUTPUT")
            photo_order[photo.photo_id] = photo.embeddings.photo_ordinal
            candidate_ordinals[photo.photo_id] = photo.embeddings.region_ordinals
            if not set(overrides.get(photo.photo_id, ())) <= set(photo.embeddings.region_ordinals):
                raise StandError("INVALID_MASK_SELECTION")
            cnorm = _normalize(photo.embeddings)
            original = photo.embeddings.region_ordinals
            cord = tuple(n for n in original if n in overrides.get(photo.photo_id, original))
            excluded_c = tuple(n for n in original if n not in cord)
            if not cord:
                for name, _ in COMBINATIONS:
                    matches[name].append(
                        Match(
                            product.product_record_id,
                            photo.photo_id,
                            "EXCLUDED",
                            (),
                            (None, None),
                            excluded_q,
                            excluded_c,
                            qord,
                            (),
                        )
                    )
                continue
            matrices = tuple(
                tuple(
                    tuple(
                        (
                            max(
                                -1.0,
                                min(
                                    1.0,
                                    math.fsum(
                                        a * b for a, b in zip(qmodel[qi - 1], cmodel[ci - 1])
                                    ),
                                ),
                            )
                            + 1
                        )
                        / 2
                        for ci in cord
                    )
                    for qi in qord
                )
                for qmodel, cmodel in zip(qnorm, cnorm)
            )
            for name, indices in COMBINATIONS:
                scores = tuple(
                    tuple(
                        math.fsum(matrices[k][i][j] for k in indices) / len(indices)
                        for j in range(len(cord))
                    )
                    for i in range(len(qord))
                )
                assigned = assignment(scores, max_states)
                pairs = tuple(
                    (
                        qord[i],
                        cord[j - 1],
                        scores[i][j - 1],
                        tuple((MODEL_DIMENSIONS[k][0], matrices[k][i][j - 1]) for k in indices),
                    )
                    for i, j in enumerate(assigned)
                    if j is not None
                )
                total = math.fsum(p[2] for p in pairs)
                matches[name].append(
                    Match(
                        product.product_record_id,
                        photo.photo_id,
                        "MATCHED",
                        pairs,
                        (total / len(qord), total / len(pairs)),
                        excluded_q,
                        excluded_c,
                        tuple(n for n in qord if n not in {p[0] for p in pairs}),
                        tuple(n for n in cord if n not in {p[1] for p in pairs}),
                    )
                )
    result = []
    selection.validate(query.region_ordinals, candidate_ordinals)
    for name, _ in COMBINATIONS:
        rankings = []
        for index, formula in enumerate(FORMULAS):
            best = {}
            for match in matches[name]:
                if match.status == "EXCLUDED":
                    continue
                key = (-match.scores[index], photo_order[match.photo_id])
                old = best.get(match.product_id)
                if old is None or key < (-old.scores[index], photo_order[old.photo_id]):
                    best[match.product_id] = match
            ordered = sorted(best.values(), key=lambda m: (-m.scores[index], m.product_id))
            rankings.append(
                Ranking(
                    formula,
                    tuple(
                        RankedItem(i, m.product_id, m.photo_id, m.scores[index])
                        for i, m in enumerate(ordered, 1)
                    ),
                )
            )
        result.append(CombinationResult(name, tuple(rankings), tuple(matches[name])))
    return tuple(result)
