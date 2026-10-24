"""Loopback-only UI fixture: synthetic pixels/vectors and in-memory history; no SDK/DB/corpus."""

import hashlib
import os
import tempfile
import threading
import time
from copy import deepcopy
from dataclasses import replace
from datetime import datetime
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi.responses import HTMLResponse, Response
from PIL import Image, ImageDraw

from product_search.infrastructure.stand_repository import _current_refs
from product_search.search.nail_contracts import (
    BinaryMask,
    LocalizedRegion,
    NailLocalization,
    PhotoInput,
    RgbImage,
)
from product_search.search.nail_image_processor import NailImageProcessor
from product_search.search.stand_application import selection_value
from product_search.search.stand_calculation import calculate_recalculation
from product_search.search.stand_contracts import StandError
from product_search.search.stand_ranking import rank
from tests.helpers.stand_fixtures import product
from tests.test_stand_api import setup as http_setup
from tests.test_stand_calculation import run
from tests.test_stand_calculation import setup as calculation_setup
from tests.test_stand_views import Catalog


def history_page(records, *, root_id, after, limit):
    """In-memory fixture for the production history use case; never calculates."""

    def position(at, key):
        return (-datetime.fromisoformat(at).timestamp(), key)

    grouped = {}
    for row in records.values():
        grouped.setdefault(row["root_photo_check_id"], []).append(row)
    if root_id is None:
        rows = [
            {
                "root_photo_check_id": key,
                "root_deleted": not any(r["id"] == key for r in values),
                "check_count": len(values),
                "latest_created_at": max(r["created_at"] for r in values),
            }
            for key, values in grouped.items()
        ]
        fields = ("latest_created_at", "root_photo_check_id")
        shape = {"groups": None}
    else:
        values = grouped.get(root_id)
        if not values:
            raise StandError("NOT_FOUND")
        rows = [
            {
                k: r.get(k)
                for k in (
                    "id",
                    "kind",
                    "parent_photo_check_id",
                    "root_photo_check_id",
                    "created_at",
                    "state",
                    "outcome",
                    "expected_source_row_input",
                    "duration_ms",
                    "photo_ref",
                )
            }
            for r in values
        ]
        fields = ("created_at", "id")
        shape = {
            "group": {
                "root_photo_check_id": root_id,
                "root_deleted": not any(r["id"] == root_id for r in values),
                "check_count": len(values),
            },
            "items": None,
        }
    rows.sort(key=lambda row: position(*(row[k] for k in fields)))
    if after is not None:
        rows = [row for row in rows if position(*(row[k] for k in fields)) > position(*after)]
    selected = rows[:limit]
    shape["groups" if root_id is None else "items"] = selected
    shape["next_key"] = tuple(selected[-1][k] for k in fields) if len(rows) > limit else None
    return shape


def seed_history(app, source_file):
    app.accept_upload("history-fixture-seed", source_file.read_bytes(), "image/png", "118")
    source = deepcopy(next(iter(app.history.records.values())))
    app._current.clear()
    app.history.records.clear()
    for group in range(24):
        root = f"fixture-group-{group:02}"
        for index in range(23 if group == 0 else 1):
            identifier = f"fixture-variant-{index:02}" if group == 0 else root
            if os.environ.get("STAND_UI_DELETE_SEED") == "1" and group == 0 and index == 0:
                identifier = root
            row = deepcopy(source)
            row.update(
                id=identifier,
                kind="MASK_RECALCULATION" if identifier != root else "INITIAL",
                root_photo_check_id=root,
                parent_photo_check_id=root if identifier != root else None,
                query_representation_id="fixture-query-" + root,
                created_at="2026-10-23T10:00:00Z" if group == 0 else "2026-10-22T10:00:00Z",
            )
            if group in (1, 2):
                row.update(
                    state="FAILED" if group == 1 else "INTERRUPTED",
                    outcome="TIMEOUT" if group == 1 else "RESTART_INTERRUPTED",
                    result=(),
                    completeness="NONE",
                    error={
                        "code": "TIMEOUT" if group == 1 else "RESTART_INTERRUPTED",
                        "message": "Синтетический пример ошибки или перезапуска",
                    },
                )
            if group == 3:
                row["photo_ref"] = None
                row["query"]["completeness"] = "PARTIAL"
                row.update(
                    history_status="PARTIAL",
                    completeness="PARTIAL",
                    missing_parts=[{"kind": "ORIGINAL"}],
                )
            app.history.records[identifier] = row


