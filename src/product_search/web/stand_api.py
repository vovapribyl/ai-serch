"""Stand HTTP adapter. Factory injection never starts models, jobs or database IO."""

import json
import warnings
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image, UnidentifiedImageError
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from product_search.search.stand_contracts import Selection, StandError, validate_image_input

from .stand_schemas import (
    Accepted,
    Candidate,
    Check,
    GroupEntriesPage,
    GroupPage,
    ProcessingSnapshot,
    Results,
    Status,
)

MAX_PHOTO_BYTES = 20971520
# Bound framing and the single optional text field as well as the file itself.
MAX_MULTIPART_BYTES = MAX_PHOTO_BYTES + 65536


ERROR_STATUS = {
    "DELETE_FAILED": 500,
    "SOURCE_CHECK_NOT_READY": 409,
    "INVALID_MASK_SELECTION": 422,
    "EMPTY_QUERY_SELECTION": 422,
    "RECALCULATION_INPUTS_UNAVAILABLE": 409,
    "INVALID_MULTIPART": 400,
    "PHOTO_TOO_LARGE": 413,
    "UNSUPPORTED_PHOTO_FORMAT": 415,
    "INVALID_PHOTO": 422,
    "INVALID_REQUEST": 422,
    "NOT_FOUND": 404,
    "STAND_NOT_READY": 503,
    "BUSY": 409,
    "CLEANUP_UNCONFIRMED": 409,
    "IDEMPOTENCY_CONFLICT": 409,
    "PHOTO_CHECK_DELETED": 409,
    "STORAGE_ERROR": 500,
    "RESULT_NOT_READY": 409,
    "RESULT_UNAVAILABLE": 409,
}
ERROR_MESSAGES = {
    "DELETE_FAILED": "Не удалось завершить удаление. Повторите попытку.",
    "SOURCE_CHECK_NOT_READY": "Дождитесь успешного завершения исходной проверки.",
    "INVALID_MASK_SELECTION": "Выбор содержит неизвестные или повторяющиеся области.",
    "EMPTY_QUERY_SELECTION": "Оставьте хотя бы одну область запроса.",
    "RECALCULATION_INPUTS_UNAVAILABLE": "Сохранённые исходные данные недоступны или несовместимы.",
    "INVALID_MULTIPART": "Некорректная форма загрузки.",
    "PHOTO_TOO_LARGE": "Размер фотографии превышает 20 MiB.",
    "UNSUPPORTED_PHOTO_FORMAT": "Поддерживаются только JPEG и PNG.",
    "INVALID_PHOTO": "Не удалось прочитать фотографию или превышен лимит пикселей.",
    "INVALID_REQUEST": "Некорректные параметры запроса.",
    "STAND_NOT_READY": "Стенд ещё не готов к запуску проверки.",
    "BUSY": "Другая проверка ещё выполняется.",
    "CLEANUP_UNCONFIRMED": "Освобождение ресурсов ещё не подтверждено.",
    "IDEMPOTENCY_CONFLICT": "Этот ключ уже использован для другой команды.",
    "PHOTO_CHECK_DELETED": "Проверка с этим ключом удалена.",
    "STORAGE_ERROR": "Не удалось сохранить данные.",
    "RESULT_NOT_READY": "Проверка ещё выполняется.",
    "RESULT_UNAVAILABLE": "Эта часть результата недоступна.",
    "NOT_FOUND": "Проверка или изображение не найдены.",
}


JOB_ERROR_CODES = set(ERROR_STATUS) | {
    "MEMORY_PRESSURE",
    "INVALID_OUTPUT",
    "TIMEOUT",
    "RESOURCE_STOP",
    "REGION_COUNT_LIMIT",
    "TECHNICAL_ERROR",
    "RESTART_INTERRUPTED",
}


