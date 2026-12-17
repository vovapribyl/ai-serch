"""Cloud delivery seams, configured SDK clients supplied only at composition."""

import re


class LensDelivery:
    def __init__(self, application, queue):
        self.application, self.queue = application, queue

    def flush(self):
        for ident in self.application.pending():
            self.queue.send(ident)
            self.application.sent(ident)


class SqsLensQueue:
    def __init__(self, client, url, *, wait_seconds=20):
        self.client = client
        self.url = url
        self.wait_seconds = wait_seconds

    def send(self, ident):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", ident):
            raise ValueError("INVALID_JOB")
        self.client.send_message(QueueUrl=self.url, MessageBody=ident)

    def receive(self):
        response = self.client.receive_message(
            QueueUrl=self.url, MaxNumberOfMessages=1, WaitTimeSeconds=self.wait_seconds
        )
        messages = response.get("Messages", [])
        if not messages:
            return None
        message = messages[0]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", message.get("Body", "")) or not message.get(
            "ReceiptHandle"
        ):
            raise ValueError("INVALID_JOB")
        return message["Body"], message["ReceiptHandle"]

    def ack(self, receipt):
        if type(receipt) is not str or not receipt:
            raise ValueError("INVALID_RECEIPT")
        self.client.delete_message(QueueUrl=self.url, ReceiptHandle=receipt)


class S3LensFiles:
    def __init__(self, client, bucket):
        self.client = client
        self.bucket = bucket

    def read_url(self, *, key, now, visible_until):
        if not re.fullmatch(r"lens/[A-Za-z0-9_/-]{1,200}", key):
            raise ValueError("INVALID_KEY")
        ttl = min(300, int(visible_until - now))
        if ttl <= 0:
            raise ValueError("NOT_FOUND")
        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=ttl
        )


class LensCloudUploads:
    """Versioned-object upload adapter. State holds descriptors, never image bytes."""

    def __init__(self, application, client, bucket):
        self.application = application
        self.client = client
        self.bucket = bucket

    def begin(self, session, ident, key, *, size, mime, sha):
        upload = self.application.reserve_upload(session, ident, key, size=size, mime=mime, sha=sha)
        ttl = int(upload["expires"] - self.application.clock())
        if ttl <= 0:
            raise ValueError("EXPIRED")
        post = self.client.generate_presigned_post(
            Bucket=self.bucket,
            Key=upload["key"],
            Fields={"Content-Type": mime},
            Conditions=[{"Content-Type": mime}, ["content-length-range", size, size]],
            ExpiresIn=ttl,
        )
        return {"key": upload["key"], "expires": upload["expires"], "post": post}

    def confirm(self, session, ident, key, version):
        import hashlib

        from .lens_images import validate_photo

        c = self.application.read(session, ident)
        if c.get("object"):
            if version is not None and c["object"]["version"] != version:
                raise ValueError("CONFLICT")
            return self.application.confirm_object(session, ident, key, c["object"])
        upload = c.get("upload")
        if version is None and upload:
            version = self.client.head_object(Bucket=self.bucket, Key=upload["key"]).get(
                "VersionId"
            )
        if (
            not upload
            or upload["expires"] <= self.application.clock()
            or type(version) is not str
            or not version
            or version == "null"
            or len(version) > 1024
        ):
            raise ValueError("INVALID_OBJECT")
        params = {"Bucket": self.bucket, "Key": upload["key"], "VersionId": version}
        head = self.client.head_object(**params)
        if (
            head.get("VersionId") != version
            or head.get("ContentLength") != upload["size"]
            or head.get("ContentType") != upload["mime"]
        ):
            raise ValueError("INVALID_OBJECT")
        response = self.client.get_object(**params)
        stream = response["Body"]
        try:
            raw = stream.read(upload["size"] + 1)
        finally:
            stream.close()
        if (
            response.get("VersionId") != version
            or len(raw) != upload["size"]
            or hashlib.sha256(raw).hexdigest() != upload["sha"]
        ):
            raise ValueError("INVALID_OBJECT")
        actual_mime = {"PNG": "image/png", "JPEG": "image/jpeg"}[validate_photo(raw)]
        if actual_mime != upload["mime"]:
            raise ValueError("INVALID_OBJECT")
        reference = {k: upload[k] for k in ("key", "sha", "size", "mime")}
        reference["version"] = version
        return self.application.confirm_object(session, ident, key, reference)

    def _url(self, reference, until):
        ttl = min(300, int(until - self.application.clock()))
        if ttl <= 0:
            raise ValueError("NOT_FOUND")
        return self.client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": reference["key"],
                "VersionId": reference["version"],
            },
            ExpiresIn=ttl,
        )

    def read_url(self, session, ident):
        access = self.application.owner_file(session, ident)
        return self._url(access["object"], access["until"])

    def agent_file(self, work):
        if not work.get("object"):
            raise ValueError("NOT_FOUND")
        return {**work["object"], "url": self._url(work["object"], work["lease"])}


