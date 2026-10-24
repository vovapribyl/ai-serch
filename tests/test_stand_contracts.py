"""Invalid selections and image metadata must fail before job acceptance."""

from dataclasses import FrozenInstanceError

import pytest

from product_search.search.stand_contracts import Selection, StandError, validate_image_input


@pytest.mark.parametrize(
    "query,overrides",
    [
        ((), ()),
        ((True,), ()),
        ((0,), ()),
        ((1, 1), ()),
        ((1,), (("p", (0,)),)),
        ((1,), (("p", (1,)), ("p", (2,)))),
        ((1,), (("", ()),)),
        ([1], ()),
        ((1,), (("p", [1]),)),
    ],
)
def test_invalid_selection_rejected(query, overrides):
    with pytest.raises(StandError):
        Selection(query, overrides)


def test_selection_is_immutable_and_digest_ignores_set_order():
    a = Selection((3, 1), (("b", (4, 2)), ("a", ())))
    b = Selection((1, 3), (("a", ()), ("b", (2, 4))))
    assert a.fingerprint() == b.fingerprint()
    assert a.fingerprint() != Selection((1, 3)).fingerprint()
    with pytest.raises(FrozenInstanceError):
        a.query_enabled_region_ordinals = (2,)


def test_selection_references_are_checked_against_complete_frozen_inputs():
    Selection((3,), (("p", ()),)).validate((1, 3), {"p": (2, 4)})
    for s in [Selection((2,)), Selection((1,), (("other", ()),)), Selection((1,), (("p", (1,)),))]:
        with pytest.raises(StandError, match="INVALID_MASK_SELECTION"):
            s.validate((1, 3), {"p": (2, 4)})


@pytest.mark.parametrize(
    "args,code",
    [
        ((20971521, "PNG", 1, 1), "PHOTO_TOO_LARGE"),
        ((1, "GIF", 1, 1), "UNSUPPORTED_PHOTO_FORMAT"),
        ((1, "PNG", 1537, 1536), "INVALID_PHOTO"),
        ((0, "JPEG", 1, 1), "INVALID_PHOTO"),
        ((1, "JPEG", True, 1), "INVALID_PHOTO"),
    ],
)
def test_image_limits_close_before_decode_or_model(args, code):
    with pytest.raises(StandError, match=code):
        validate_image_input(*args)


def test_exact_image_limits_accepted():
    assert validate_image_input(20971520, "PNG", 1536, 1536) is None
