"""Explicit synthetic composition; fixed orders do not recognize uploaded photos."""

from product_search.lens import Lens

from .lens_images import validate_photo
from .lens_worker import LensMacWorker


class SyntheticCalculator:
    def calculate(self, work):
        return {
            "catalog": work["catalog"],
            "versions": work["versions"],
            "status": "OK",
            "category": "NAILS",
            "fragment": list(range(1, 13)),
            "nails": list(range(12, 0, -1)),
            "full": list(range(5, 13)) + list(range(1, 5)),
        }


class SyntheticLens(Lens):
    synthetic = True

    def confirm(self, *args, **kwargs):
        value = super().confirm(*args, **kwargs)
        if value["state"] == "QUEUED":
            LensMacWorker(
                self,
                SyntheticCalculator(),
                admit=lambda work: True,
                catalog=self.catalog["version"],
            ).run(value["id"])
        return self.read(args[0], value["id"])

    def start(self, *args, **kwargs):
        value = super().start(*args, **kwargs)
        if value["state"] == "QUEUED":
            LensMacWorker(
                self,
                SyntheticCalculator(),
                admit=lambda work: True,
                catalog=self.catalog["version"],
            ).run(value["id"])
        return self.read(args[0], value["id"])


def create_demo(login, password):
    catalog = {
        "version": "synthetic-v1",
        "products": list(range(1, 13)),
        "cards": {p: {"sku": f"DEMO-{p:03}", "title": f"Условный товар {p}"} for p in range(1, 13)},
    }
    service = SyntheticLens(catalog=catalog, photo_validator=validate_photo)
    service.add_user(None, login, password, admin=True)
    return service
