"""Breaks caught: lost outbox on delivery failure, private data in queue and loose keys."""

import importlib

import pytest
from test_lens import fixture
from test_lens_jobs import submit


def test_lens_delivery_retries_only_identifiers():
    m = importlib.import_module("product_search.infrastructure.lens_cloud")
    assert hasattr(m, "LensDelivery"), "outbox adapter missing"
    app, a, _, _ = fixture()
    ident = submit(app, a)

    class Queue:
        def __init__(self):
            self.ids = []
            self.broken = True

        def send(self, ident):
            if self.broken:
                raise OSError("offline")
            self.ids.append(ident)

    q = Queue()
    delivery = m.LensDelivery(app, q)
    with pytest.raises(OSError):
        delivery.flush()
    assert app.store["checks"][ident]["send_pending"]
    q.broken = False
    delivery.flush()
    delivery.flush()
    assert q.ids == [ident]
    assert not app.store["checks"][ident]["send_pending"]


def test_lens_state_restart_and_transactions(tmp_path):
    m = importlib.import_module("product_search.infrastructure.lens_state")
    assert hasattr(m, "LensFileApplication"), "durable local adapter missing"
    first = m.LensFileApplication(
        tmp_path / "state.json", catalog={"version": "v1", "products": [1, 2]}
    )
    first.add_user(None, "admin", "correct horse battery", admin=True)
    token = first.login("admin", "correct horse battery")
    c = first.start(token, "x", ["smart"])
    second = m.LensFileApplication(
        tmp_path / "state.json", catalog={"version": "v1", "products": [1, 2]}
    )
    assert second.read(token, c["id"])["id"] == c["id"]
    assert second.start(token, "x", ["smart"])["id"] == c["id"]
    assert (tmp_path / "state.json").stat().st_mode & 0o777 == 0o600


def test_lens_cloud_wire_contract_and_bounded_links():
    m = importlib.import_module("product_search.infrastructure.lens_cloud")
    assert hasattr(m, "S3LensFiles"), "cloud file adapter missing"

    class Client:
        def send_message(self, **kwargs):
            assert kwargs == {"QueueUrl": "queue", "MessageBody": "job_123"}

        def generate_presigned_url(self, operation, **kwargs):
            assert operation == "get_object"
            assert kwargs == {
                "Params": {"Bucket": "private", "Key": "lens/user/job"},
                "ExpiresIn": 20,
            }
            return "synthetic-signed-reference"

    m.SqsLensQueue(Client(), "queue").send("job_123")
    files = m.S3LensFiles(Client(), "private")
    assert (
        files.read_url(key="lens/user/job", now=100, visible_until=120)
        == "synthetic-signed-reference"
    )
    with pytest.raises(ValueError):
        files.read_url(key="../../private", now=100, visible_until=120)
    with pytest.raises(ValueError):
        files.read_url(key="lens/user/job", now=120, visible_until=120)
