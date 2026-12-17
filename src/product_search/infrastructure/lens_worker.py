"""Mac execution adapter; never supplies synthetic results for missing models."""

from product_search.lens import rank


class LensMacWorker:
    def __init__(self, application, calculator, *, admit, catalog, agent="mac"):
        self.application = application
        self.calculator = calculator
        self.admit = admit
        self.catalog = catalog
        self.agent = agent

    def run(self, ident):
        work = self.application.claim(ident, self.agent, self.catalog)
        if not self.admit(work):
            raise ValueError("EXECUTION_DENIED")
        try:
            request = {
                k: work[k]
                for k in ("id", "catalog", "methods", "versions", "photo", "object")
                if k in work
            }
            if getattr(self.calculator, "supports_heartbeat", False):
                heartbeat = lambda: self.application.renew(work["id"], work["attempt"], self.agent)
                heartbeat()
                raw = self.calculator.calculate(request, heartbeat=heartbeat)
            else:
                raw = self.calculator.calculate(request)
            if raw["catalog"] != work["catalog"] or raw["versions"] != work["versions"]:
                raise ValueError("INCOMPATIBLE_PROFILE")
            outcomes = {}
            for method in work["methods"]:
                try:
                    result = self.method_outcome(raw, method)
                    order = result.get("order")
                    if order is not None and (
                        len(order) != len(set(order))
                        or set(order) != set(self.application.catalog["products"])
                    ):
                        raise ValueError("INCOMPATIBLE_PROFILE")
                except (ValueError, TypeError, KeyError):
                    result = {"error": "INCOMPATIBLE_PROFILE"}
                result["version"] = work["versions"][method]
                outcomes[method] = result
        except (ValueError, KeyError, TypeError) as error:
            reason = (
                "RESOURCE_STOP" if str(error).startswith("RESOURCE_") else "INCOMPATIBLE_PROFILE"
            )
            outcomes = {
                m: {"error": reason, "version": work["versions"][m]} for m in work["methods"]
            }
        except (OSError, TimeoutError):
            outcomes = {
                m: {"error": "TECHNICAL", "version": work["versions"][m]} for m in work["methods"]
            }
        self.application.complete(ident, work["attempt"], work["catalog"], outcomes)
        return outcomes

    @staticmethod
    def method_outcome(raw, method):
        if raw["status"] in ("RESOURCE_STOP", "TECHNICAL"):
            return {"error": raw["status"]}
        if method != "smart":
            if raw.get("standalone", {}).get(method):
                return {"order": raw["standalone"][method]}
            if raw.get(method):
                return {"order": raw[method]}
            return {
                "error": "PHOTO_REFUSED"
                if raw["status"] in ("NO_NAILS", "REGION_LIMIT")
                else "UNAVAILABLE"
            }
        if raw["status"] not in ("OK", "NO_NAILS", "REGION_LIMIT"):
            return {"error": "PHOTO_REFUSED"}
        if not raw.get("full") or (
            raw["status"] == "OK" and (not raw.get("fragment") or not raw.get("nails"))
        ):
            return {"error": "UNAVAILABLE"}
        order, sources = rank(
            raw.get("fragment", []),
            raw.get("nails", []),
            raw["full"],
            raw.get("category"),
            fallback=raw["status"] != "OK",
        )
        return {"order": order, "sources": sources}
