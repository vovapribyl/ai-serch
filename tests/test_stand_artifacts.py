import pytest

from product_search.infrastructure.stand_artifacts import StandArtifacts
from product_search.search.stand_contracts import StandError


def test_published_asset_is_private_durable_and_integrity_checked(tmp_path):
    store = StandArtifacts(tmp_path / "assets")
    ref = store.publish(b"synthetic pixels", "image/png")
    assert isinstance(ref, str) and len(ref) == 64
    assert store.read(ref) == b"synthetic pixels"
    assert (tmp_path / "assets").stat().st_mode & 0o777 == 0o700
    path = tmp_path / "assets" / ref
    assert path.stat().st_mode & 0o777 == 0o600
    path.write_bytes(b"corrupt")
    with pytest.raises(StandError, match="ASSET_UNAVAILABLE"):
        store.read(ref)


@pytest.mark.parametrize("ref", ["../secret", "/etc/passwd", "a" * 63, None])
def test_asset_ref_cannot_escape_root(tmp_path, ref):
    with pytest.raises(StandError):
        StandArtifacts(tmp_path / "assets").read(ref)


def test_release_retains_shared_and_corpus_assets(tmp_path):
    store = StandArtifacts(tmp_path / "assets")
    ref = store.publish(b"shared", "image/png")
    store.release(ref, in_use=True, scope="STAND")
    store.release(ref, in_use=False, scope="CORPUS")
    assert store.read(ref) == b"shared"
    store.release(ref, in_use=False, scope="STAND")
    store.release(ref, in_use=False, scope="STAND")
    with pytest.raises(StandError):
        store.read(ref)


def test_symlink_or_hardlink_is_not_read_or_deleted(tmp_path):
    store = StandArtifacts(tmp_path / "assets")
    ref = store.publish(b"secret", "image/png")
    path = tmp_path / "assets" / ref
    outside = tmp_path / "other"
    path.rename(outside)
    path.symlink_to(outside)
    with pytest.raises(StandError):
        store.read(ref)
    with pytest.raises(StandError):
        store.release(ref, in_use=False, scope="STAND")
    assert outside.read_bytes() == b"secret"
