"""Photo-check use case; persistence, execution, identities and time are ports."""

import base64
import binascii
import hashlib
import json
import math
import re
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime

from .nail_contracts import MODEL_DIMENSIONS
from .stand_calculation import CalculatedPhoto, RecalculatedPhoto
from .stand_contracts import Selection, StandError, validate_query
from .stand_ports import Execution, History
from .stand_ranking import COMBINATIONS, FORMULAS, NAMES, CombinationResult
from .stand_views import candidate_view, catalog_photos, read_combination, results_view


def _verify_selected_match(match, selection, combination):
    """Validate saved assignment identities and formula denominators without reranking."""

    def ordinals(values):
        if (
            type(values) is not tuple
            or any(type(n) is not int or n < 1 for n in values)
            or len(set(values)) != len(values)
        ):
            raise StandError("INVALID_OUTPUT")
        return set(values)

    query = set(selection.query_enabled_region_ordinals)
    overrides = dict(selection.candidate_overrides)
    excluded_q = ordinals(match.excluded_query)
    excluded_c = ordinals(match.excluded_candidate)
    unmatched_q = ordinals(match.unmatched_query)
    unmatched_c = ordinals(match.unmatched_candidate)
    if excluded_q & query or excluded_c & unmatched_c:
        raise StandError("INVALID_OUTPUT")
    paired_q, paired_c = [], []
    for pair in match.pairs:
        if type(pair) is not tuple or len(pair) != 4:
            raise StandError("INVALID_OUTPUT")
        q, c, score, details = pair
        indices = dict(COMBINATIONS)[combination]
        keys = tuple(MODEL_DIMENSIONS[i][0] for i in indices)
        if (
            type(details) is not tuple
            or len(details) != len(keys)
            or any(type(d) is not tuple or len(d) != 2 for d in details)
            or tuple(d[0] for d in details) != keys
            or any(
                type(d[1]) not in (int, float) or not math.isfinite(d[1]) or not 0 <= d[1] <= 1
                for d in details
            )
        ):
            raise StandError("INVALID_OUTPUT")
        if score != math.fsum(d[1] for d in details) / len(details):
            raise StandError("INVALID_OUTPUT")
        ordinals((q,))
        ordinals((c,))
        if type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 1:
            raise StandError("INVALID_OUTPUT")
        paired_q.append(q)
        paired_c.append(c)
    qset, cset = ordinals(tuple(paired_q)), ordinals(tuple(paired_c))
    if qset & unmatched_q or qset | unmatched_q != query or cset & (unmatched_c | excluded_c):
        raise StandError("INVALID_OUTPUT")
    if match.photo_id in overrides:
        if cset | unmatched_c != set(overrides[match.photo_id]) or excluded_c & set(
            overrides[match.photo_id]
        ):
            raise StandError("INVALID_OUTPUT")
    elif excluded_c:
        raise StandError("INVALID_OUTPUT")
    if match.status == "MATCHED":
        if not match.pairs:
            raise StandError("INVALID_OUTPUT")
        total = math.fsum(p[2] for p in match.pairs)
        expected = (total / len(query), total / len(match.pairs))
        if match.scores != expected:
            raise StandError("INVALID_OUTPUT")


