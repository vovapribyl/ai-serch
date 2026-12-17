"""Cloud boundaries use local SDK-shaped clients; no network or credentials."""

import hashlib
import importlib
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from test_lens import fixture
from test_lens_jobs import photo


def cloud():
    m = importlib.import_module("product_search.infrastructure.lens_cloud")
    assert hasattr(m, "LensCloudUploads"), "bounded cloud upload missing"
    service, a, u, clock = fixture()

    class Objects:
        def __init__(self):
            self.values = {}
            self.urls = []
            self.posts = []

        def generate_presigned_post(self, **kwargs):
            self.posts.append(kwargs)
            return {"url": "https://synthetic.invalid/upload", "fields": {"key": kwargs["Key"]}}

        def head_object(self, **kwargs):
            value = self.values[(kwargs["Key"], kwargs["VersionId"])]
            return {
                "VersionId": kwargs["VersionId"],
                "ContentLength": len(value),
                "ContentType": "image/png",
            }

        def get_object(self, **kwargs):
            value = self.values[(kwargs["Key"], kwargs["VersionId"])]
            return {
                "VersionId": kwargs["VersionId"],
                "Body": BytesIO(value),
                "ContentLength": len(value),
            }

        def generate_presigned_url(self, op, **kwargs):
            self.urls.append((op, kwargs))
            return "https://synthetic.invalid/versioned-read"

    objects = Objects()
    uploads = m.LensCloudUploads(service, objects, "private")
    return service, a, u, clock, objects, uploads


def upload(app, session, objects, adapter, key="x"):
    c = app.start(session, key, ["smart"])
    raw = photo()
    ticket = adapter.begin(
        session, c["id"], key, size=len(raw), mime="image/png", sha=hashlib.sha256(raw).hexdigest()
    )
    objects.values[(ticket["key"], "revision-1")] = raw
    adapter.confirm(session, c["id"], key, "revision-1")
    return c["id"], ticket


def test_lens_cloud_upload_owner_integrity_and_immutable_version():
    app, a, u, _, objects, adapter = cloud()
    ident, _ticket = upload(app, a, objects, adapter)
    record = app.read(a, ident)
    assert record["state"] == "QUEUED" and "photo" not in app.store["checks"][ident]
    assert app.store["checks"][ident]["object"]["version"] == "revision-1"
    assert objects.posts[0]["Conditions"][-1] == [
        "content-length-range",
        len(photo()),
        len(photo()),
    ]
    with pytest.raises(ValueError, match="NOT_FOUND"):
        adapter.read_url(u, ident)
    assert adapter.read_url(a, ident) == "https://synthetic.invalid/versioned-read"
    assert objects.urls[-1][1]["Params"]["VersionId"] == "revision-1"
    app.delete(a, ident)
    assert "object" not in app.store["checks"][ident]
    with pytest.raises(ValueError, match="NOT_FOUND"):
        adapter.read_url(a, ident)


def test_lens_cloud_rejects_replaced_bytes_wrong_owner_and_expired_ticket():
    app, a, u, clock, objects, adapter = cloud()
    raw = photo()
    c = app.start(a, "x", ["smart"])
    ticket = adapter.begin(
        a, c["id"], "x", size=len(raw), mime="image/png", sha=hashlib.sha256(raw).hexdigest()
    )
    with pytest.raises(ValueError, match="NOT_FOUND"):
        adapter.confirm(u, c["id"], "x", "r1")
    objects.values[(ticket["key"], "r1")] = raw[:-1] + b"x"
    with pytest.raises(ValueError, match="INVALID_OBJECT"):
        adapter.confirm(a, c["id"], "x", "r1")
    assert app.read(a, c["id"])["state"] == "UPLOADING"
    clock[0] += 901
    with pytest.raises(ValueError):
        adapter.confirm(a, c["id"], "x", "r1")