def make_fixture(root):
    root.chmod(0o700)
    client, app, _files = http_setup.__wrapped__(root)
    api = client.app
    api.state.fixture_app = app
    app.id_factory = lambda: uuid4().hex
    app.catalog = Catalog(18)
    app.context["catalog_photo_ids"] = tuple(str(i) for i in range(1, 19))
    picture = Image.new("RGB", (240, 320), "#f5e6df")
    draw = ImageDraw.Draw(picture)
    for x, y, color in [(30, 85, "#d894a7"), (95, 45, "#ad718f"), (160, 100, "#e1abb8")]:
        draw.rounded_rectangle((x, y, x + 45, y + 140), radius=22, fill=color)
        draw.arc((x + 4, y + 5, x + 41, y + 50), 180, 360, fill="white", width=5)
    raw = BytesIO()
    picture.save(raw, format="PNG")
    payload = raw.getvalue()
    mask = Image.new("L", picture.size, 0)
    ImageDraw.Draw(mask).ellipse((60, 80, 180, 240), fill=255)
    mask_bytes = BytesIO()
    mask.save(mask_bytes, format="PNG")
    crop = Image.new("RGB", picture.size, "white")
    crop.paste(picture, mask=mask)
    crop_bytes = BytesIO()
    crop.save(crop_bytes, format="PNG")
    images = {"fixture-mask": mask_bytes.getvalue(), "fixture-crop": crop_bytes.getvalue()}
    app.catalog.photos = tuple(
        dict(
            photo, regions=({"ordinal": 1, "mask_ref": "fixture-mask", "crop_ref": "fixture-crop"},)
        )
        for photo in app.catalog.photos
    )
    app.catalog.read_image = lambda version, ref: images.get(ref, payload)
    app.catalog.iter_products = lambda version: iter(product(i) for i in range(1, 19))
    previous = app.jobs.submit

    def complete(check_id, request):
        try:
            if request.get("kind") == "MASK_RECALCULATION":
                result = calculate_recalculation(
                    app.artifacts.read_query_vectors(request["query"], request["processing_id"]),
                    app.catalog,
                    request["corpus_version"],
                    selection_value(request["selection"]),
                    lambda stage: app.worker_stage(check_id, stage),
                )
                time.sleep(0 if os.environ.get("STAND_UI_HISTORY_SEED") == "1" else 1)
                app.worker_stage(check_id, "SAVING")
                app.finish_calculation(check_id, result)
                return
            for stage in ("LOCALIZATION", "EMBEDDING", "RANKING"):
                app.worker_stage(check_id, stage)
                time.sleep(1)
            source = calculation_setup.__wrapped__()
            source.photo = PhotoInput(1, "a" * 32, request["photo_sha"])

            class Images:
                def read_rgb(self, photo, profile):
                    with Image.open(BytesIO(_files.read(request["photo_ref"]))) as decoded:
                        rgb = decoded.convert("RGB")
                        return RgbImage(rgb.width, rgb.height, rgb.tobytes())

            class Localizer:
                def localize(self, image, profile):
                    mask = Image.new("L", (image.width, image.height), 0)
                    ImageDraw.Draw(mask).ellipse(
                        (
                            image.width // 4,
                            image.height // 4,
                            image.width * 3 // 4,
                            image.height * 3 // 4,
                        ),
                        fill=255,
                    )
                    region = LocalizedRegion(
                        1,
                        "nail",
                        0.9,
                        (0.0, 0.0, float(image.width), float(image.height)),
                        BinaryMask(image.width, image.height, mask.tobytes()),
                    )
                    return NailLocalization("OK", (region,))

            source.processor = NailImageProcessor(
                Images(),
                Localizer(),
                source.processor.decode_profile,
                source.processor.localization_profile,
                10,
            )
            calculated = run(source)
            calculated = replace(
                calculated, results=rank(calculated.embeddings, (product(i) for i in range(1, 19)))
            )
            app.finish_calculation(check_id, calculated)
        finally:
            with app.jobs.guard:
                app.jobs.active = None
                app.jobs.cleanup_status = "CONFIRMED"
                app.sync_cleanup(check_id)

    def submit(check_id, request):
        previous(check_id, request)
        if os.environ.get("STAND_UI_HISTORY_SEED") == "1":
            complete(check_id, request)
        else:
            threading.Thread(target=complete, args=(check_id, request), daemon=True).start()

    app.jobs.submit = submit
    app.history.page = lambda **kwargs: history_page(app.history.records, **kwargs)
    plans = {}

    def begin_delete(identifier, *, current=None):
        if identifier in plans:
            return deepcopy(plans[identifier])
        record = app.history.records.get(identifier)
        if record is None:
            return None
        last = not any(
            r["id"] != identifier and r["root_photo_check_id"] == record["root_photo_check_id"]
            for r in app.history.records.values()
        )
        plans[identifier] = {
            "version": 1,
            "check_id": identifier,
            "assets": [
                {"id": ref, "scope": "STAND", "done": False}
                for ref in sorted(_current_refs(record, query_refs=last))
            ],
        }
        app.history.records.pop(identifier)
        for command in app.history.commands.values():
            if command["check_id"] == identifier:
                command["deleted"] = True
        return deepcopy(plans[identifier])

    def step(identifier, ref):
        next(p for p in plans[identifier]["assets"] if p["id"] == ref)["done"] = True

    def finish(identifier):
        assert all(p["done"] for p in plans[identifier]["assets"])
        plans.pop(identifier)

    app.history.begin_delete = begin_delete
    app.history.deletion_state = lambda identifier: (
        "PENDING"
        if identifier in plans
        else "ACTIVE"
        if identifier in app.history.records
        else None
    )
    app.history.pending_deletions = lambda: tuple(plans)
    app.history.current_asset_refs = lambda records: frozenset(
        ref for record in records for ref in _current_refs(record)
    )
    app.history.asset_used = lambda ref, current=(): (
        ref in current or any(ref in _current_refs(r) for r in app.history.records.values())
    )
    app.history.deletion_step = step
    app.history.finish_delete = finish
    if os.environ.get("STAND_UI_DELETE_FAIL_ONCE") == "1":
        release = app.artifacts.release
        attempted = []

        def failing_release(ref, **kwargs):
            if not attempted:
                attempted.append(ref)
                raise OSError("Synthetic delete failure; explicit retry required")
            return release(ref, **kwargs)

        app.artifacts.release = failing_release

    @api.get("/__fixture__/source.png", include_in_schema=False)
    def source_image():
        return Response(payload, media_type="image/png")

    @api.get("/__fixture__/reference", include_in_schema=False)
    def reference():
        # Private QA copy only, outside Git. The product never serves this route.
        return HTMLResponse(
            Path(os.environ["STAND_UI_REFERENCE"]).read_text(),
            headers={
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data: blob:; connect-src 'none'"
            },
        )

    @api.get("/__fixture__/dark", include_in_schema=False)
    def dark_page():
        page = (
            Path(__file__).resolve().parents[2] / "src/product_search/web/static/stand/index.html"
        )
        return HTMLResponse(
            page.read_text().replace(
                "</head>", '<link rel="stylesheet" href="/__fixture__/dark.css"></head>'
            )
        )

    @api.get("/__fixture__/dark.css", include_in_schema=False)
    def dark_styles():
        return Response(
            "html, #nail-search-prototype {color-scheme:dark!important} body{background:#171b22}",
            media_type="text/css",
        )

    source_file = root / "synthetic.png"
    source_file.write_bytes(payload)
    source_file.chmod(0o600)
    assert hashlib.sha256(payload).hexdigest()
    return api, source_file


if __name__ == "__main__":
    import uvicorn

    if os.environ.get("STAND_ALLOW_UI_FIXTURE") != "1":
        raise SystemExit("Explicit synthetic UI fixture flag required")
    with tempfile.TemporaryDirectory(prefix="stand-ui-fixture-") as folder:
        api, source_file = make_fixture(Path(folder))
        if os.environ.get("STAND_UI_HISTORY_SEED") == "1":
            seed_history(api.state.fixture_app, source_file)
        if os.environ.get("STAND_UI_SEED") == "1":
            app = api.state.fixture_app
            factory = app.id_factory
            app.id_factory = lambda: "first"
            app.accept_upload("synthetic-seed", source_file.read_bytes(), "image/png", "118")
            app.id_factory = factory
        print("Synthetic upload file:", source_file, flush=True)
        uvicorn.run(api, host="127.0.0.1", port=8767, access_log=False)