def _verified_result(result, expected_photos, selection=None):
    excluded = {p for p, v in selection.candidate_overrides if not v} if selection else set()
    if (
        type(result) is not tuple
        or len(result) != 7
        or any(not isinstance(r, CombinationResult) for r in result)
        or {r.combination for r in result} != {name for name, _ in COMBINATIONS}
    ):
        raise StandError("INVALID_OUTPUT")
    for combination in result:
        if (
            len(combination.matches) != len(expected_photos)
            or {m.photo_id for m in combination.matches} != set(expected_photos)
            or any(
                m.status != ("EXCLUDED" if m.photo_id in excluded else "MATCHED")
                for m in combination.matches
            )
            or any(
                m.pairs != () or m.scores != (None, None)
                for m in combination.matches
                if m.status == "EXCLUDED"
            )
        ):
            raise StandError("INVALID_OUTPUT")
        if selection is not None:
            for match in combination.matches:
                _verify_selected_match(match, selection, combination.combination)
        if tuple(r.formula for r in combination.rankings) != FORMULAS:
            raise StandError("INVALID_OUTPUT")
        eligible = {m.product_id for m in combination.matches if m.status == "MATCHED"}
        for index, ranking in enumerate(combination.rankings):
            if {item.product_id for item in ranking.items} != eligible or tuple(
                (-item.score, item.product_id) for item in ranking.items
            ) != tuple(sorted((-item.score, item.product_id) for item in ranking.items)):
                raise StandError("INVALID_OUTPUT")
            if tuple(item.rank for item in ranking.items) != tuple(
                range(1, len(ranking.items) + 1)
            ) or len({item.product_id for item in ranking.items}) != len(ranking.items):
                raise StandError("INVALID_OUTPUT")
            for item in ranking.items:
                if (
                    type(item.score) not in (int, float)
                    or not math.isfinite(item.score)
                    or not 0 <= item.score <= 1
                    or not any(
                        m.product_id == item.product_id
                        and m.photo_id == item.photo_id
                        and m.status == "MATCHED"
                        and m.scores[index] == item.score
                        for m in combination.matches
                    )
                ):
                    raise StandError("INVALID_OUTPUT")


def _validate_completion(record, result, outcome):
    if record["state"] not in ("QUEUED", "RUNNING"):
        raise StandError("INVALID_REQUEST")
    if outcome == "OK":
        expected_photos = record.get("catalog_photo_ids")
        if type(expected_photos) is not tuple or not expected_photos:
            raise StandError("STAND_NOT_READY")
        _verified_result(
            result,
            expected_photos,
            selection_value(record.get("selection"))
            if record["kind"] == "MASK_RECALCULATION"
            else None,
        )
    elif outcome != "NO_NAILS" or result != ():
        raise StandError("INVALID_OUTPUT")


def selection_value(value):
    if isinstance(value, Selection):
        return value
    if not isinstance(value, dict):
        raise StandError("RECALCULATION_INPUTS_UNAVAILABLE")
    return Selection(
        tuple(value["query_enabled_region_ordinals"]),
        tuple((p, tuple(v)) for p, v in value["candidate_overrides"]),
    )


