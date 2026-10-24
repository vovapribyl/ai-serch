"""Bounded immutable reference exchange for a worker's complete calculation."""

import json
from dataclasses import asdict
from io import BytesIO

from PIL import Image

from product_search.search.nail_contracts import BinaryMask, ProcessedPhoto, RegionCrop, RgbImage
from product_search.search.stand_application import _verified_result
from product_search.search.stand_calculation import CalculatedPhoto, RecalculatedPhoto
from product_search.search.stand_contracts import StandError, validate_query
from product_search.search.stand_ranking import CombinationResult, Match, RankedItem, Ranking

from .replenishment_cli import _json
from .stand_runtime import VerifiedRuntime


class StandCalculationExchange:
    def __init__(
        self,
        artifacts,
        runtime,
        *,
        check_id,
        processing_id,
        photo_sha,
        catalog_photo_ids,
        embedding_revisions,
        selection=None,
    ):
        if not isinstance(runtime, VerifiedRuntime):
            raise StandError("STAND_NOT_READY")
        self.selection = selection
        self.artifacts, self.runtime = artifacts, runtime
        self.check_id, self.processing_id, self.photo_sha = check_id, processing_id, photo_sha
        self.catalog_photo_ids, self.embedding_revisions = catalog_photo_ids, embedding_revisions

    def _validate(self, calculated):
        if self.selection is not None:
            if not isinstance(calculated, RecalculatedPhoto) or calculated.outcome != "OK":
                raise StandError("INVALID_OUTPUT")
            _verified_result(calculated.results, self.catalog_photo_ids, self.selection)
            return
        if (
            not isinstance(calculated, CalculatedPhoto)
            or calculated.processed.photo_ordinal != 1
            or calculated.processed.input_sha256 != self.photo_sha
            or calculated.embedding_revisions != self.embedding_revisions
            or calculated.outcome not in ("OK", "NO_NAILS")
            or (calculated.outcome == "NO_NAILS") != (calculated.processed.status == "NO_NAILS")
        ):
            raise StandError("INVALID_OUTPUT")
        validate_query(calculated.processed, calculated.embeddings, self.processing_id)
        if calculated.outcome == "OK":
            _verified_result(calculated.results, self.catalog_photo_ids)
        elif calculated.results != ():
            raise StandError("INVALID_OUTPUT")

    def publish(self, calculated):
        self._validate(calculated)
        if self.selection is not None:
            return self._publish_value(
                {
                    "version": 1,
                    "kind": "MASK_RECALCULATION",
                    "check_id": self.check_id,
                    "processing_id": self.processing_id,
                    "photo_sha": self.photo_sha,
                    "outcome": calculated.outcome,
                    "selection_fingerprint": self.selection.fingerprint(),
                    "results": [asdict(c) for c in calculated.results],
                }
            )
        if calculated.embeddings is not None:
            payload = json.dumps(
                {"processing_id": self.processing_id, "embeddings": asdict(calculated.embeddings)},
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            if len(payload) > self.runtime.package.max_vector_bytes:
                raise StandError("RESOURCE_STOP")
        query = self.artifacts.publish_query(
            calculated.processed, calculated.embeddings, self.processing_id
        )
        value = {
            "version": 1,
            "check_id": self.check_id,
            "processing_id": self.processing_id,
            "photo_sha": self.photo_sha,
            "outcome": calculated.outcome,
            "query": query,
            "embedding_revisions": calculated.embedding_revisions,
            "results": [asdict(c) for c in calculated.results],
        }
        return self._publish_value(value)

    def _publish_value(self, value):
        payload = json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
        if len(payload) > self.runtime.package.max_wire_bytes:
            raise StandError("RESOURCE_STOP")
        return self.artifacts.publish(payload, "application/json")

    def _frame(self, ref, mode):
        payload = self.artifacts.read(ref, max_bytes=self.runtime.package.max_source_bytes)
        with Image.open(BytesIO(payload)) as image:
            if (
                image.format != "PNG"
                or image.mode != mode
                or image.width * image.height > self.runtime.package.max_pixels
            ):
                raise ValueError()
            return (BinaryMask if mode == "L" else RgbImage)(
                image.width, image.height, image.tobytes()
            )

    def read(self, ref):
        try:
            value = _json(self.artifacts.read(ref, max_bytes=self.runtime.package.max_wire_bytes))
            if (
                type(value["version"]) is not int
                or value["version"] != 1
                or value["check_id"] != self.check_id
                or value["processing_id"] != self.processing_id
                or value["photo_sha"] != self.photo_sha
            ):
                raise ValueError()
            if self.selection is not None:
                if (
                    value.get("kind") != "MASK_RECALCULATION"
                    or value["selection_fingerprint"] != self.selection.fingerprint()
                ):
                    raise ValueError()
                calculated = RecalculatedPhoto(_decode_results(value["results"]), value["outcome"])
                self._validate(calculated)
                return calculated
            revisions = tuple(tuple(pair) for pair in value["embedding_revisions"])
            if revisions != self.embedding_revisions:
                raise ValueError()
            query = value["query"]
            if (
                query["processing_id"] != self.processing_id
                or query["photo_sha"] != self.photo_sha
                or type(query["regions"]) is not list
                or len(query["regions"]) > self.runtime.package.max_regions
            ):
                raise ValueError()
            processed = ProcessedPhoto(
                1,
                self.photo_sha,
                query["status"],
                tuple(
                    RegionCrop(
                        r["ordinal"],
                        tuple(r["detector_box_xyxy"]),
                        tuple(r["crop_box_xyxy"]),
                        self._frame(r["mask_ref"], "L"),
                        self._frame(r["crop_ref"], "RGB"),
                    )
                    for r in query["regions"]
                ),
            )
            embeddings = None
            if query["vectors_ref"] is not None:
                self.artifacts.read(
                    query["vectors_ref"], max_bytes=self.runtime.package.max_vector_bytes
                )
                embeddings = self.artifacts.read_query_vectors(query, self.processing_id)
            results = _decode_results(value["results"])
            calculated = CalculatedPhoto(
                processed, embeddings, tuple(results), value["outcome"], revisions
            )
            self._validate(calculated)
            return calculated
        except Exception:  # noqa: BLE001 -- corrupted/foreign output never becomes a partial success.
            raise StandError("INVALID_OUTPUT") from None


def _decode_results(values):
    results = []
    for c in values:
        matches = []
        for m in c["matches"]:
            m["pairs"] = tuple(
                (a, b, score, tuple(tuple(x) for x in details))
                for a, b, score, details in m["pairs"]
            )
            for key in (
                "scores",
                "excluded_query",
                "excluded_candidate",
                "unmatched_query",
                "unmatched_candidate",
            ):
                m[key] = tuple(m[key])
            matches.append(Match(**m))
        rankings = tuple(
            Ranking(r["formula"], tuple(RankedItem(**i) for i in r["items"])) for r in c["rankings"]
        )
        results.append(CombinationResult(c["combination"], rankings, tuple(matches)))
    return tuple(results)
