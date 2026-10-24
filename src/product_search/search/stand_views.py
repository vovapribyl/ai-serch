"""Pure projections of saved results and a pinned catalog; no ranking or IO."""

import math
import re

from .nail_contracts import MODEL_DIMENSIONS
from .stand_contracts import Selection, StandError
from .stand_ranking import COMBINATIONS, FORMULAS, NAMES


def selection_overrides(record):
    selection = record.get("selection")
    if selection is None:
        return {}
    if isinstance(selection, Selection):
        return dict(selection.candidate_overrides)
    return {photo_id: tuple(ordinals) for photo_id, ordinals in selection["candidate_overrides"]}


def catalog_photos(record, snapshot):
    try:
        photos = snapshot["photos"]
        if snapshot["version"] != record["corpus_version"]:
            raise ValueError()
        if {p["photo_id"] for p in photos} != set(record["catalog_photo_ids"]):
            raise ValueError()
        if len({p["photo_id"] for p in photos}) != len(photos) or len(
            {p["candidate_id"] for p in photos}
        ) != len(photos):
            raise ValueError()
        for p in photos:
            if any(
                type(p[k]) is not int or p[k] <= 0
                for k in ("product_id", "source_row", "photo_ordinal")
            ):
                raise ValueError()
            if not all(type(p[k]) is str and p[k] for k in ("photo_id", "candidate_id")):
                raise ValueError()
            ordinals = tuple(x["ordinal"] for x in p["regions"])
            if ordinals != tuple(range(1, len(ordinals) + 1)) or not 1 <= len(ordinals) <= 10:
                raise ValueError()
            if snapshot["source_states"].get(p["source_row"]) != "READY":
                raise ValueError()
        return {p["photo_id"]: p for p in photos}
    except (KeyError, TypeError, ValueError):
        raise StandError("STAND_NOT_READY") from None


def selected_photos(record, photos):
    overrides = selection_overrides(record)
    if set(overrides) - photos.keys():
        raise StandError("INVALID_OUTPUT")
    return {
        key: p
        for key, p in photos.items()
        if overrides.get(key, tuple(x["ordinal"] for x in p["regions"]))
    }


def expected_control(record, snapshot, photos, selected):
    value = record.get("expected_source_row_input")
    source = None
    if value is None or not value.strip():
        status = "NOT_PROVIDED"
    elif not re.fullmatch("[0-9]+", value.strip()) or len(value.strip()) > 18 or int(value) <= 0:
        status = "INVALID"
    else:
        source = int(value)
        status = snapshot["source_states"].get(source, "UNKNOWN")
        if status == "READY":
            products = {p["product_id"] for p in photos.values() if p["source_row"] == source}
            if not products:
                raise StandError("STAND_NOT_READY")
            if not products & {p["product_id"] for p in selected.values()}:
                status = "EXCLUDED_FROM_CHECK"
    messages = {
        "NOT_PROVIDED": None,
        "READY": None,
        "INVALID": "Укажите положительный номер строки.",
        "UNKNOWN": "Строка отсутствует в снимке корпуса.",
        "DEFERRED": "Фотография отложена и не участвует в поиске.",
        "NO_NAILS": "На фотографии не найдены области.",
        "EXCLUDED_FROM_CHECK": "Товар исключён сохранённым выбором областей.",
    }
    if status not in messages:
        raise StandError("STAND_NOT_READY")
    return {"input": value, "source_row": source, "status": status, "message": messages[status]}


def read_combination(record, combination):
    if combination not in {name for name, _ in COMBINATIONS}:
        raise StandError("INVALID_REQUEST")
    if record["state"] in ("QUEUED", "RUNNING"):
        raise StandError("RESULT_NOT_READY")
    part = next((p for p in record.get("result", ()) if p.combination == combination), None)
    if part is None or not (part.rankings or part.matches):
        raise StandError("RESULT_UNAVAILABLE")
    return part


def whole_order(order, photos, selected):
    eligible = {p["product_id"] for p in selected.values()}
    items = order.items
    if order.formula not in FORMULAS or len(items) != len(eligible):
        return False
    if {i.product_id for i in items} != eligible or tuple(i.rank for i in items) != tuple(
        range(1, len(items) + 1)
    ):
        return False
    if any(
        type(i.score) not in (int, float)
        or not math.isfinite(i.score)
        or not 0 <= i.score <= 1
        or i.photo_id not in selected
        or photos[i.photo_id]["product_id"] != i.product_id
        for i in items
    ):
        return False
    return tuple((-i.score, i.product_id) for i in items) == tuple(
        sorted((-i.score, i.product_id) for i in items)
    )


