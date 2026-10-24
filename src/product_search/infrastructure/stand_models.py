"""Stand composition of existing crop/model ports; construction imports no SDK."""

import hashlib
import json
import re
import warnings
from io import BytesIO
from time import monotonic
from uuid import uuid4

from PIL import Image, ImageOps

from product_search.search.nail_contracts import (
    DecodeProfile,
    EmbeddingProfile,
    LocalizationProfile,
    PhotoInput,
    RgbImage,
)
from product_search.search.nail_image_processor import NailImageProcessor
from product_search.search.stand_application import selection_value
from product_search.search.stand_calculation import (
    StandLocalization,
    calculate_initial,
    calculate_recalculation,
)
from product_search.search.stand_contracts import StandError

from .nail_ml_adapters import NailEmbeddingAdapter
from .nail_native_bindings import native_factories
from .stand_jobs import _finite
from .stand_runtime import VerifiedRuntime


class _Source:
    def __init__(self, artifacts, handle, ref, check):
        self.artifacts, self.handle, self.ref, self.check = artifacts, handle, ref, check

    def read_rgb(self, photo, profile):
        self.check()
        if photo.source_ref != self.handle or photo.input_sha256 != self.ref:
            raise StandError("INVALID_PHOTO")
        payload = self.artifacts.read(self.ref, max_bytes=profile.max_source_bytes)
        if hashlib.sha256(payload).hexdigest() != photo.input_sha256:
            raise StandError("INVALID_PHOTO")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(BytesIO(payload)) as image:
                    if (
                        image.format not in ("JPEG", "PNG")
                        or getattr(image, "n_frames", 1) != 1
                        or image.width * image.height > profile.max_decoded_pixels
                    ):
                        raise StandError("INVALID_PHOTO")
                    image.verify()
                with Image.open(BytesIO(payload)) as raw:
                    image = ImageOps.exif_transpose(raw)
                    if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                        foreground = image.convert("RGBA")
                        image = Image.new("RGBA", image.size, "white")
                        image.alpha_composite(foreground)
                    image = image.convert("RGB")
                    result = RgbImage(image.width, image.height, image.tobytes())
        except (
            OSError,
            ValueError,
            SyntaxError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ):
            raise StandError("INVALID_PHOTO") from None
        self.check()
        return result


class StandModelCalculator:
    def __init__(
        self,
        *,
        runtime,
        artifacts,
        catalog,
        corpus_version,
        model_root,
        models,
        decode_profile,
        localization_profile,
        localization,
        permit,
        observe,
        clock=monotonic,
        importer=None,
        verifier=None,
    ):
        if (
            not isinstance(runtime, VerifiedRuntime)
            or not isinstance(decode_profile, DecodeProfile)
            or not isinstance(localization_profile, LocalizationProfile)
            or decode_profile.max_source_bytes > runtime.package.max_source_bytes
            or decode_profile.max_decoded_pixels > runtime.package.max_pixels
            or type(corpus_version) is not str
            or not corpus_version
            or not all(callable(c) for c in (permit, observe, clock))
        ):
            raise StandError("STAND_NOT_READY")
        self.runtime, self.artifacts, self.catalog = runtime, artifacts, catalog
        self.corpus_version, self.decode, self.local_profile = (
            corpus_version,
            decode_profile,
            localization_profile,
        )
        self.localization, self.permit, self.observe, self.clock = (
            localization,
            permit,
            observe,
            clock,
        )
        self.profile = EmbeddingProfile(tuple((m.model_key, m.revision) for m in models))
        self.embedding = NailEmbeddingAdapter(
            native_factories(
                model_root, models, permit=permit, importer=importer, verifier=verifier
            )
        )

    def __call__(self, command, report_stage):
        if (
            type(command) is not dict
            or command.get("kind") != "INITIAL"
            or type(command.get("photo_ref")) is not str
            or re.fullmatch("[0-9a-f]{64}", command["photo_ref"]) is None
            or command["photo_ref"] != command.get("photo_sha")
        ):
            raise StandError("INVALID_REQUEST")
        started = self.clock()
        package = self.runtime.package

        def check():
            _check_runtime(package, self.permit, self.observe, self.clock, started)

        outer = self

        class Localization:
            def localize(self, image, profile):
                check()
                value = outer.localization.localize(image, profile)
                check()
                return value

        class Embedding:
            def encode(self, key, crops, profile):
                check()
                value = outer.embedding.encode(key, crops, profile)
                if (
                    len(json.dumps(value, allow_nan=False, separators=(",", ":")).encode())
                    > package.max_vector_bytes
                ):
                    raise StandError("RESOURCE_STOP")
                check()
                return value

        handle = uuid4().hex
        source = _Source(self.artifacts, handle, command["photo_ref"], check)
        processor = NailImageProcessor(
            source,
            StandLocalization(Localization()),
            self.decode,
            self.local_profile,
            package.max_regions,
        )
        result = calculate_initial(
            PhotoInput(1, handle, command["photo_sha"]),
            processor,
            Embedding(),
            self.profile,
            self.catalog,
            self.corpus_version,
            report_stage,
            max_solver_states=16384,
        )
        check()
        return result


