"""Lens application policy; all data is private to the authenticated owner."""

import hashlib
import hmac
import time
from copy import deepcopy
from secrets import token_urlsafe


class Lens:
    def __init__(self, *, clock=time.time, catalog, store=None, photo_validator=None):
        self.clock = clock
        self.photo_validator = photo_validator
        self.catalog = deepcopy(catalog)
        self.store = (
            store
            if store is not None
            else {"users": {}, "sessions": {}, "checks": {}, "groups": {}, "keys": {}}
        )
        self.store.setdefault("catalogs", {})[catalog["version"]] = deepcopy(catalog)
        self.versions = {"smart": "v1", "nails": "v1", "fragment": "v1"}
        self.available = set(self.versions)

    def _user(self, session, admin=False):
        s = self.store["sessions"].get(session)
        u = self.store["users"].get(s["login"]) if s else None
        if not s or not u or u["blocked"] or s["expires"] <= self.clock():
            raise ValueError("UNAUTHORIZED")
        if admin and not u["admin"]:
            raise ValueError("FORBIDDEN")
        return s["login"]

    def add_user(self, session, login, password, *, admin=False):
        if self.store["users"]:
            self._user(session, True)
        if not login or len(password) < 12 or login in self.store["users"]:
            raise ValueError("INVALID_USER")
        salt = token_urlsafe(24)
        digest = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
        self.store["users"][login] = {
            "salt": salt,
            "digest": digest,
            "admin": admin,
            "blocked": False,
        }
        return login

    def login(self, login, password):
        u = self.store["users"].get(login)
        if (
            not u
            or u["blocked"]
            or not hmac.compare_digest(
                u["digest"],
                hashlib.scrypt(password.encode(), salt=u["salt"].encode(), n=16384, r=8, p=1).hex(),
            )
        ):
            raise ValueError("UNAUTHORIZED")
        token = token_urlsafe(32)
        self.store["sessions"][token] = {"login": login, "expires": self.clock() + 28800}
        return token

    def logout(self, token):
        self.store["sessions"].pop(token, None)

    def block(self, session, login):
        self._user(session, True)
        if login not in self.store["users"]:
            raise ValueError("NOT_FOUND")
        self.store["users"][login]["blocked"] = True
        for token, s in list(self.store["sessions"].items()):
            if s["login"] == login:
                self.logout(token)

    def start(self, session, key, methods, *, group=None):
        owner = self._user(session)
        if (
            not key
            or not 1 <= len(methods) <= 2
            or len(set(methods)) != len(methods)
            or not set(methods) <= self.available
        ):
            raise ValueError("METHOD_UNAVAILABLE")
        scope = (owner, "start", key)
        fingerprint = (tuple(methods), group)
        if scope in self.store["keys"]:
            old, ident = self.store["keys"][scope]
            if old != fingerprint:
                raise ValueError("CONFLICT")
            return self.read(session, ident)
        retained = None
        if group:
            retained_group = self._group(owner, group)
            if retained_group.get("catalog") != self.catalog["version"]:
                raise ValueError("INCOMPATIBLE_PROFILE")
            retained = next(
                (
                    {field: deepcopy(x[field]) for field in ("photo", "object") if field in x}
                    for x in self.store["checks"].values()
                    if x["group"] == group and (x.get("photo") or x.get("object"))
                ),
                None,
            )
            if retained is None:
                raise ValueError("PHOTO_UNAVAILABLE")
        else:
            group = token_urlsafe(16)
            self.store["groups"][group] = {
                "owner": owner,
                "deleted": False,
                "expires": None,
                "sha": None,
                "catalog": self.catalog["version"],
            }
        ident = token_urlsafe(16)
        self.store["checks"][ident] = {
            "id": ident,
            "owner": owner,
            "group": group,
            "methods": tuple(methods),
            "versions": {m: self.versions[m] for m in methods},
            "catalog": self.catalog["version"],
            "state": "UPLOADING",
            "created": self.clock(),
            "outcomes": {},
            "attempt": None,
        }
        if retained is not None:
            self.store["checks"][ident].update(
                state="QUEUED", queued=self.clock(), send_pending=True, **retained
            )
        self.store["keys"][scope] = (fingerprint, ident)
        return self.read(session, ident)

    def _erase_group(self, ident):
        g = self.store["groups"][ident]
        g.pop("target", None)
        g["sha"] = None
        for c in self.store["checks"].values():
            if c["group"] == ident:
                c.pop("photo", None)
                c.pop("object", None)
                c.pop("upload", None)
                c["outcomes"] = {}
                c["send_pending"] = False
                c["attempt"] = None
                c["state"] = "DELETED"

    def _group(self, owner, ident):
        g = self.store["groups"].get(ident)
        if g and g["owner"] == owner:
            for record in self.store["checks"].values():
                if record["group"] == ident:
                    self._refresh(record)
        if g and g["expires"] is not None and g["expires"] <= self.clock():
            self._erase_group(ident)
        if (
            not g
            or g["owner"] != owner
            or g["deleted"]
            or (g["expires"] is not None and g["expires"] <= self.clock())
        ):
            raise ValueError("NOT_FOUND")
        return g

    def _refresh(self, c):
        deadline = (
            c["created"] + 900
            if c["state"] == "UPLOADING"
            else c.get("queued", self.clock()) + 3600
        )
        if c["state"] in ("UPLOADING", "QUEUED", "PROCESSING") and self.clock() >= deadline:
            c.update(state="EXPIRED", send_pending=False, completed=deadline, outcomes={})
            c.pop("photo", None)
            c.pop("object", None)
            c.pop("upload", None)
            self._retain_until(c)

    def _retain_until(self, c):
        g = self.store["groups"][c["group"]]
        if g["expires"] is None:
            g["expires"] = c["completed"] + 30 * 86400

    def read(self, session, ident):
        owner = self._user(session)
        c = self.store["checks"].get(ident)
        if not c or c["owner"] != owner:
            raise ValueError("NOT_FOUND")
        self._group(owner, c["group"])
        self._refresh(c)
        result = deepcopy(c)
        result["cards"] = deepcopy(self.store["catalogs"][c["catalog"]].get("cards", {}))
        return result

    def history(self, session):
        owner = self._user(session)
        found = []
        for c in self.store["checks"].values():
            if c["owner"] != owner:
                continue
            try:
                found.append(self.read(session, c["id"]))
            except ValueError:
                pass
        return found

    def label(self, session, ident, target):
        self._user(session, True)
        self.read(session, ident)
        g = self.store["groups"][self.store["checks"][ident]["group"]]
        if g["sha"] is None or (target is not None and type(target) is not int):
            raise ValueError("INVALID_LABEL")
        for other in self.store["groups"].values():
            if (
                other["owner"] == g["owner"]
                and other["sha"] == g["sha"]
                and other.get("catalog") == g.get("catalog")
                and not other["deleted"]
            ):
                other["target"] = target

    def label_article(self, session, ident, article):
        self._user(session, True)
        c = self.read(session, ident)
        if type(article) is not str:
            raise ValueError("INVALID_LABEL")
        cards = self.store["catalogs"][c["catalog"]].get("cards", {})
        matches = [p for p, card in cards.items() if card.get("sku") == article]
        if len(matches) != 1:
            raise ValueError("INVALID_LABEL")
        self.label(session, ident, matches[0])

    def confirm(self, session, ident, key, raw):
        c = self.read(session, ident)
        if self.photo_validator is None:
            raise ValueError("VALIDATOR_UNAVAILABLE")
        self.photo_validator(raw)
        sha = hashlib.sha256(raw).hexdigest()
        scope = (c["owner"], "confirm", key)
        fingerprint = (ident, sha)
        if scope in self.store["keys"]:
            if self.store["keys"][scope] != fingerprint:
                raise ValueError("CONFLICT")
            return self.read(session, ident)
        g = self._group(c["owner"], c["group"])
        if c["state"] != "UPLOADING" or (g["sha"] and g["sha"] != sha):
            raise ValueError("CONFLICT")
        g["sha"] = sha
        self.store["checks"][ident].update(
            state="QUEUED", photo=bytes(raw), queued=self.clock(), send_pending=True
        )
        self.store["keys"][scope] = fingerprint
        return self.read(session, ident)

    def reserve_upload(self, session, ident, key, *, size, mime, sha):
        c = self.read(session, ident)
        if c["state"] != "UPLOADING":
            raise ValueError("UPLOAD_CLOSED")
        if (
            type(size) is not int
            or not 0 < size <= 20 * 1024 * 1024
            or mime not in ("image/jpeg", "image/png")
            or type(sha) is not str
            or len(sha) != 64
            or any(x not in "0123456789abcdef" for x in sha)
        ):
            raise ValueError("INVALID_OBJECT")
        scope = (c["owner"], "reserve-upload", key)
        params = (ident, size, mime, sha)
        if scope in self.store["keys"]:
            if self.store["keys"][scope] != params:
                raise ValueError("CONFLICT")
            return deepcopy(self.store["checks"][ident]["upload"])
        if c["state"] != "UPLOADING" or c.get("upload"):
            raise ValueError("CONFLICT")
        upload = {
            "key": "lens/uploads/" + ident + "/" + token_urlsafe(16),
            "size": size,
            "mime": mime,
            "sha": sha,
            "expires": c["created"] + 900,
        }
        self.store["checks"][ident]["upload"] = upload
        self.store["keys"][scope] = params
        return deepcopy(upload)

    def confirm_object(self, session, ident, key, reference):
        c = self.read(session, ident)
        scope = (c["owner"], "confirm-object", key)
        if scope in self.store["keys"]:
            if self.store["keys"][scope] != (ident, reference):
                raise ValueError("CONFLICT")
            return self.read(session, ident)
        upload = c.get("upload")
        if c["state"] != "UPLOADING" or not upload or upload["expires"] <= self.clock():
            raise ValueError("EXPIRED")
        if any(
            reference.get(field) != upload[field] for field in ("key", "sha", "size", "mime")
        ) or not reference.get("version"):
            raise ValueError("INVALID_OBJECT")
        self.store["groups"][c["group"]]["sha"] = reference["sha"]
        self.store["checks"][ident].update(
            state="QUEUED", object=deepcopy(reference), queued=self.clock(), send_pending=True
        )
        self.store["keys"][scope] = (ident, deepcopy(reference))
        return self.read(session, ident)

    def owner_file(self, session, ident):
        c = self.read(session, ident)
        if not c.get("object"):
            raise ValueError("NOT_FOUND")
        until = self.store["groups"][c["group"]]["expires"]
        if until is None:
            until = c["queued"] + 3600
        return {"object": c["object"], "until": until}

    def _active(self, ident):
        c = self.store["checks"].get(ident)
        if not c:
            raise ValueError("NOT_FOUND")
        self._group(c["owner"], c["group"])
        self._refresh(c)
        if c["state"] == "EXPIRED":
            raise ValueError("EXPIRED")
        return c

    def claim(self, ident, agent, catalog, versions=None):
        c = self._active(ident)
        if c["catalog"] != catalog or (
            versions is not None and any(versions.get(m) != v for m, v in c["versions"].items())
        ):
            raise ValueError("INCOMPATIBLE_PROFILE")
        if c["state"] not in ("QUEUED", "PROCESSING"):
            raise ValueError("TERMINAL")
        if any(
            x["state"] == "PROCESSING" and x.get("lease", 0) > self.clock()
            for x in self.store["checks"].values()
        ):
            raise ValueError("BUSY")
        c.update(
            state="PROCESSING",
            attempt=token_urlsafe(16),
            agent=agent,
            lease=min(
                self.clock() + 60,
                c["queued"] + 3600,
                self.store["groups"][c["group"]]["expires"] or float("inf"),
            ),
        )
        return {
            k: deepcopy(c[k])
            for k in ("id", "attempt", "catalog", "methods", "versions", "photo", "object", "lease")
            if k in c
        }

    def renew(self, ident, attempt, agent):
        c = self._active(ident)
        if (
            c["attempt"] != attempt
            or c.get("agent") != agent
            or c["state"] != "PROCESSING"
            or c["lease"] <= self.clock()
        ):
            raise ValueError("STALE")
        c["lease"] = min(
            self.clock() + 60,
            c["queued"] + 3600,
            self.store["groups"][c["group"]]["expires"] or float("inf"),
        )
        return c["lease"]

    def complete(self, ident, attempt, catalog, outcomes, *, agent=None):
        c = self._active(ident)
        if agent is not None and c.get("agent") != agent:
            raise ValueError("FORBIDDEN")
        if c["attempt"] != attempt or c["catalog"] != catalog:
            raise ValueError("STALE")
        if c["state"] in ("SUCCEEDED", "NO_RESULT", "FAILED"):
            if c["outcomes"] == outcomes:
                return
            raise ValueError("CONFLICT")
        if c["state"] != "PROCESSING" or c["lease"] <= self.clock():
            raise ValueError("STALE")
        if set(outcomes) != set(c["methods"]):
            raise ValueError("INVALID_RESULT")
        for method, result in outcomes.items():
            if result.get("version", "v1") != c["versions"][method]:
                raise ValueError("INVALID_RESULT")
            order = result.get("order")
            if order is not None:
                if (
                    not order
                    or any(type(p) is not int or p <= 0 for p in order)
                    or len(order) != len(set(order))
                    or set(order) != set(self.store["catalogs"][c["catalog"]]["products"])
                    or result.get("error")
                ):
                    raise ValueError("INVALID_RESULT")
            elif result.get("error") not in (
                "PHOTO_REFUSED",
                "RESOURCE_STOP",
                "UNAVAILABLE",
                "INCOMPATIBLE_PROFILE",
                "TECHNICAL",
            ):
                raise ValueError("INVALID_RESULT")
        state = (
            "SUCCEEDED"
            if any(r.get("order") for r in outcomes.values())
            else "NO_RESULT"
            if all(r.get("error") == "PHOTO_REFUSED" for r in outcomes.values())
            else "FAILED"
        )
        c.update(
            state=state, outcomes=deepcopy(outcomes), completed=self.clock(), send_pending=False
        )
        self._retain_until(c)

    def delete(self, session, ident):
        c = self.read(session, ident)
        self.store["groups"][c["group"]]["deleted"] = True
        self._erase_group(c["group"])

    def annotation(self, session, ident):
        self._user(session, True)
        c = self.read(session, ident)
        g = self.store["groups"][c["group"]]
        labels = {
            other["target"]
            for other in self.store["groups"].values()
            if other["owner"] == g["owner"]
            and other["sha"] == g["sha"]
            and other.get("catalog") == g.get("catalog")
            and not other["deleted"]
            and "target" in other
        }
        target = next(iter(labels)) if len(labels) == 1 else None
        methods = {}
        for method, result in c["outcomes"].items():
            order = result.get("order", [])
            position = order.index(target) + 1 if target in order else None
            methods[method] = {
                "position": position,
                "hit": bool(position is not None and position <= 10),
            }
            if result.get("error"):
                methods[method]["reason"] = result["error"]
        return {
            "target": target,
            "methods": methods,
            "status": "known"
            if target in self.store["catalogs"][c["catalog"]]["products"]
            else "unknown"
            if target is None
            else "outside_catalog",
        }

    def stats(self, session):
        self._user(session, True)
        records = {}
        evaluated = {}
        labels = {}
        methods = {}
        history = self.history(session)
        for c in history:
            g = self.store["groups"][c["group"]]
            photo = (g["sha"], c["catalog"])
            if "target" in g:
                labels.setdefault(photo, set()).add(g["target"])
        for c in sorted(history, key=lambda c: (c.get("completed", float("inf")), c["id"])):
            g = self.store["groups"][c["group"]]
            photo = (g["sha"], c["catalog"])
            targets = labels.get(photo, set())
            if len(targets) != 1:
                continue
            target = next(iter(targets))
            if target not in self.store["catalogs"][c["catalog"]]["products"]:
                continue
            for method, r in c["outcomes"].items():
                version = c["versions"][method]
                metric = methods.setdefault(
                    method + "@" + version, {"n": 0, "hits": 0, "excluded": 0, "accuracy": None}
                )
                key = (*photo, method, version)
                if key in records:
                    continue
                if r.get("error") not in (None, "PHOTO_REFUSED"):
                    metric["excluded"] += 1
                    continue
                records[key] = True
                evaluated.setdefault(method + "@" + version, set()).add(photo)
                metric["n"] += 1
                metric["hits"] += target in r.get("order", [])[:10]
        for value in methods.values():
            value["accuracy"] = value["hits"] / value["n"] if value["n"] else None
        return {
            "n": sum(v["n"] for v in methods.values()),
            "hits": sum(v["hits"] for v in methods.values()),
            "methods": methods,
            "shared_n": len(set.intersection(*evaluated.values()))
            if len(evaluated) == len(methods) and evaluated
            else 0,
        }

    def pending(self):
        result = []
        for c in self.store["checks"].values():
            try:
                self._group(c["owner"], c["group"])
            except ValueError:
                continue
            if c.get("send_pending") and c["state"] == "QUEUED":
                result.append(c["id"])
        return result

    def sent(self, ident):
        c = self._active(ident)
        c["send_pending"] = False