def error_response(code):
    status = ERROR_STATUS.get(code, 500)
    if code not in ERROR_STATUS:
        code = "INTERNAL_ERROR"
    return JSONResponse(
        {
            "error": {
                "code": code,
                "message": ERROR_MESSAGES.get(code, "Внутренняя ошибка."),
                "details": {},
            }
        },
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


def photo_media_type(payload):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(payload)) as image:
                fmt = image.format
                validate_image_input(len(payload), fmt, *image.size)
                image.verify()
            with Image.open(BytesIO(payload)) as image:
                image.load()
        return "image/jpeg" if fmt == "JPEG" else "image/png"
    except StandError:
        raise
    except (
        OSError,
        ValueError,
        SyntaxError,
        UnidentifiedImageError,
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
    ):
        raise StandError("INVALID_PHOTO") from None


def stored_image_media_type(payload):
    # Inspect and verify the encoded file; serving it does not decode a query for ML.
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(payload)) as image:
                fmt = image.format
                if fmt not in ("JPEG", "PNG"):
                    raise ValueError()
                image.verify()
        return "image/jpeg" if fmt == "JPEG" else "image/png"
    except (
        OSError,
        ValueError,
        SyntaxError,
        UnidentifiedImageError,
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
    ):
        raise StandError("NOT_FOUND") from None


async def read_upload(request):
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "multipart/form-data":
        raise StandError("INVALID_MULTIPART")
    exceeded = False

    async def bounded_stream():
        nonlocal exceeded
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_MULTIPART_BYTES:
                exceeded = True
                # Starlette closes all its temporary uploads on this exception.
                raise MultiPartException("Bounded upload exceeded")
            yield chunk

    try:
        form = await MultiPartParser(
            request.headers,
            bounded_stream(),
            max_files=1,
            max_fields=1,
            max_part_size=65536,
        ).parse()
    except (MultiPartException, MultipartParseError, ValueError):
        raise StandError("PHOTO_TOO_LARGE" if exceeded else "INVALID_MULTIPART") from None
    try:
        if "photo" not in form:
            raise StandError("INVALID_REQUEST")
        items = form.multi_items()
        if (
            len(items) != len({key for key, _ in items})
            or set(form) - {"photo", "expected_source_row"}
            or not isinstance(form.get("photo"), UploadFile)
            or ("expected_source_row" in form and not isinstance(form["expected_source_row"], str))
        ):
            raise StandError("INVALID_MULTIPART")
        photo = form["photo"]
        if photo.size is not None and photo.size > MAX_PHOTO_BYTES:
            raise StandError("PHOTO_TOO_LARGE")
        payload = await photo.read(MAX_PHOTO_BYTES + 1)
        if len(payload) > MAX_PHOTO_BYTES:
            raise StandError("PHOTO_TOO_LARGE")
        return payload, form.get("expected_source_row")
    finally:
        await form.close()


def scalar_query(request, name, default=None):
    values = request.query_params.getlist(name)
    if len(values) > 1:
        raise StandError("INVALID_REQUEST")
    return values[0] if values else default


def asset_url(check_id, ref):
    return (
        None
        if ref is None
        else f"/api/photo_check/{quote(check_id, safe='')}/assets/{quote(ref, safe='')}"
    )


def public_region(check_id, region):
    return {
        "ordinal": region["ordinal"],
        "enabled": region["enabled"],
        "mask_url": asset_url(check_id, region.get("mask_ref")),
        "crop_url": asset_url(check_id, region.get("crop_ref")),
    }


