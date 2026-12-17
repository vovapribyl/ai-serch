"""Decode an untrusted upload before it can reach any model."""

from io import BytesIO

from PIL import Image, UnidentifiedImageError


def validate_photo(raw):
    if len(raw) > 20 * 1024 * 1024:
        raise ValueError("PHOTO_TOO_LARGE")
    try:
        with Image.open(BytesIO(raw)) as im:
            if im.format not in ("JPEG", "PNG") or im.width * im.height > 2359296:
                raise ValueError("INVALID_PHOTO")
            detected = im.format
            im.verify()
        with Image.open(BytesIO(raw)) as im:
            im.load()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("INVALID_PHOTO") from exc

    return detected