class AgentCredentials:
    """Verify provisioned service-token digests; never reads environment or secret stores."""

    def __init__(self, digests):
        self.digests = dict(digests)
        if any(
            not re.fullmatch(r"[0-9a-f]{64}", digest)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", name)
            for name, digest in self.digests.items()
        ):
            raise ValueError("INVALID_CREDENTIAL_CONFIGURATION")

    def __call__(self, token):
        import hashlib
        import hmac

        if type(token) is not str or not 1 <= len(token) <= 1024:
            return None
        actual = hashlib.sha256(token.encode()).hexdigest()
        found = None
        for name, digest in self.digests.items():
            if hmac.compare_digest(actual, digest):
                found = name
        return found


class S3LensReader:
    """Mac-side integrity check over a configured bucket; ignores any supplied URL."""

    def __init__(self, client, bucket):
        self.client, self.bucket = client, bucket

    def read(self, reference):
        import hashlib

        from .lens_images import validate_photo

        size = reference.get("size")
        if (
            type(size) is not int
            or not 0 < size <= 20 * 1024 * 1024
            or not re.fullmatch(
                r"lens/uploads/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+", reference.get("key", "")
            )
            or reference.get("version") in (None, "", "null")
        ):
            raise ValueError("INVALID_OBJECT")
        response = self.client.get_object(
            Bucket=self.bucket, Key=reference["key"], VersionId=reference["version"]
        )
        stream = response["Body"]
        try:
            raw = stream.read(size + 1)
        finally:
            stream.close()
        if (
            response.get("VersionId") != reference["version"]
            or len(raw) != size
            or hashlib.sha256(raw).hexdigest() != reference["sha"]
        ):
            raise ValueError("INVALID_OBJECT")
        if {"PNG": "image/png", "JPEG": "image/jpeg"}[validate_photo(raw)] != reference["mime"]:
            raise ValueError("INVALID_OBJECT")
        return raw


class LensRemoteAgent:
    """One delivery per call. The caller schedules polls/backoff and owns bounded execution."""

    def __init__(self, queue, client, files, calculator, *, token, catalog, versions, admit):
        self.queue, self.client, self.files, self.calculator = queue, client, files, calculator
        self.token, self.catalog, self.versions, self.admit = token, catalog, versions, admit

    def _post(self, path, payload):
        response = self.client.post(
            path, json=payload, headers={"Authorization": "Bearer " + self.token}
        )
        if response.status_code != 200:
            raise ValueError(response.json().get("error", "SERVICE_UNAVAILABLE"))
        return response.json()

    def renew(self, work):
        return self._post("/renew", {"id": work["id"], "attempt": work["attempt"]})["lease"]

    def run_once(self):
        from .lens_worker import LensMacWorker

        delivery = self.queue.receive()
        if delivery is None:
            return False
        ident, receipt = delivery
        work = self._post(
            "/claim", {"id": ident, "catalog": self.catalog, "versions": self.versions}
        )
        if work.get("terminal"):
            self.queue.ack(receipt)
            return True
        if not self.admit(work):
            outcomes = {
                m: {"error": "RESOURCE_STOP", "version": work["versions"][m]}
                for m in work["methods"]
            }
        else:
            photo = self.files.read(work["file"])
            request = {k: work[k] for k in ("id", "catalog", "methods", "versions")}
            request["photo"] = photo
            if getattr(self.calculator, "supports_heartbeat", False):
                heartbeat = lambda: self.renew(work)
                heartbeat()
                raw = self.calculator.calculate(request, heartbeat=heartbeat)
            else:
                raw = self.calculator.calculate(request)
            if raw.get("catalog") != work["catalog"] or raw.get("versions") != work["versions"]:
                raise ValueError("INCOMPATIBLE_PROFILE")
            outcomes = {}
            for method in work["methods"]:
                try:
                    result = LensMacWorker.method_outcome(raw, method)
                except (KeyError, TypeError, ValueError):
                    result = {"error": "INCOMPATIBLE_PROFILE"}
                outcomes[method] = {**result, "version": work["versions"][method]}
        saved = self._post(
            "/complete",
            {
                "id": ident,
                "attempt": work["attempt"],
                "catalog": work["catalog"],
                "outcomes": outcomes,
            },
        )
        if saved.get("accepted") is not True:
            raise ValueError("UNCONFIRMED_RESULT")
        self.queue.ack(receipt)
        return True