class StandApplication:
    def __init__(
        self,
        history: History,
        jobs: Execution,
        id_factory,
        now,
        context,
        *,
        artifacts=None,
        catalog=None,
    ):
        self.history, self.jobs = history, jobs
        self.id_factory, self.now = id_factory, now
        self.context = deepcopy(context)
        self._current = {}
        self._delete_attempts = set()
        self._hidden = set()
        self.artifacts = artifacts
        self.catalog = catalog

    def delete(self, check_id):
        if type(check_id) is not str or not check_id or len(check_id) > 512:
            raise StandError("INVALID_REQUEST")
        with self.jobs.guard:
            if self.jobs.active is not None:
                raise StandError("BUSY")
            if self.jobs.cleanup_status == "UNCONFIRMED":
                raise StandError("CLEANUP_UNCONFIRMED")
            self._delete_attempts.add(check_id)
            try:
                plan = self.history.begin_delete(check_id, current=self._current.get(check_id))
                self._current.pop(check_id, None)
                self._hidden.add(check_id)
                self._delete_attempts.discard(check_id)
                if plan is None:
                    return
                if (
                    plan.get("version") != 1
                    or plan.get("check_id") != check_id
                    or type(plan.get("assets")) is not list
                ):
                    raise StandError("DELETE_FAILED")
                for uncertain in tuple(self._delete_attempts):
                    state = self.history.deletion_state(uncertain)
                    if state not in (None, "ACTIVE", "PENDING"):
                        raise StandError("DELETE_FAILED")
                    if state != "ACTIVE":
                        self._current.pop(uncertain, None)
                        self._hidden.add(uncertain)
                    self._delete_attempts.discard(uncertain)
                protected = self.history.current_asset_refs(tuple(self._current.values()))
                for part in plan["assets"]:
                    if part["done"]:
                        continue
                    if part["scope"] != "CORPUS":
                        if self.artifacts is None:
                            raise StandError("DELETE_FAILED")
                        in_use = self.history.asset_used(part["id"], current=protected)
                        self.artifacts.release(part["id"], in_use=in_use, scope=part["scope"])
                    self.history.deletion_step(check_id, part["id"])
                self.history.finish_delete(check_id)
            except Exception:  # noqa: BLE001 -- deletion is never confirmed after an unknown storage failure.
                raise StandError("DELETE_FAILED") from None

    def history_page(self, *, root_id=None, limit=20, cursor=None):
        if (
            type(limit) is not int
            or not 1 <= limit <= 100
            or (
                root_id is not None
                and (type(root_id) is not str or not root_id or len(root_id) > 512)
            )
        ):
            raise StandError("INVALID_REQUEST")
        after = None
        if cursor is not None:
            try:
                if type(cursor) is not str or not cursor or len(cursor) > 4096:
                    raise ValueError()
                value = json.loads(
                    base64.b64decode(
                        cursor + "=" * ((-len(cursor)) % 4), altchars=b"-_", validate=True
                    )
                )
                if (
                    type(value) is not list
                    or len(value) != 4
                    or type(value[0]) is not int
                    or value[0] != 1
                    or value[1] != root_id
                    or type(value[2]) is not str
                    or type(value[3]) is not str
                    or not value[3]
                    or len(value[3]) > 512
                    or datetime.fromisoformat(value[2]).tzinfo is None
                ):
                    raise ValueError()
                after = (value[2], value[3])
            except (ValueError, TypeError, UnicodeError, binascii.Error):
                raise StandError("INVALID_REQUEST") from None
        try:
            page = self.history.page(root_id=root_id, after=after, limit=limit)
        except StandError:
            raise
        except Exception:  # noqa: BLE001 -- a failed read must not become an empty successful page.
            raise StandError("STORAGE_ERROR") from None
        page = deepcopy(page)
        next_key = page.pop("next_key")
        page["next_cursor"] = (
            None
            if next_key is None
            else base64.urlsafe_b64encode(
                json.dumps((1, root_id, *next_key), separators=(",", ":")).encode()
            )
            .decode()
            .rstrip("=")
        )
        for item in page.get("items", ()):
            with self.jobs.guard:
                current = self._current.get(item["id"])
                if current is not None:
                    for key in ("state", "outcome", "duration_ms"):
                        item[key] = current.get(key)
            ref = item.pop("photo_ref", None)
            item["thumbnail_ref"] = None
            if ref is not None and self.artifacts is not None:
                try:
                    self.artifacts.read(ref, max_bytes=20971520)
                    item["thumbnail_ref"] = ref
                except StandError:
                    pass  # Preserve the record when only its thumbnail is unavailable.
        return page

    def recover_after_restart(self):
        with self.jobs.guard:
            if (
                self.jobs.active is not None
                or self.jobs.available
                or self._current
                or getattr(self.jobs.driver, "recovery_ready", lambda: False)() is not True
            ):
                raise StandError("STAND_NOT_READY")
            try:
                interrupted = self.history.interrupt_unfinished(self.now())
                for identifier in self.history.pending_deletions():
                    try:
                        self.delete(identifier)
                    except StandError as error:
                        if error.code != "DELETE_FAILED":
                            raise
                        # Durable PENDING is retriable through DELETE; readiness remains closed.
                return interrupted
            except Exception:  # noqa: BLE001 -- a failed recovery must never authorize a new job.
                raise StandError("STORAGE_ERROR") from None

    def mask_selection(self, check_id):
        record = self.get(check_id)
        query = record.get("query")
        if query is None:
            raise StandError(
                "RESULT_NOT_READY"
                if record["state"] in ("QUEUED", "RUNNING")
                else "RECALCULATION_INPUTS_UNAVAILABLE"
            )
        selection = record.get("selection")
        selected = selection_value(selection) if query["regions"] else None
        return {
            "photo_check_id": check_id,
            "scope": "PHOTO_CHECK_ONLY",
            "corpus_version": record["corpus_version"],
            "query": {
                "available_region_ordinals": [r["ordinal"] for r in query["regions"]],
                "enabled_region_ordinals": list(selected.query_enabled_region_ordinals)
                if selected
                else [],
            },
            "candidate_overrides": [
                {"catalog_photo_id": p, "enabled_region_ordinals": list(v)}
                for p, v in selected.candidate_overrides
            ]
            if selected
            else [],
        }

    def _recalculation_inputs(self, record):
        try:
            query = record["query"]
            if (
                query["status"] != "OK"
                or query["completeness"] != "COMPLETE"
                or record["processing"] != self.context["processing"]
            ):
                raise ValueError()
            self.artifacts.read(record["photo_ref"])
            vectors = self.artifacts.read_query_vectors(query, record["processing_id"])
            snapshot = self._snapshot(record)
            photos = catalog_photos(record, snapshot)
            return vectors, photos
        except Exception:  # noqa: BLE001 -- unavailable storage/catalog ports must fail closed.
            raise StandError("RECALCULATION_INPUTS_UNAVAILABLE") from None

    def accept_recalculation(self, key, base_id, selection):
        if (
            type(key) is not str
            or not key
            or type(base_id) is not str
            or not base_id
            or not isinstance(selection, Selection)
        ):
            raise StandError("INVALID_MASK_SELECTION")
        digest = hashlib.sha256(
            json.dumps(
                ("MASK_RECALCULATION", base_id, selection.fingerprint()), separators=(",", ":")
            ).encode()
        ).hexdigest()
        with self.jobs.guard:
            try:
                previous = self.history.lookup(key)
            except Exception:  # noqa: BLE001 -- never admit a command after an unknown receipt read.
                raise StandError("STORAGE_ERROR") from None
            if previous is not None:
                if previous["deleted"]:
                    raise StandError("PHOTO_CHECK_DELETED")
                if previous["digest"] != digest:
                    raise StandError("IDEMPOTENCY_CONFLICT")
                return dict(self.get(previous["check_id"]), command_replayed=True)
            if self.jobs.cleanup_status == "UNCONFIRMED":
                raise StandError("CLEANUP_UNCONFIRMED")
            if self.jobs.active is not None:
                raise StandError("BUSY")
            if not self._ready():
                raise StandError("STAND_NOT_READY")
            if self.context.get("recalculation_ready", True) is not True:
                raise StandError("STAND_NOT_READY")
            base = self.get(base_id)
            if base["state"] != "COMPLETED" or base["outcome"] != "OK":
                raise StandError("SOURCE_CHECK_NOT_READY")
            vectors, photos = self._recalculation_inputs(base)
            selection.validate(
                vectors.region_ordinals,
                {p: tuple(r["ordinal"] for r in v["regions"]) for p, v in photos.items()},
            )
            self.jobs.check_admission()
            identifier = self.id_factory()
            record = dict(
                base,
                id=identifier,
                kind="MASK_RECALCULATION",
                parent_photo_check_id=base_id,
                state="QUEUED",
                stage="WAITING",
                outcome=None,
                created_at=self.now(),
                started_at=None,
                finished_at=None,
                elapsed_ms=None,
                duration_ms=None,
                current_model=None,
                error=None,
                selection=selection,
                history_status="SAVED",
                cleanup_status="NOT_STARTED",
                result=(),
                completeness="NONE",
            )
            command = {
                "key": key,
                "digest": digest,
                "kind": "MASK_RECALCULATION",
                "base_id": base_id,
                "check_id": identifier,
                "deleted": False,
            }
            request = {
                "kind": "MASK_RECALCULATION",
                "photo_ref": record["photo_ref"],
                "photo_sha": record["photo_sha"],
                "query": deepcopy(record["query"]),
                "processing_id": record["processing_id"],
                "corpus_version": record["corpus_version"],
                "selection": asdict(selection),
            }
            return self._publish_command(command, record, request)

    def accept_upload(self, key, payload, media_type, control=None):
        if self.artifacts is None:
            raise StandError("STAND_NOT_READY")
        if type(payload) is not bytes or not payload or len(payload) > 20971520:
            raise StandError("INVALID_PHOTO")
        if media_type not in ("image/jpeg", "image/png"):
            raise StandError("UNSUPPORTED_PHOTO_FORMAT")
        digest = hashlib.sha256(payload).hexdigest()
        return self._accept_initial(key, digest, digest, control, payload, media_type)

    def accept_initial(self, key, photo_ref, photo_sha, control=None):
        return self._accept_initial(key, photo_ref, photo_sha, control)

    def _accept_initial(self, key, photo_ref, photo_sha, control, payload=None, media_type=None):
        if (
            type(key) is not str
            or not key
            or type(photo_ref) is not str
            or not photo_ref
            or type(photo_sha) is not str
            or re.fullmatch("[0-9a-f]{64}", photo_sha) is None
            or (control is not None and type(control) is not str)
        ):
            raise StandError("INVALID_REQUEST")
        digest = hashlib.sha256(
            json.dumps(("INITIAL", photo_sha, control), separators=(",", ":")).encode()
        ).hexdigest()
        with self.jobs.guard:
            try:
                previous = self.history.lookup(key)
            except Exception:  # noqa: BLE001 -- unknown port failures must close admission or redact storage details.
                raise StandError("STORAGE_ERROR") from None
            if previous is not None:
                if previous["deleted"]:
                    raise StandError("PHOTO_CHECK_DELETED")
                if previous["digest"] != digest:
                    raise StandError("IDEMPOTENCY_CONFLICT")
                return dict(self.get(previous["check_id"]), command_replayed=True)
            if self.jobs.cleanup_status == "UNCONFIRMED":
                raise StandError("CLEANUP_UNCONFIRMED")
            if self.jobs.active is not None:
                raise StandError("BUSY")
            if not self._ready():
                raise StandError("STAND_NOT_READY")
            self.jobs.check_admission()
            if payload is not None:
                try:
                    if self.artifacts.publish(payload, media_type) != photo_ref:
                        raise StandError("STORAGE_ERROR")
                except Exception:  # noqa: BLE001 -- storage internals stay outside application errors.
                    raise StandError("STORAGE_ERROR") from None
            check_id = self.id_factory()
            record = dict(
                self.context,
                id=check_id,
                query_representation_id=check_id,
                kind="INITIAL",
                parent_photo_check_id=None,
                root_photo_check_id=check_id,
                state="QUEUED",
                stage="WAITING",
                outcome=None,
                created_at=self.now(),
                expected_source_row_input=control,
                photo_ref=photo_ref,
                photo_mime=media_type,
                photo_sha=photo_sha,
                selection=None,
                history_status="SAVED",
                cleanup_status="NOT_STARTED",
                result=(),
                completeness="NONE",
            )
            command = {
                "key": key,
                "digest": digest,
                "kind": "INITIAL",
                "base_id": None,
                "check_id": check_id,
                "deleted": False,
            }
            return self._publish_command(
                command, record, {"kind": "INITIAL", "photo_ref": photo_ref, "photo_sha": photo_sha}
            )

    def _publish_command(self, command, record, request):
        try:
            self.history.accept(command, deepcopy(record))
        except Exception:  # noqa: BLE001 -- unknown port failures must close admission or redact storage details.
            raise StandError("STORAGE_ERROR") from None
        self._current[record["id"]] = record
        try:
            self.jobs.submit(record["id"], request)
        except Exception:  # noqa: BLE001 -- a durable command must retain a factual failure receipt.
            record.update(
                state="FAILED",
                outcome="TECHNICAL_ERROR",
                finished_at=self.now(),
                cleanup_status="UNCONFIRMED",
            )
            self.jobs.cleanup_status = "UNCONFIRMED"
            try:
                self.history.save(deepcopy(record))
            except Exception:  # noqa: BLE001 -- current failure remains readable without persistence.
                record["history_status"] = "FAILED"
        return deepcopy(record)

    def get(self, check_id):
        with self.jobs.guard:
            if check_id in self._hidden:
                raise StandError("NOT_FOUND")
            if check_id in self._delete_attempts:
                try:
                    state = self.history.deletion_state(check_id)
                except Exception:  # noqa: BLE001 -- an ambiguous commit cannot resurrect an in-memory check.
                    raise StandError("STORAGE_ERROR") from None
                if state not in (None, "ACTIVE", "PENDING"):
                    raise StandError("STORAGE_ERROR")
                self._delete_attempts.discard(check_id)
                if state != "ACTIVE":
                    self._current.pop(check_id, None)
                    self._hidden.add(check_id)
                    raise StandError("NOT_FOUND")
            if check_id in self._current:
                return deepcopy(self._current[check_id])
            try:
                record = self.history.get(check_id)
            except Exception:  # noqa: BLE001 -- unknown port failures must close admission or redact storage details.
                raise StandError("STORAGE_ERROR") from None
            if record is None:
                raise StandError("NOT_FOUND")
            return deepcopy(record)

    def describe(self, check_id):
        record = self.get(check_id)
        start = record.get("started_at") or record["created_at"]
        end = record.get("finished_at") or self.now()
        elapsed = max(
            0,
            int(
                (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() * 1000
            ),
        )
        if record.get("elapsed_ms") is None:
            record["elapsed_ms"] = elapsed
        if record.get("duration_ms") is None:
            record["duration_ms"] = elapsed if record.get("finished_at") else None
        record["original_available"] = False
        if record.get("photo_ref") is not None:
            try:
                self.read_image(check_id, record["photo_ref"])
                record["original_available"] = True
            except StandError as error:
                if error.code != "NOT_FOUND":
                    raise
        query = record.get("query")
        if query is not None:
            complete = query.get("completeness") == "COMPLETE" and record["original_available"]
            selection = record.get("selection")
            enabled = (
                selection.query_enabled_region_ordinals
                if isinstance(selection, Selection)
                else (
                    selection["query_enabled_region_ordinals"]
                    if selection
                    else tuple(r["ordinal"] for r in query["regions"])
                )
            )
            for region in query["regions"]:
                region["enabled"] = region["ordinal"] in enabled
                for key in ("mask_ref", "crop_ref"):
                    try:
                        if self.artifacts is None or region.get(key) is None:
                            raise StandError("NOT_FOUND")
                        self.artifacts.read(region[key])
                    except Exception:  # noqa: BLE001 -- missing images remain explicit in the read view.
                        region[key] = None
                        complete = False
            if query["status"] == "OK":
                try:
                    self.artifacts.read_query_vectors(query, record["processing_id"])
                except Exception:  # noqa: BLE001 -- unavailable vectors cannot authorize later recalculation.
                    query["vectors_ref"] = None
                    complete = False
            query["completeness"] = "COMPLETE" if complete else "PARTIAL"
            if not complete and record["history_status"] == "SAVED":
                record["history_status"] = "PARTIAL"
        return record

    def read_image(self, check_id, asset_id):
        record = self.get(check_id)
        query_refs = {record.get("photo_ref")}
        for region in (record.get("query") or {}).get("regions", ()):
            query_refs.update((region.get("mask_ref"), region.get("crop_ref")))
        try:
            if asset_id is not None and asset_id in query_refs:
                if self.artifacts is None:
                    raise StandError("NOT_FOUND")
                return self.artifacts.read(asset_id)
            if self.catalog is not None:
                photos = catalog_photos(record, self._snapshot(record))
                corpus_refs = {p["original_ref"] for p in photos.values()}
                for p in photos.values():
                    for region in p["regions"]:
                        corpus_refs.update((region.get("mask_ref"), region.get("crop_ref")))
                if asset_id is not None and asset_id in corpus_refs:
                    return self.catalog.read_image(record["corpus_version"], asset_id)
        except Exception:  # noqa: BLE001 -- unknown or unavailable image has no public storage details.
            raise StandError("NOT_FOUND") from None
        raise StandError("NOT_FOUND")

    def _snapshot(self, record):
        if self.catalog is None:
            raise StandError("STAND_NOT_READY")
        try:
            return self.catalog.snapshot(record["corpus_version"])
        except Exception:  # noqa: BLE001 -- catalog adapter details stay private.
            raise StandError("STAND_NOT_READY") from None

    def results(self, check_id, combination):
        record = self.describe(check_id)
        part = read_combination(record, combination)
        return results_view(record, part, self._snapshot(record))

    def candidate(self, check_id, candidate_id, combination):
        record = self.describe(check_id)
        part = read_combination(record, combination)
        view = candidate_view(record, part, self._snapshot(record), candidate_id)

        def available(ref):
            if ref is None:
                return None
            try:
                payload = self.catalog.read_image(record["corpus_version"], ref)
                return ref if type(payload) is bytes and payload else None
            except Exception:  # noqa: BLE001 -- unavailable files do not hide saved match data.
                return None

        view["original_ref"] = available(view["original_ref"])
        for region in view["regions"]:
            for key in ("mask_ref", "crop_ref"):
                region[key] = available(region.get(key))
        return view

    def _ready(self):
        try:
            return (
                all(
                    self.context.get(key) is True
                    for key in ("catalog_ready", "models_ready", "storage_ready")
                )
                and self.jobs.is_ready() is True
                and not self.history.pending_deletions()
            )
        except Exception:  # noqa: BLE001 -- unknown readiness cannot authorize work.
            return False

    def status(self):
        with self.jobs.guard:
            ready = self._ready()
            active = self.jobs.active
            reason = None
            if not ready:
                reason = "STAND_NOT_READY"
            elif self.jobs.cleanup_status == "UNCONFIRMED":
                reason = "CLEANUP_UNCONFIRMED"
            elif active is not None:
                reason = "BUSY"
            else:
                try:
                    self.jobs.check_admission()
                except StandError as error:
                    reason = error.code
                    if reason == "STAND_NOT_READY":
                        ready = False
            locked = False
            if active is not None:
                try:
                    locked = self.get(active)["state"] in ("QUEUED", "RUNNING")
                except StandError:
                    locked = True
            return {
                "ready": ready,
                "can_start": reason is None,
                "block_reason": reason,
                "active_photo_check_id": active,
                "ui_locked": locked,
                "corpus": {
                    "version": self.context["corpus_version"],
                    "ready_count": len(self.context["catalog_photo_ids"]),
                },
                "models_ready": self.context.get("models_ready") is True,
                "cleanup_status": self.jobs.cleanup_status,
            }

    def _save_current(self, record):
        record["history_status"] = "SAVED"
        try:
            self.history.save(deepcopy(record))
        except Exception:  # noqa: BLE001 -- live progress remains factual after storage failure.
            record["history_status"] = "FAILED"
        self._current[record["id"]] = record
        return deepcopy(record)

    def worker_stage(self, check_id, stage):
        with self.jobs.guard:
            record = self.get(check_id)
            stages = (
                ("WAITING", "RANKING", "SAVING")
                if record["kind"] == "MASK_RECALCULATION"
                else ("WAITING", "LOCALIZATION", "EMBEDDING", "RANKING", "SAVING")
            )
            if (
                self.jobs.active not in (None, check_id)
                or record["state"] not in ("QUEUED", "RUNNING")
                or stage not in stages[1:]
                or stages.index(stage) != stages.index(record["stage"]) + 1
            ):
                raise StandError("INVALID_OUTPUT")
            record.update(state="RUNNING", stage=stage)
            record.setdefault("started_at", self.now())
            return self._save_current(record)

    def worker_failed(self, check_id, outcome):
        with self.jobs.guard:
            record = self.get(check_id)
            if record["state"] not in ("QUEUED", "RUNNING") or outcome not in (
                "REGION_COUNT_LIMIT",
                "TIMEOUT",
                "RESOURCE_STOP",
                "TECHNICAL_ERROR",
            ):
                raise StandError("INVALID_OUTPUT")
            record.update(
                state="FAILED",
                outcome=outcome,
                finished_at=self.now(),
                cleanup_status=self.jobs.cleanup_status,
                error={"code": outcome, "message": "Photo check failed"},
            )
            return self._save_current(record)

    def sync_cleanup(self, check_id):
        with self.jobs.guard:
            record = self.get(check_id)
            if record["cleanup_status"] != self.jobs.cleanup_status:
                record["cleanup_status"] = self.jobs.cleanup_status
                if record["history_status"] == "FAILED":
                    # Cleanup confirms processes only, never an earlier failed save.
                    self._current[check_id] = record
                    return deepcopy(record)
                return self._save_current(record)
            return record

    def finish_calculation(self, check_id, calculated):
        with self.jobs.guard:
            record = self.get(check_id)
            if isinstance(calculated, RecalculatedPhoto) and record["kind"] == "MASK_RECALCULATION":
                if calculated.outcome != "OK":
                    raise StandError("INVALID_OUTPUT")
                _validate_completion(record, calculated.results, calculated.outcome)
                selection = selection_value(record["selection"])
                query_ordinals = {r["ordinal"] for r in record["query"]["regions"]}
                photos = catalog_photos(record, self._snapshot(record))
                overrides = dict(selection.candidate_overrides)
                for combination in calculated.results:
                    for match in combination.matches:
                        available = {r["ordinal"] for r in photos[match.photo_id]["regions"]}
                        enabled = set(overrides.get(match.photo_id, available))
                        if (
                            set(match.excluded_query)
                            != query_ordinals - set(selection.query_enabled_region_ordinals)
                            or set(match.excluded_candidate) != available - enabled
                            or {p[1] for p in match.pairs} | set(match.unmatched_candidate)
                            != enabled
                        ):
                            raise StandError("INVALID_OUTPUT")
                record.update(state="RUNNING", stage="SAVING")
                return self._record_completion(record, calculated.results, calculated.outcome)
            if not isinstance(calculated, CalculatedPhoto) or record["kind"] != "INITIAL":
                raise StandError("INVALID_OUTPUT")
            _validate_completion(record, calculated.results, calculated.outcome)
            validate_query(calculated.processed, calculated.embeddings, record["processing_id"])
            if (
                calculated.processed.input_sha256 != record["photo_sha"]
                or calculated.processed.photo_ordinal != 1
                or (calculated.outcome == "NO_NAILS") != (calculated.processed.status == "NO_NAILS")
            ):
                raise StandError("INVALID_OUTPUT")
            profile = record.get("processing")
            if profile is None or profile.get("id") != record["processing_id"]:
                raise StandError("STAND_NOT_READY")
            aliases = dict(zip((key for key, _ in MODEL_DIMENSIONS), NAMES))
            if tuple(key for key, _ in calculated.embedding_revisions) != tuple(
                key for key, _ in MODEL_DIMENSIONS
            ):
                raise StandError("INVALID_OUTPUT")
            expected = {
                aliases[key]: (revision, dict(MODEL_DIMENSIONS)[key])
                for key, revision in calculated.embedding_revisions
            }
            actual = {
                aliases.get(model["model_key"], model["model_key"]): (
                    model["revision"],
                    model["dimension"],
                )
                for model in profile["models"]
            }
            if len(profile["models"]) != 3 or set(expected) != set(NAMES) or actual != expected:
                raise StandError("INVALID_OUTPUT")
            selection = (
                Selection(tuple(r.ordinal for r in calculated.processed.regions))
                if calculated.processed.regions
                else {"query_enabled_region_ordinals": [], "candidate_overrides": []}
            )
            record.update(state="RUNNING", stage="SAVING")
            record.setdefault("started_at", self.now())
            persist = True
            try:
                if self.artifacts is None:
                    raise StandError("STORAGE_ERROR")
                query = self.artifacts.publish_query(
                    calculated.processed, calculated.embeddings, record["processing_id"]
                )
            except Exception:  # noqa: BLE001 -- checked numeric result remains readable when query persistence fails.
                persist = False
                query = {
                    "processing_id": record["processing_id"],
                    "photo_sha": record["photo_sha"],
                    "status": calculated.processed.status,
                    "regions": [
                        {"ordinal": r.ordinal, "enabled": True, "mask_ref": None, "crop_ref": None}
                        for r in calculated.processed.regions
                    ],
                    "vectors_ref": None,
                    "completeness": "PARTIAL",
                }
            record.update(query=query, selection=selection)
            return self._record_completion(
                record, calculated.results, calculated.outcome, persist=persist
            )

    def complete(self, check_id, result, outcome="OK"):
        with self.jobs.guard:
            record = self.get(check_id)
            _validate_completion(record, result, outcome)
            return self._record_completion(record, result, outcome)

    def _record_completion(self, record, result, outcome, *, persist=True):
        record.update(
            state="COMPLETED",
            stage="FINISHED",
            outcome=outcome,
            finished_at=self.now(),
            result=result,
            completeness="COMPLETE" if outcome == "OK" else "NONE",
            history_status="SAVED",
            cleanup_status=self.jobs.cleanup_status,
        )
        if persist:
            try:
                self.history.save(deepcopy(record))
            except Exception:  # noqa: BLE001 -- a storage failure cannot discard a verified in-memory result.
                record["history_status"] = "FAILED"
        else:
            record["history_status"] = "FAILED"
        self._current[record["id"]] = record
        return deepcopy(record)