def create_stand_app(application, database_probe, *, worker_lifecycle=None):
    app = FastAPI(
        title="Local photo check stand",
        docs_url=None,
        redoc_url=None,
        lifespan=worker_lifecycle.lifespan if worker_lifecycle is not None else None,
    )

    @app.exception_handler(StandError)
    async def stand_error(request, error):
        return error_response(error.code)

    @app.exception_handler(Exception)
    async def internal_error(request, error):
        return error_response("INTERNAL_ERROR")

    @app.get("/health")
    def health():
        try:
            ready = database_probe() is True
        except Exception:  # noqa: BLE001 -- retain legacy health, without infrastructure details.
            ready = False
        if not ready:
            raise HTTPException(503, detail="База данных временно недоступна.")
        return {"status": "ok", "database": "ok"}

    ui_root = Path(__file__).parent / "static" / "stand"
    ui_headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        "Referrer-Policy": "no-referrer",
    }

    @app.get("/", include_in_schema=False)
    def stand_page():
        return FileResponse(ui_root / "index.html", headers=ui_headers)

    @app.get("/stand/{name}", include_in_schema=False)
    def stand_asset(name: str):
        if name not in ("app.js", "api.js", "styles.css"):
            raise HTTPException(404)
        return FileResponse(ui_root / name, headers=ui_headers)

    @app.post("/api/photo_check", response_model=Accepted)
    async def upload(request: Request):
        key = request.headers.get("Idempotency-Key")
        if not key:
            raise StandError("INVALID_REQUEST")
        payload, control = await read_upload(request)
        media_type = await run_in_threadpool(photo_media_type, payload)
        record = await run_in_threadpool(
            application.accept_upload, key, payload, media_type, control
        )
        status_url = "/api/photo_check/" + record["id"]
        accepted = Accepted(
            **{key: record[key] for key in Accepted.model_fields if key != "status_url"},
            status_url=status_url,
        )
        return JSONResponse(
            accepted.model_dump(),
            status_code=200
            if record.get("command_replayed") and record["state"] not in ("QUEUED", "RUNNING")
            else 202,
            headers={"Cache-Control": "no-store", "Location": status_url},
        )

    @app.get("/api/photo_check/{check_id}/mask-selection")
    def mask_selection(check_id: str):
        return JSONResponse(
            application.mask_selection(check_id), headers={"Cache-Control": "no-store"}
        )

    @app.post("/api/photo_check/{check_id}/recalculate")
    async def recalculate(check_id: str, request: Request):
        if (
            request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            != "application/json"
        ):
            raise StandError("INVALID_REQUEST")
        key = request.headers.get("Idempotency-Key")
        if not key:
            raise StandError("INVALID_REQUEST")
        try:
            data = bytearray()
            async for chunk in request.stream():
                data.extend(chunk)
                if len(data) > 65536:
                    raise ValueError()
            try:
                text = data.decode("utf-8")
            except UnicodeError:
                raise StandError("INVALID_REQUEST") from None
            value = json.loads(text)
            if (
                type(value) is not dict
                or set(value) != {"query", "candidate_overrides"}
                or type(value["query"]) is not dict
                or set(value["query"]) != {"enabled_region_ordinals"}
                or type(value["query"]["enabled_region_ordinals"]) is not list
                or type(value["candidate_overrides"]) is not list
            ):
                raise ValueError()
            overrides = []
            for part in value["candidate_overrides"]:
                if (
                    type(part) is not dict
                    or set(part) != {"catalog_photo_id", "enabled_region_ordinals"}
                    or type(part["enabled_region_ordinals"]) is not list
                ):
                    raise ValueError()
                overrides.append((part["catalog_photo_id"], tuple(part["enabled_region_ordinals"])))
            selection = Selection(
                tuple(value["query"]["enabled_region_ordinals"]), tuple(overrides)
            )
        except StandError:
            raise
        except (ValueError, TypeError, KeyError):
            raise StandError("INVALID_MASK_SELECTION") from None
        record = await run_in_threadpool(application.accept_recalculation, key, check_id, selection)
        status_url = "/api/photo_check/" + record["id"]
        accepted = Accepted(
            **{key: record[key] for key in Accepted.model_fields if key != "status_url"},
            status_url=status_url,
        )
        return JSONResponse(
            accepted.model_dump(),
            status_code=200
            if record.get("command_replayed") and record["state"] not in ("QUEUED", "RUNNING")
            else 202,
            headers={"Cache-Control": "no-store", "Location": status_url},
        )

    @app.get("/api/photo_check", response_model=GroupPage | GroupEntriesPage)
    def history(request: Request):
        try:
            limit = int(scalar_query(request, "limit", "20"))
        except ValueError:
            raise StandError("INVALID_REQUEST") from None
        root = scalar_query(request, "root_photo_check_id")
        page = application.history_page(
            root_id=root, limit=limit, cursor=scalar_query(request, "cursor")
        )
        if root is None:
            dto = GroupPage(**page)
        else:
            for item in page["items"]:
                item["thumbnail_url"] = asset_url(item["id"], item.pop("thumbnail_ref"))
            dto = GroupEntriesPage(**page)
        return JSONResponse(dto.model_dump(mode="json"), headers={"Cache-Control": "no-store"})

    @app.get("/api/status", response_model=Status)
    def status():
        dto = Status(**application.status())
        return JSONResponse(dto.model_dump(), headers={"Cache-Control": "no-store"})

    @app.get("/api/photo_check/{check_id}/results", response_model=Results)
    def results(check_id: str, request: Request, combination: str | None = None):
        view = application.results(check_id, scalar_query(request, "combination"))
        for order in view["rankings"]:
            for item in order["items"]:
                item["photo_url"] = asset_url(check_id, item.pop("photo_ref"))
        dto = Results(**view)
        return JSONResponse(
            dto.model_dump(exclude_unset=True), headers={"Cache-Control": "no-store"}
        )

    @app.get("/api/photo_check/{check_id}/candidates/{candidate_id}", response_model=Candidate)
    def candidate(
        check_id: str, candidate_id: str, request: Request, combination: str | None = None
    ):
        view = application.candidate(check_id, candidate_id, scalar_query(request, "combination"))
        view["original_url"] = asset_url(check_id, view.pop("original_ref"))
        view["regions"] = [public_region(check_id, r) for r in view["regions"]]
        dto = Candidate(**view)
        return JSONResponse(dto.model_dump(), headers={"Cache-Control": "no-store"})

    @app.delete("/api/photo_check/{check_id}", status_code=204)
    def delete(check_id: str):
        application.delete(check_id)
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @app.get("/api/photo_check/{check_id}", response_model=Check)
    def check(check_id: str):
        record = application.describe(check_id)
        ref = record.get("photo_ref")
        original_url = (
            f"/api/photo_check/{check_id}/assets/{ref}" if record["original_available"] else None
        )
        query = record.get("query") or {}
        # URL generation is transport-specific; only explicitly public fields leave this adapter.
        regions = [public_region(check_id, region) for region in query.get("regions", [])]
        error = record.get("error")
        public_error = (
            None
            if error is None
            else {
                "code": error.get("code")
                if error.get("code") in JOB_ERROR_CODES
                else "INTERNAL_ERROR",
                "message": "Не удалось выполнить проверку.",
                "details": {},
            }
        )
        public = Check(
            **{
                key: record.get(key)
                for key in (
                    "id",
                    "kind",
                    "parent_photo_check_id",
                    "root_photo_check_id",
                    "state",
                    "stage",
                    "outcome",
                    "created_at",
                    "started_at",
                    "finished_at",
                    "elapsed_ms",
                    "duration_ms",
                    "cleanup_status",
                    "history_status",
                    "expected_source_row_input",
                    "corpus_version",
                    "query_representation_id",
                    "current_model",
                )
            },
            processing={
                key: record["processing"][key]
                for key in ProcessingSnapshot.model_fields
                if key in record["processing"]
            },
            available_combinations=[part.combination for part in record.get("result", ())],
            query={
                "original_url": original_url,
                "regions": regions,
                "completeness": query.get(
                    "completeness",
                    "COMPLETE"
                    if original_url and record.get("outcome") == "NO_NAILS"
                    else "PARTIAL",
                ),
            },
            error=public_error,
        )
        return JSONResponse(public.model_dump(mode="json"), headers={"Cache-Control": "no-store"})

    @app.get("/api/photo_check/{check_id}/assets/{asset_id}")
    def image_asset(check_id: str, asset_id: str):
        payload = application.read_image(check_id, asset_id)
        try:
            media_type = stored_image_media_type(payload)
        except StandError:
            raise StandError("NOT_FOUND") from None
        return Response(
            payload,
            media_type=media_type,
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": "inline",
                "X-Content-Type-Options": "nosniff",
            },
        )

    return app