def results_view(record, part, snapshot):
    photos = catalog_photos(record, snapshot)
    selected = selected_photos(record, photos)
    expected = expected_control(record, snapshot, photos, selected)
    expected_products = {
        p["product_id"] for p in photos.values() if p["source_row"] == expected["source_row"]
    }
    rankings = []
    missing = [
        "SAVED_PART_UNAVAILABLE"
        for p in record.get("missing_parts", ())
        if p.get("combination", part.combination) == part.combination
    ]
    for order in part.rankings:
        if not whole_order(order, photos, selected):
            missing.append("RANKING_" + order.formula)
            continue
        rankings.append(
            {
                "formula": order.formula,
                "expected_rank": next(
                    (i.rank for i in order.items if i.product_id in expected_products), None
                )
                if expected["status"] == "READY"
                else None,
                "items": [
                    {
                        "rank": i.rank,
                        "candidate_id": photos[i.photo_id]["candidate_id"],
                        "source_row": photos[i.photo_id]["source_row"],
                        "score": i.score,
                        "photo_ref": photos[i.photo_id]["original_ref"],
                    }
                    for i in order.items[:10]
                ],
            }
        )
    if {o["formula"] for o in rankings} != set(FORMULAS) or len(rankings) != 2:
        missing.append("RANKINGS_INCOMPLETE")
    matches = [
        m
        for m in part.matches
        if m.photo_id in photos and photos[m.photo_id]["product_id"] == m.product_id
    ]
    if len(matches) != len(photos) or {m.photo_id for m in matches} != set(photos):
        missing.append("MATCHES_INCOMPLETE")
    if not rankings and not matches:
        raise StandError("RESULT_UNAVAILABLE")
    partial = record["completeness"] != "COMPLETE" or bool(missing)
    count = len({p["product_id"] for p in selected.values()})
    view = {
        "photo_check_id": record["id"],
        "combination": part.combination,
        "corpus_version": record["corpus_version"],
        "outcome": record.get("outcome"),
        "candidate_count": count,
        "expected": expected,
        "history_status": record["history_status"],
        "rankings": rankings,
        "available_matches": [
            {"candidate_id": photos[m.photo_id]["candidate_id"], "catalog_photo_id": m.photo_id}
            for m in matches
        ],
        "completeness": "PARTIAL" if partial else "COMPLETE",
        "ranking_status": "PARTIAL"
        if partial
        else ("COMPLETE" if count >= 10 else "INSUFFICIENT_CANDIDATES"),
    }
    if partial:
        view.update(
            missing_parts=sorted(set(missing or ["SAVED_RESULT_INCOMPLETE"])),
        )
    return view


def candidate_view(record, part, snapshot, candidate_id):
    photos = catalog_photos(record, snapshot)
    entry = next((p for p in photos.values() if p["candidate_id"] == candidate_id), None)
    if entry is None:
        raise StandError("NOT_FOUND")
    match = next(
        (
            m
            for m in part.matches
            if m.photo_id == entry["photo_id"] and m.product_id == entry["product_id"]
        ),
        None,
    )
    if match is None:
        raise StandError("RESULT_UNAVAILABLE")
    aliases = dict(zip((key for key, _ in MODEL_DIMENSIONS), NAMES))
    return {
        "photo_check_id": record["id"],
        "candidate_id": candidate_id,
        "source_row": entry["source_row"],
        "catalog_photo_id": entry["photo_id"],
        "match_status": match.status,
        "combination": part.combination,
        "original_ref": entry["original_ref"],
        "regions": [
            dict(region, enabled=region["ordinal"] not in match.excluded_candidate)
            for region in entry["regions"]
        ],
        "pairs": [
            {
                "query_region": q,
                "candidate_region": c,
                "similarity": score,
                "per_model_similarity": {aliases[k]: v for k, v in models},
            }
            for q, c, score, models in match.pairs
        ],
        "excluded_query_regions": list(match.excluded_query),
        "excluded_candidate_regions": list(match.excluded_candidate),
        "unmatched_query_regions": list(match.unmatched_query),
        "unmatched_candidate_regions": list(match.unmatched_candidate),
        "scores": dict(zip(FORMULAS, match.scores)),
    }