def _check_runtime(package, permit, observe, clock, started):
    if permit() is not True:
        raise StandError("STAND_NOT_READY")
    now = clock()
    if not _finite(started) or not _finite(now) or now < started:
        raise StandError("RESOURCE_STOP")
    if now - started >= package.overall_seconds - package.cleanup_reserve_seconds:
        raise StandError("TIMEOUT")
    try:
        sample = observe()
        now = clock()
        timestamp, rss, mps = (sample[k] for k in ("timestamp", "rss", "mps"))
        if (
            not all(_finite(v) for v in (now, timestamp, rss, mps))
            or not 0 <= now - timestamp <= package.observation_max_age_seconds
            or not 0 <= rss <= package.rss_ceiling_bytes
            or not 0 <= mps <= package.mps_ceiling_bytes
        ):
            raise ValueError()
    except Exception:  # noqa: BLE001 -- unknown host/device observations close native admission.
        raise StandError("RESOURCE_STOP") from None
    if now - started >= package.overall_seconds - package.cleanup_reserve_seconds:
        raise StandError("TIMEOUT")


class StandVectorCalculator:
    """Saved vectors only: shares the native guard, never constructs an SDK binding."""

    def __init__(
        self,
        *,
        runtime,
        artifacts,
        catalog,
        corpus_version,
        processing_id,
        permit,
        observe,
        clock=monotonic,
    ):
        if not isinstance(runtime, VerifiedRuntime):
            raise StandError("STAND_NOT_READY")
        self.runtime, self.artifacts, self.catalog = runtime, artifacts, catalog
        self.corpus_version, self.processing_id = corpus_version, processing_id
        self.permit, self.observe, self.clock = permit, observe, clock

    def __call__(self, command, report_stage):
        if (
            type(command) is not dict
            or command.get("kind") != "MASK_RECALCULATION"
            or command.get("processing_id") != self.processing_id
            or command.get("corpus_version") != self.corpus_version
            or command.get("photo_sha") != command.get("query", {}).get("photo_sha")
            or command.get("query", {}).get("processing_id") != self.processing_id
        ):
            raise StandError("INVALID_REQUEST")
        started = self.clock()

        def check():
            _check_runtime(self.runtime.package, self.permit, self.observe, self.clock, started)

        check()
        selection = selection_value(command["selection"])
        self.artifacts.read(
            command["query"]["vectors_ref"], max_bytes=self.runtime.package.max_vector_bytes
        )
        query = self.artifacts.read_query_vectors(command["query"], self.processing_id)
        outer = self

        class Catalog:
            def iter_products(self, version):
                products = iter(outer.catalog.iter_products(version))
                try:
                    for product in products:
                        check()
                        yield product
                        check()
                finally:
                    close = getattr(products, "close", None)
                    if close is not None:
                        close()

        calculated = calculate_recalculation(
            query, Catalog(), self.corpus_version, selection, report_stage
        )
        check()
        return calculated
