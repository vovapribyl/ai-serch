"""Immutable private files. Callers hold admission while changing asset uses."""

import hashlib
import json
import os
import re
import stat
from dataclasses import asdict
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from PIL import Image

from product_search.infrastructure.nail_runtime import validate_runtime_root
from product_search.infrastructure.replenishment_cli import _json
from product_search.search.nail_contracts import PhotoEmbeddings
from product_search.search.stand_contracts import StandError, validate_query


class StandArtifacts:
    def __init__(self, root):
        root = Path(root)
        root.mkdir(mode=0o700, exist_ok=True)
        self.root = validate_runtime_root(root)

    def _ref(self, ref):
        if type(ref) is not str or re.fullmatch("[0-9a-f]{64}", ref) is None:
            raise StandError("ASSET_UNAVAILABLE")
        return ref

    def _directory(self):
        validate_runtime_root(self.root)
        return os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)

    @staticmethod
    def _info(info):
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600
        ):
            raise StandError("ASSET_UNAVAILABLE")

    def publish(self, payload, media_type):
        if type(payload) is not bytes or not payload or not isinstance(media_type, str):
            raise StandError("STORAGE_ERROR")
        ref = hashlib.sha256(payload).hexdigest()
        directory = self._directory()
        temp = ".pending-" + uuid4().hex
        try:
            fd = os.open(
                temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory
            )
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            # link never overwrites an existing immutable object.
            try:
                os.link(
                    temp, ref, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False
                )
            except FileExistsError:
                if self.read(ref) != payload:
                    raise StandError("STORAGE_ERROR") from None
            os.unlink(temp, dir_fd=directory)
            os.fsync(directory)
            return ref
        except OSError:
            raise StandError("STORAGE_ERROR") from None
        finally:
            try:
                os.unlink(temp, dir_fd=directory)
            except FileNotFoundError:
                pass
            finally:
                os.close(directory)

    def read(self, ref, *, max_bytes=None):
        ref = self._ref(ref)
        directory = self._directory()
        try:
            fd = os.open(ref, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                self._info(info)
                if max_bytes is not None and info.st_size > max_bytes:
                    raise StandError("ASSET_UNAVAILABLE")
                # Read exactly the verified inode size; never follow growth indefinitely.
                payload = stream.read(info.st_size + 1)
                if len(payload) != info.st_size or hashlib.sha256(payload).hexdigest() != ref:
                    raise StandError("ASSET_UNAVAILABLE")
                return payload
        except OSError:
            raise StandError("ASSET_UNAVAILABLE") from None
        finally:
            os.close(directory)

    def publish_query(self, processed, embeddings, processing_id):
        validate_query(processed, embeddings, processing_id)
        regions = []
        for region in processed.regions:
            refs = []
            for mode, frame in (("L", region.mask), ("RGB", region.rgb_crop)):
                stream = BytesIO()
                with Image.frombytes(mode, (frame.width, frame.height), frame.pixels) as image:
                    image.save(stream, format="PNG")
                refs.append(self.publish(stream.getvalue(), "image/png"))
            regions.append(
                {
                    "ordinal": region.ordinal,
                    "enabled": True,
                    "detector_box_xyxy": list(region.detector_box_xyxy),
                    "crop_box_xyxy": list(region.crop_box_xyxy),
                    "mask_ref": refs[0],
                    "crop_ref": refs[1],
                }
            )
        vectors_ref = None
        if embeddings is not None:
            payload = json.dumps(
                {"processing_id": processing_id, "embeddings": asdict(embeddings)},
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            vectors_ref = self.publish(payload, "application/json")
        return {
            "processing_id": processing_id,
            "photo_sha": processed.input_sha256,
            "status": processed.status,
            "regions": regions,
            "vectors_ref": vectors_ref,
            "completeness": "COMPLETE",
        }

    def read_query_vectors(self, document, processing_id):
        try:
            if (
                document["processing_id"] != processing_id
                or document["status"] != "OK"
                or document["completeness"] != "COMPLETE"
            ):
                raise ValueError()
            payload = _json(self.read(document["vectors_ref"], max_bytes=20971520))
            if payload["processing_id"] != processing_id:
                raise ValueError()
            data = payload["embeddings"]
            vectors = PhotoEmbeddings(
                data["photo_ordinal"],
                data["input_sha256"],
                tuple(data["region_ordinals"]),
                tuple((key, tuple(tuple(row) for row in rows)) for key, rows in data["vectors"]),
            )
            if vectors.input_sha256 != document["photo_sha"] or vectors.region_ordinals != tuple(
                r["ordinal"] for r in document["regions"]
            ):
                raise ValueError()
            return vectors
        except (KeyError, TypeError, ValueError, OSError):
            raise StandError("ASSET_UNAVAILABLE") from None

    def release(self, ref, *, in_use, scope):
        ref = self._ref(ref)
        if scope not in ("STAND", "CORPUS") or type(in_use) is not bool:
            raise StandError("DELETE_FAILED")
        if in_use or scope == "CORPUS":
            return
        directory = self._directory()
        try:
            try:
                info = os.stat(ref, dir_fd=directory, follow_symlinks=False)
            except FileNotFoundError:
                return
            self._info(info)
            self.read(ref)  # Verify the expected content identity before removing a local blob.
            current = os.stat(ref, dir_fd=directory, follow_symlinks=False)
            if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) != (
                current.st_dev,
                current.st_ino,
                current.st_size,
                current.st_mtime_ns,
            ):
                raise StandError("DELETE_FAILED")
            os.unlink(ref, dir_fd=directory)
            os.fsync(directory)
        except OSError:
            raise StandError("DELETE_FAILED") from None
        finally:
            os.close(directory)