def test_lens_cloud_agent_uses_service_auth_not_user_session():
    app, a, _, _clock, objects, uploads = cloud()
    ident, _ticket = upload(app, a, objects, uploads)
    m = importlib.import_module("product_search.web.lens_cloud")
    assert hasattr(m, "create_agent_app"), "separate agent API missing"
    app_agent = m.create_agent_app(
        app,
        uploads,
        authenticate=lambda token: {
            "synthetic-agent-one": "agent-1",
            "synthetic-agent-two": "agent-2",
        }.get(token),
    )
    client = TestClient(app_agent)
    body = {"id": ident, "catalog": "v1", "versions": {"smart": "v1"}}
    client.cookies.set("lens", a)
    assert client.post("/claim", json=body).status_code == 401
    header = {"authorization": "Bearer synthetic-agent-one"}
    wrong = dict(body, versions={"smart": "wrong"})
    assert client.post("/claim", json=wrong, headers=header).status_code == 400
    response = client.post("/claim", json=body, headers=header)
    assert response.status_code == 200
    work = response.json()
    assert "owner" not in work and "target" not in work
    assert work["file"]["url"] == "https://synthetic.invalid/versioned-read"
    assert objects.urls[-1][1]["ExpiresIn"] <= 60
    payload = {
        "id": ident,
        "attempt": work["attempt"],
        "catalog": "v1",
        "outcomes": {"smart": {"version": "v1", "order": list(range(1, 13))}},
    }
    assert (
        client.post(
            "/complete", json=payload, headers={"authorization": "Bearer synthetic-agent-two"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/renew", json={"id": ident, "attempt": work["attempt"]}, headers=header
        ).status_code
        == 200
    )
    assert client.post("/complete", json=payload, headers=header).status_code == 200
    assert client.post("/complete", json=payload, headers=header).status_code == 200
    assert app.read(a, ident)["state"] == "SUCCEEDED"
    assert client.get("/api/history", headers=header).status_code == 404


def test_lens_cloud_rejects_mime_lie_and_unversioned_object():
    from PIL import Image

    app, a, _, _, objects, adapter = cloud()
    out = BytesIO()
    Image.new("RGB", (2, 2)).save(out, format="JPEG")
    raw = out.getvalue()
    c = app.start(a, "mime", ["smart"])
    ticket = adapter.begin(
        a, c["id"], "mime", size=len(raw), mime="image/png", sha=hashlib.sha256(raw).hexdigest()
    )
    objects.values[(ticket["key"], "revision-1")] = raw
    with pytest.raises(ValueError, match="INVALID_OBJECT"):
        adapter.confirm(a, c["id"], "mime", "revision-1")
    objects.values[(ticket["key"], "null")] = raw
    with pytest.raises(ValueError, match="INVALID_OBJECT"):
        adapter.confirm(a, c["id"], "mime", "null")


def test_lens_agent_credentials_compare_digest_and_queue_receipt():
    m = importlib.import_module("product_search.infrastructure.lens_cloud")
    assert hasattr(m, "AgentCredentials"), "service credential verifier missing"
    auth = m.AgentCredentials({"worker": hashlib.sha256(b"synthetic-token").hexdigest()})
    assert auth("synthetic-token") == "worker" and auth("wrong") is None

    class Sqs:
        def __init__(self):
            self.deleted = []

        def receive_message(self, **kwargs):
            assert kwargs["MaxNumberOfMessages"] == 1
            return {"Messages": [{"Body": "job_123", "ReceiptHandle": "receipt"}]}

        def delete_message(self, **kwargs):
            self.deleted.append(kwargs)

    q = m.SqsLensQueue(Sqs(), "queue")
    assert q.receive() == ("job_123", "receipt")
    q.ack("receipt")
    assert q.client.deleted == [{"QueueUrl": "queue", "ReceiptHandle": "receipt"}]


def test_lens_transaction_port_serializes_two_applications_and_rolls_back():
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from copy import deepcopy

    m = importlib.import_module("product_search.infrastructure.lens_state")
    assert hasattr(m, "LensTransactionalApplication"), "transaction application seam missing"

    class Transactions:
        def __init__(self):
            self.data = {}
            self.lock = threading.RLock()
            self.fail = False

        def execute(self, action):
            with self.lock:
                value = deepcopy(self.data)
                result = action(value)
                if self.fail:
                    raise OSError("synthetic unavailable")
                self.data = value
                return result

    tx = Transactions()
    catalog = {"version": "v1", "products": [1, 2]}
    first = m.LensTransactionalApplication(tx, catalog=catalog)
    second = m.LensTransactionalApplication(tx, catalog=catalog)
    first.add_user(None, "admin", "correct horse battery", admin=True)
    token = first.login("admin", "correct horse battery")
    with ThreadPoolExecutor(2) as pool:
        checks = list(pool.map(lambda app: app.start(token, "same", ["smart"]), [first, second]))
    assert checks[0]["id"] == checks[1]["id"]
    tx.fail = True
    with pytest.raises(OSError):
        first.start(token, "rollback", ["smart"])
    tx.fail = False
    assert len(second.history(token)) == 1


def test_lens_remote_agent_end_to_end_and_ack_only_after_saved_result():
    m = importlib.import_module("product_search.infrastructure.lens_cloud")
    assert hasattr(m, "LensRemoteAgent"), "remote agent exchange missing"
    from product_search.web.lens_cloud import create_agent_app

    app, a, _, _, objects, uploads = cloud()
    ident, _ = upload(app, a, objects, uploads)
    auth = m.AgentCredentials({"worker": hashlib.sha256(b"synthetic-token").hexdigest()})
    client = TestClient(create_agent_app(app, uploads, authenticate=auth))

    class Queue:
        def __init__(self):
            self.acks = []

        def receive(self):
            return ident, "receipt"

        def ack(self, receipt):
            self.acks.append(receipt)

    class Calculate:
        def calculate(self, work):
            assert work["photo"] == photo() and "target" not in work and "file" not in work
            return {
                "status": "OK",
                "catalog": "v1",
                "versions": work["versions"],
                "category": "NAILS",
                "fragment": list(range(1, 13)),
                "nails": list(range(1, 13)),
                "full": list(range(1, 13)),
            }

    q = Queue()
    agent = m.LensRemoteAgent(
        q,
        client,
        m.S3LensReader(objects, "private"),
        Calculate(),
        token="synthetic-token",
        catalog="v1",
        versions={"smart": "v1"},
        admit=lambda work: True,
    )
    assert agent.run_once() is True
    assert app.read(a, ident)["state"] == "SUCCEEDED" and q.acks == ["receipt"]
    # Redelivery after a lost response must acknowledge an already terminal job, without ML.
    assert agent.run_once() is True and q.acks == ["receipt", "receipt"]


def test_lens_cloud_browser_routes_require_session_and_csrf():
    from product_search.web.lens_cloud import create_cloud_upload_app

    app, _, _, _, objects, uploads = cloud()
    client = TestClient(
        create_cloud_upload_app(app, uploads, storage_origin="https://synthetic.invalid"),
        base_url="https://lens.test",
    )
    h = {"origin": "https://lens.test"}
    login = client.post(
        "/api/login", json={"login": "admin", "password": "correct horse battery"}, headers=h
    )
    h["x-csrf-token"] = login.json()["csrf"]
    c = client.post("/api/checks", json={"key": "x", "methods": ["smart"]}, headers=h).json()
    raw = photo()
    payload = {
        "key": "x",
        "size": len(raw),
        "mime": "image/png",
        "sha": hashlib.sha256(raw).hexdigest(),
    }
    assert client.post("/api/checks/" + c["id"] + "/upload", json=payload).status_code == 403
    r = client.post("/api/checks/" + c["id"] + "/upload", json=payload, headers=h)
    assert r.status_code == 200
    ticket = r.json()
    objects.values[(ticket["key"], "r1")] = raw
    assert (
        client.post(
            "/api/checks/" + c["id"] + "/confirm-upload",
            json={"key": "x", "version": "r1"},
            headers=h,
        ).status_code
        == 200
    )
    record = client.get("/api/checks/" + c["id"]).json()
    assert "object" not in record and "upload" not in record
    assert (
        client.put("/api/checks/" + c["id"] + "/photo?key=x", content=raw, headers=h).status_code
        == 400
    )


def test_lens_confirmed_or_expired_upload_cannot_issue_another_write_grant():
    app, a, _, clock, objects, adapter = cloud()
    ident, _ = upload(app, a, objects, adapter)
    with pytest.raises(ValueError, match="UPLOAD_CLOSED"):
        adapter.begin(
            a,
            ident,
            "x",
            size=len(photo()),
            mime="image/png",
            sha=hashlib.sha256(photo()).hexdigest(),
        )
    draft = app.start(a, "draft", ["smart"])
    adapter.begin(
        a,
        draft["id"],
        "draft",
        size=len(photo()),
        mime="image/png",
        sha=hashlib.sha256(photo()).hexdigest(),
    )
    clock[0] += 901
    with pytest.raises(ValueError, match="UPLOAD_CLOSED"):
        adapter.begin(
            a,
            draft["id"],
            "draft",
            size=len(photo()),
            mime="image/png",
            sha=hashlib.sha256(photo()).hexdigest(),
        )


def test_lens_cloud_renew_never_exceeds_group_visibility():
    app, a, _, clock, objects, adapter = cloud()
    ident, _ = upload(app, a, objects, adapter)
    group = app.store["groups"][app.read(a, ident)["group"]]
    group["expires"] = clock[0] + 5
    work = app.claim(ident, "agent", "v1")
    assert app.renew(ident, work["attempt"], "agent") == group["expires"]


def test_lens_cloud_composition_advertises_signed_mode_and_restricts_csp():
    from product_search.web.lens_cloud import create_cloud_upload_app

    app, _, _, _, _objects, uploads = cloud()
    client = TestClient(
        create_cloud_upload_app(app, uploads, storage_origin="https://synthetic.invalid"),
        base_url="https://lens.test",
    )
    h = {"origin": "https://lens.test"}
    client.post(
        "/api/login", json={"login": "admin", "password": "correct horse battery"}, headers=h
    )
    r = client.get("/api/me")
    assert r.json()["upload_mode"] == "signed"
    assert r.json()["storage_origin"] == "https://synthetic.invalid"
    assert "connect-src 'self' https://synthetic.invalid" in r.headers["content-security-policy"]
    assert "*" not in r.headers["content-security-policy"]
    with pytest.raises(ValueError):
        create_cloud_upload_app(app, uploads, storage_origin="https://synthetic.invalid/path")


def test_lens_cloud_missing_post_version_header_pins_verified_head_version():
    app, a, _, _, objects, adapter = cloud()
    raw = photo()
    c = app.start(a, "head", ["smart"])
    ticket = adapter.begin(
        a, c["id"], "head", size=len(raw), mime="image/png", sha=hashlib.sha256(raw).hexdigest()
    )
    objects.values[(ticket["key"], "revision-1")] = raw
    original = objects.head_object

    def head(**params):
        params.setdefault("VersionId", "revision-1")
        return original(**params)

    objects.head_object = head
    result = adapter.confirm(a, c["id"], "head", None)
    assert result["state"] == "QUEUED"
    assert app.store["checks"][c["id"]]["object"]["version"] == "revision-1"
