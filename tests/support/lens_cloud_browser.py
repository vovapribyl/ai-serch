"""Bounded browser-test fixture: in-memory versioned objects, never a cloud SDK."""

import os
import time
from email.parser import BytesParser
from io import BytesIO
from secrets import token_urlsafe

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import Response

from product_search.infrastructure.lens_cloud import LensCloudUploads
from product_search.infrastructure.lens_demo import SyntheticCalculator, create_demo
from product_search.infrastructure.lens_worker import LensMacWorker
from product_search.web.lens_cloud import create_cloud_upload_app


def main():
    origin = "http://127.0.0.1:18095"
    service = create_demo(os.environ["LENS_BROWSER_LOGIN"], os.environ["LENS_BROWSER_PASSWORD"])
    original = service.confirm_object

    def confirm(*args, **kwargs):
        c = original(*args, **kwargs)
        if c["state"] == "QUEUED":
            LensMacWorker(
                service,
                SyntheticCalculator(),
                admit=lambda work: True,
                catalog=service.catalog["version"],
            ).run(c["id"])
        return service.read(args[0], c["id"])

    service.confirm_object = confirm

    class Objects:
        def __init__(self):
            self.values = {}
            self.grants = {}
            self.reads = {}

        def generate_presigned_post(self, **params):
            token = token_urlsafe(16)
            self.grants[token] = (params, time.time() + params["ExpiresIn"])
            return {
                "url": origin + "/storage/write",
                "fields": {"key": params["Key"], "grant": token, **params["Fields"]},
            }

        def head_object(self, **params):
            version = (
                params.get("VersionId") or [v for k, v in self.values if k == params["Key"]][-1]
            )
            raw, mime = self.values[(params["Key"], version)]
            return {"VersionId": version, "ContentLength": len(raw), "ContentType": mime}

        def get_object(self, **params):
            raw, _mime = self.values[(params["Key"], params["VersionId"])]
            return {
                "VersionId": params["VersionId"],
                "ContentLength": len(raw),
                "Body": BytesIO(raw),
            }

        def generate_presigned_url(self, op, **params):
            token = token_urlsafe(16)
            p = params["Params"]
            self.reads[token] = (p["Key"], p["VersionId"], time.time() + params["ExpiresIn"])
            return origin + "/storage/read/" + token

    objects = Objects()
    uploads = LensCloudUploads(service, objects, "synthetic-private")
    root = FastAPI()
    storage = FastAPI()

    @storage.post("/write")
    async def write(request: Request):
        raw = await request.body()
        message = BytesParser().parsebytes(
            (
                "Content-Type: " + request.headers["content-type"] + "\r\nMIME-Version: 1.0\r\n\r\n"
            ).encode()
            + raw
        )
        fields = {
            part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
            for part in message.walk()
            if part.get_content_disposition() == "form-data"
        }
        token = fields["grant"].decode()
        grant, until = objects.grants[token]
        payload = fields["file"]
        key = fields["key"].decode()
        mime = fields["Content-Type"].decode()
        if (
            time.time() >= until
            or key != grant["Key"]
            or mime != grant["Fields"]["Content-Type"]
            or len(payload) != grant["Conditions"][-1][-1]
        ):
            return Response(status_code=403)
        version = token_urlsafe(12)
        objects.values[(key, version)] = (payload, mime)
        return Response(status_code=204, headers={"x-amz-version-id": version})

    @storage.get("/read/{token}")
    def read(token: str):
        reference = objects.reads.get(token)
        if not reference or reference[2] <= time.time():
            return Response(status_code=404)
        raw, mime = objects.values[reference[:2]]
        return Response(raw, media_type=mime)

    root.mount("/storage", storage)
    root.mount("/", create_cloud_upload_app(service, uploads, storage_origin=origin, secure=False))
    uvicorn.run(root, host="127.0.0.1", port=18095, access_log=False)


if __name__ == "__main__":
    main()
