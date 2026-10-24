"""Stand metadata. No connections or DDL are run on import."""

import hashlib
import json
import re
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    and_,
    case,
    func,
    or_,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert

from product_search.search.stand_application import _verified_result, selection_value
from product_search.search.stand_contracts import StandError
from product_search.search.stand_ranking import (
    COMBINATIONS,
    CombinationResult,
    Match,
    RankedItem,
    Ranking,
)

metadata = MetaData()

corpus = Table(
    "stand_corpus",
    metadata,
    Column("corpus_version", Text, primary_key=True),
    Column("manifest_ref", Text, nullable=False),
    Column("digest", Text, nullable=False),
    Column("profiles", JSONB, nullable=False),
)
processing = Table(
    "stand_processing",
    metadata,
    Column("id", Text, primary_key=True),
    Column("fingerprint", Text, nullable=False),
    Column("profiles", JSONB, nullable=False),
)
query = Table(
    "stand_query",
    metadata,
    Column("id", Text, primary_key=True),
    Column("processing_id", Text, ForeignKey("stand_processing.id"), nullable=False),
    Column("payload", JSONB, nullable=False),
)
groups = Table(
    "stand_groups",
    metadata,
    Column("group_id", Text, primary_key=True),
    Column("root_id", Text, unique=True, nullable=False),
    Column("corpus_version", Text, ForeignKey("stand_corpus.corpus_version"), nullable=False),
    Column("query_id", Text, ForeignKey("stand_query.id"), nullable=False),
    Column("processing_id", Text, ForeignKey("stand_processing.id"), nullable=False),
    Column("control", JSONB, nullable=False),
)
checks = Table(
    "stand_checks",
    metadata,
    Column("id", Text, primary_key=True),
    Column("group_id", Text, ForeignKey("stand_groups.group_id"), nullable=False),
    Column("parent_id", Text),
    Column("kind", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("stage", Text, nullable=False),
    Column("outcome", Text),
    Column("selection", JSONB(none_as_null=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    Column("history_status", Text, nullable=False),
    Column("cleanup_status", Text, nullable=False),
    Column("diagnostics", JSONB, nullable=False),
    Column("delete_state", Text, nullable=False, server_default="ACTIVE"),
    Column("delete_plan", JSONB(none_as_null=True)),
    CheckConstraint("kind IN ('INITIAL','MASK_RECALCULATION')", name="stand_check_kind"),
    CheckConstraint(
        "state IN ('QUEUED','RUNNING','COMPLETED','FAILED','INTERRUPTED')", name="stand_check_state"
    ),
    CheckConstraint("(kind='INITIAL' OR selection IS NOT NULL)", name="stand_recalc_selection"),
    CheckConstraint(
        "(delete_state='ACTIVE' AND delete_plan IS NULL) OR "
        "(delete_state='PENDING' AND delete_plan IS NOT NULL)",
        name="stand_delete_plan",
    ),
)
Index(
    "stand_one_active",
    text("(1)"),
    unique=True,
    postgresql_where=checks.c.state.in_(["QUEUED", "RUNNING"]),
    _table=checks,
)
commands = Table(
    "stand_commands",
    metadata,
    Column("key", Text, primary_key=True),
    Column("digest", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("base_id", Text),
    Column("check_id", Text, nullable=False),
    Column("deleted", Boolean, nullable=False),
)
assets = Table(
    "stand_assets",
    metadata,
    Column("id", Text, primary_key=True),
    Column("kind", Text, nullable=False),
    Column("scope", Text, nullable=False),
    Column("content_ref", Text),
    Column("digest", Text),
    Column("mime", Text),
    Column("bytes", Integer),
    Column("availability", Text, nullable=False),
    CheckConstraint("scope IN ('STAND','CORPUS')", name="stand_asset_scope"),
    CheckConstraint("bytes IS NULL OR bytes >= 0", name="stand_asset_size"),
)
units = Table(
    "stand_units",
    metadata,
    Column("check_id", Text, ForeignKey("stand_checks.id"), primary_key=True),
    Column("combination", Text, primary_key=True),
    Column("kind", Text, primary_key=True),
    Column("unit_key", Text, primary_key=True),
    Column("asset_id", Text, ForeignKey("stand_assets.id"), nullable=False),
    Column("digest", Text, nullable=False),
    CheckConstraint("kind IN ('MATCH','RANKING')", name="stand_unit_kind"),
)
uses = Table(
    "stand_asset_uses",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("asset_id", Text, ForeignKey("stand_assets.id"), nullable=False),
    Column("check_id", Text, ForeignKey("stand_checks.id")),
    Column("query_id", Text, ForeignKey("stand_query.id")),
    CheckConstraint("(check_id IS NULL) <> (query_id IS NULL)", name="stand_asset_owner_xor"),
    UniqueConstraint("asset_id", "check_id", name="stand_asset_check_unique"),
    UniqueConstraint("asset_id", "query_id", name="stand_asset_query_unique"),
)


class StandRepository:
    def __init__(self, engine, *, artifacts=None, bindings=None):
        self.engine = engine
        self.artifacts, self.bindings = artifacts, bindings

    def accept(self, snapshots, command, check):
        """Caller holds shared admission. Initial metadata and key commit together."""
        with self.engine.begin() as connection:
            for table_name, values in snapshots:
                connection.execute(metadata.tables[table_name].insert(), values)
            connection.execute(checks.insert(), check)
            connection.execute(commands.insert(), command)


def _current_refs(record, *, query_refs=True):
    """Known producer references, including output from a failed final metadata save."""
    if record is None:
        return set()
    refs = set()
    for combination in record.get("result", ()):
        for item in (*combination.matches, *combination.rankings):
            payload = json.dumps(
                asdict(item), allow_nan=False, sort_keys=True, separators=(",", ":")
            ).encode()
            refs.add(hashlib.sha256(payload).hexdigest())
    if query_refs:
        refs.add(record.get("photo_ref"))
        document = record.get("query") or {}
        refs.add(document.get("vectors_ref"))
        for region in document.get("regions", ()):
            refs.update((region.get("mask_ref"), region.get("crop_ref")))
    refs.discard(None)
    if any(type(ref) is not str or re.fullmatch("[0-9a-f]{64}", ref) is None for ref in refs):
        raise StandError("DELETE_FAILED")
    return refs


def _plain(value):
    return json.loads(json.dumps(value, allow_nan=False))


def _time(value):
    return None if value is None else datetime.fromisoformat(value)


def _stamp(value):
    return None if value is None else value.isoformat().replace("+00:00", "Z")


def _immutable(connection, table, values):
    connection.execute(pg_insert(table).values(**values).on_conflict_do_nothing())
    condition = [column == values[column.name] for column in table.primary_key.columns]
    existing = connection.execute(select(table).where(*condition)).mappings().one()
    if any(existing[key] != value for key, value in values.items()):
        raise StandError("STORAGE_ERROR")


def _image_asset(connection, values):
    connection.execute(pg_insert(assets).values(**values).on_conflict_do_nothing())
    current = connection.execute(select(assets).where(assets.c.id == values["id"])).mappings().one()
    if (
        current["kind"] not in ("ORIGINAL", "IMAGE")
        or any(current[k] != v for k, v in values.items() if k not in ("kind", "mime"))
        or current["mime"] not in (None, values["mime"])
    ):
        raise StandError("STORAGE_ERROR")


def _check_values(record):
    selection = record.get("selection")
    if selection is not None and not isinstance(selection, dict):
        selection = asdict(selection)
    return {
        "state": record["state"],
        "stage": record["stage"],
        "outcome": record.get("outcome"),
        "selection": _plain(selection),
        "started_at": _time(record.get("started_at")),
        "finished_at": _time(record.get("finished_at")),
        "history_status": record["history_status"],
        "cleanup_status": record["cleanup_status"],
        "diagnostics": {
            key: record.get(key)
            for key in ("completeness", "error", "elapsed_ms", "duration_ms", "current_model")
        },
    }


class StandHistory(StandRepository):
    def interrupt_unfinished(self, at):
        """Caller holds the exclusive recovered runtime lease; no ML or resume."""
        with self.engine.begin() as connection:
            result = connection.execute(
                checks.update()
                .where(checks.c.state.in_(("QUEUED", "RUNNING")))
                .values(
                    state="INTERRUPTED",
                    outcome="RESTART_INTERRUPTED",
                    finished_at=_time(at),
                    cleanup_status="CONFIRMED",
                    history_status="SAVED",
                    diagnostics=checks.c.diagnostics.op("||")(
                        {
                            "error": {
                                "code": "RESTART_INTERRUPTED",
                                "message": "Check interrupted by restart",
                            }
                        }
                    ),
                )
            )
            return result.rowcount

    """Map the application History port to short SQL transactions and private files."""

    def __init__(self, engine, *, artifacts, bindings):
        super().__init__(engine, artifacts=artifacts, bindings=deepcopy(bindings))

    def accept(self, command, record):
        if record["kind"] == "MASK_RECALCULATION":
            return self._accept_variant(command, record)
        if (
            record["kind"] != "INITIAL"
            or command["kind"] != "INITIAL"
            or command["check_id"] != record["id"]
            or record["corpus_version"] != self.bindings["corpus"]["corpus_version"]
            or record["processing_id"] != self.bindings["processing"]["id"]
            or tuple(self.bindings["corpus"]["profiles"]["catalog_photo_ids"])
            != record["catalog_photo_ids"]
            or record["photo_ref"] != record["photo_sha"]
        ):
            raise StandError("STORAGE_ERROR")
        original = self.artifacts.read(record["photo_ref"])
        identifier = record["id"]
        with self.engine.begin() as connection:
            _immutable(connection, corpus, _plain(self.bindings["corpus"]))
            _immutable(connection, processing, _plain(self.bindings["processing"]))
            connection.execute(
                query.insert(),
                {
                    "id": identifier,
                    "processing_id": record["processing_id"],
                    "payload": {
                        "original": record["photo_ref"],
                        "photo_sha": record["photo_sha"],
                        "query": record.get("query"),
                    },
                },
            )
            connection.execute(
                groups.insert(),
                {
                    "group_id": identifier,
                    "root_id": identifier,
                    "corpus_version": record["corpus_version"],
                    "query_id": identifier,
                    "processing_id": record["processing_id"],
                    "control": {"input": record["expected_source_row_input"]},
                },
            )
            connection.execute(
                checks.insert(),
                dict(
                    id=identifier,
                    group_id=identifier,
                    parent_id=None,
                    kind="INITIAL",
                    created_at=_time(record["created_at"]),
                    **_check_values(record),
                ),
            )
            _image_asset(
                connection,
                {
                    "id": record["photo_ref"],
                    "kind": "ORIGINAL",
                    "scope": "STAND",
                    "content_ref": record["photo_ref"],
                    "digest": record["photo_sha"],
                    "mime": record.get("photo_mime"),
                    "bytes": len(original),
                    "availability": "AVAILABLE",
                },
            )
            connection.execute(
                uses.insert(), {"asset_id": record["photo_ref"], "query_id": identifier}
            )
            connection.execute(commands.insert(), command)

    def _accept_variant(self, command, record):
        if (
            command["kind"] != "MASK_RECALCULATION"
            or command["check_id"] != record["id"]
            or command["base_id"] != record["parent_photo_check_id"]
        ):
            raise StandError("STORAGE_ERROR")
        with self.engine.begin() as connection:
            parent = (
                connection.execute(
                    select(checks.c.group_id, checks.c.delete_state, groups, query.c.payload)
                    .join(groups, checks.c.group_id == groups.c.group_id)
                    .join(query, groups.c.query_id == query.c.id)
                    .where(checks.c.id == command["base_id"])
                    .with_for_update(of=groups)
                )
                .mappings()
                .one()
            )
            if (
                parent["delete_state"] != "ACTIVE"
                or parent["root_id"] != record["root_photo_check_id"]
                or parent["query_id"] != record["query_representation_id"]
                or parent["processing_id"] != record["processing_id"]
                or parent["corpus_version"] != record["corpus_version"]
                or parent["control"]["input"] != record["expected_source_row_input"]
                or parent["payload"]["photo_sha"] != record["photo_sha"]
                or parent["payload"]["original"] != record["photo_ref"]
                or parent["payload"]["query"] != _plain(record["query"])
            ):
                raise StandError("STORAGE_ERROR")
            connection.execute(
                checks.insert(),
                dict(
                    id=record["id"],
                    group_id=parent["group_id"],
                    parent_id=command["base_id"],
                    kind="MASK_RECALCULATION",
                    created_at=_time(record["created_at"]),
                    **_check_values(record),
                ),
            )
            connection.execute(commands.insert(), command)

    def lookup(self, key):
        with self.engine.connect() as connection:
            row = (
                connection.execute(select(commands).where(commands.c.key == key)).mappings().first()
            )
            return None if row is None else dict(row)

    def _prepare_query(self, record):
        document = record.get("query")
        if document is None:
            return None, {}
        document = _plain(document)
        if (
            document["processing_id"] != record["processing_id"]
            or document["photo_sha"] != record["photo_sha"]
            or document["completeness"] != "COMPLETE"
        ):
            raise StandError("STORAGE_ERROR")
        if document["status"] == "NO_NAILS":
            if document["regions"] or document["vectors_ref"] is not None:
                raise StandError("STORAGE_ERROR")
        elif document["status"] == "OK":
            self.artifacts.read_query_vectors(document, record["processing_id"])
        else:
            raise StandError("STORAGE_ERROR")
        refs = {}
        for region in document["regions"]:
            for key in ("mask_ref", "crop_ref"):
                refs[region[key]] = ("IMAGE", "image/png")
        if document["vectors_ref"] is not None:
            refs[document["vectors_ref"]] = ("VECTORS", "application/json")
        prepared = {}
        for ref, (kind, mime) in refs.items():
            payload = self.artifacts.read(ref, max_bytes=20971520)
            prepared[ref] = {
                "id": ref,
                "kind": kind,
                "scope": "STAND",
                "content_ref": ref,
                "digest": ref,
                "mime": mime,
                "bytes": len(payload),
                "availability": "AVAILABLE",
            }
        return document, prepared

    def _bind_query(self, connection, current, record, document, prepared):
        if document is None:
            return
        stored = (
            connection.execute(
                select(query).where(query.c.id == current["query_id"]).with_for_update()
            )
            .mappings()
            .one()
        )
        payload = stored["payload"]
        if (
            payload["photo_sha"] != record["photo_sha"]
            or stored["processing_id"] != record["processing_id"]
            or (payload.get("query") is not None and payload["query"] != document)
        ):
            raise StandError("STORAGE_ERROR")
        for values in prepared.values():
            if values["kind"] == "IMAGE":
                _image_asset(connection, values)
            else:
                _immutable(connection, assets, values)
            connection.execute(
                pg_insert(uses)
                .values(asset_id=values["id"], query_id=current["query_id"])
                .on_conflict_do_nothing()
            )
        connection.execute(
            query.update()
            .where(query.c.id == current["query_id"])
            .values(payload={**payload, "query": document})
        )

    def _read_query(self, row, owned, missing):
        document = row["payload"].get("query")
        if document is None:
            return None
        document = _plain(document)
        unavailable = False
        for region in document["regions"]:
            for key, kind in (("mask_ref", "QUERY_MASK"), ("crop_ref", "QUERY_CROP")):
                ref = region[key]
                try:
                    self._query_file(ref, owned, "IMAGE", "image/png")
                except (StandError, ValueError, TypeError):
                    region[key] = None
                    unavailable = True
                    missing.append({"kind": kind, "ordinal": region["ordinal"]})
        if document["status"] == "OK":
            try:
                self._query_file(document["vectors_ref"], owned, "VECTORS", "application/json")
                self.artifacts.read_query_vectors(document, row["processing_id"])
            except (StandError, ValueError, TypeError):
                document["vectors_ref"] = None
                unavailable = True
                missing.append({"kind": "QUERY_VECTORS"})
        if unavailable:
            document["completeness"] = "PARTIAL"
        return document

    def _query_file(self, ref, owned, kind, mime):
        asset = owned.get(ref)
        if (
            asset is None
            or asset["kind"] not in (("ORIGINAL", "IMAGE") if kind == "IMAGE" else (kind,))
            or (
                asset["scope"] != "STAND"
                or asset["availability"] != "AVAILABLE"
                or asset["content_ref"] != ref
                or asset["digest"] != ref
                or asset["mime"] not in (None, mime)
            )
        ):
            raise StandError("ASSET_UNAVAILABLE")
        payload = self.artifacts.read(ref, max_bytes=20971520)
        if len(payload) != asset["bytes"]:
            raise StandError("ASSET_UNAVAILABLE")
        return payload

    def save(self, record):
        query_document, query_assets = self._prepare_query(record)
        result = record.get("result", ())
        if result:
            _verified_result(
                result,
                record["catalog_photo_ids"],
                selection_value(record["selection"])
                if record["kind"] == "MASK_RECALCULATION"
                else None,
            )
        prepared = []
        for combination in result:
            for kind, items in (("MATCH", combination.matches), ("RANKING", combination.rankings)):
                for item in items:
                    payload = json.dumps(
                        asdict(item), allow_nan=False, sort_keys=True, separators=(",", ":")
                    ).encode()
                    ref = self.artifacts.publish(payload, "application/json")
                    key = item.photo_id if kind == "MATCH" else item.formula
                    prepared.append((combination.combination, kind, key, ref, len(payload)))
        with self.engine.begin() as connection:
            current = (
                connection.execute(
                    select(
                        checks,
                        groups.c.root_id,
                        groups.c.corpus_version,
                        groups.c.processing_id,
                        groups.c.query_id,
                    )
                    .join(groups, checks.c.group_id == groups.c.group_id)
                    .where(checks.c.id == record["id"])
                    .with_for_update(of=checks)
                )
                .mappings()
                .one()
            )
            if (
                current["delete_state"] != "ACTIVE"
                or current["root_id"] != record["root_photo_check_id"]
                or current["corpus_version"] != record["corpus_version"]
                or current["processing_id"] != record["processing_id"]
            ):
                raise StandError("STORAGE_ERROR")
            self._bind_query(connection, current, record, query_document, query_assets)
            for combination, kind, key, ref, size in prepared:
                _immutable(
                    connection,
                    assets,
                    {
                        "id": ref,
                        "kind": kind,
                        "scope": "STAND",
                        "content_ref": ref,
                        "digest": ref,
                        "mime": "application/json",
                        "bytes": size,
                        "availability": "AVAILABLE",
                    },
                )
                _immutable(
                    connection,
                    units,
                    {
                        "check_id": record["id"],
                        "combination": combination,
                        "kind": kind,
                        "unit_key": key,
                        "asset_id": ref,
                        "digest": ref,
                    },
                )
                connection.execute(
                    pg_insert(uses)
                    .values(asset_id=ref, check_id=record["id"])
                    .on_conflict_do_nothing()
                )
            connection.execute(
                checks.update().where(checks.c.id == record["id"]).values(**_check_values(record))
            )

    def pending_deletions(self):
        with self.engine.connect() as connection:
            return tuple(
                connection.scalars(
                    select(checks.c.id)
                    .where(checks.c.delete_state == "PENDING")
                    .order_by(checks.c.id)
                )
            )

    def deletion_state(self, check_id):
        with self.engine.connect() as connection:
            return connection.scalar(select(checks.c.delete_state).where(checks.c.id == check_id))

    def begin_delete(self, check_id, *, current=None):
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    select(checks, groups.c.query_id, groups.c.root_id)
                    .join(groups, checks.c.group_id == groups.c.group_id)
                    .where(checks.c.id == check_id)
                    .with_for_update(of=groups)
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            if row["delete_state"] == "PENDING":
                return deepcopy(row["delete_plan"])
            if current is not None and (
                current["id"] != check_id or current["root_photo_check_id"] != row["root_id"]
            ):
                raise StandError("DELETE_FAILED")
            other = connection.scalar(
                select(func.count())
                .select_from(checks)
                .join(groups, checks.c.group_id == groups.c.group_id)
                .where(
                    groups.c.query_id == row["query_id"],
                    checks.c.id != check_id,
                    checks.c.delete_state == "ACTIVE",
                )
            )
            release_query = other == 0
            owner = uses.c.check_id == check_id
            if release_query:
                owner = or_(owner, uses.c.query_id == row["query_id"])
            owned = (
                connection.execute(
                    select(assets).join(uses, uses.c.asset_id == assets.c.id).where(owner)
                )
                .mappings()
                .all()
            )
            refs = {ref: "STAND" for ref in _current_refs(current, query_refs=release_query)}
            for asset in owned:
                if asset["scope"] == "STAND" and (
                    asset["id"] != asset["content_ref"] or asset["id"] != asset["digest"]
                ):
                    raise StandError("DELETE_FAILED")
                refs[asset["id"]] = asset["scope"]
            plan = {
                "version": 1,
                "check_id": check_id,
                "group_id": row["group_id"],
                "query_id": row["query_id"],
                "assets": [
                    {"id": ref, "scope": scope, "done": False}
                    for ref, scope in sorted(refs.items())
                ],
            }
            connection.execute(
                checks.update()
                .where(checks.c.id == check_id)
                .values(delete_state="PENDING", delete_plan=plan)
            )
            connection.execute(
                commands.update().where(commands.c.check_id == check_id).values(deleted=True)
            )
            connection.execute(uses.delete().where(owner))
            return plan

    def current_asset_refs(self, records):
        return frozenset(ref for record in records for ref in _current_refs(record))

    def asset_used(self, ref, *, current=()):
        if ref in current:
            return True
        with self.engine.connect() as connection:
            return bool(
                connection.scalar(select(uses.c.id).where(uses.c.asset_id == ref).limit(1))
                is not None
                or connection.scalar(
                    select(units.c.check_id)
                    .join(checks, checks.c.id == units.c.check_id)
                    .where(units.c.asset_id == ref, checks.c.delete_state == "ACTIVE")
                    .limit(1)
                )
                is not None
            )

    def deletion_step(self, check_id, ref):
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    select(checks.c.delete_state, checks.c.delete_plan)
                    .where(checks.c.id == check_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            plan = deepcopy(row["delete_plan"])
            if row["delete_state"] != "PENDING" or plan["check_id"] != check_id:
                raise StandError("DELETE_FAILED")
            part = next(p for p in plan["assets"] if p["id"] == ref)
            part["done"] = True
            connection.execute(
                checks.update().where(checks.c.id == check_id).values(delete_plan=plan)
            )

    def finish_delete(self, check_id):
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    select(checks, groups.c.query_id)
                    .join(groups, checks.c.group_id == groups.c.group_id)
                    .where(checks.c.id == check_id)
                    .with_for_update(of=groups)
                )
                .mappings()
                .first()
            )
            if row is None:
                return
            plan = row["delete_plan"]
            if (
                row["delete_state"] != "PENDING"
                or plan["version"] != 1
                or plan["check_id"] != check_id
                or plan["group_id"] != row["group_id"]
                or plan["query_id"] != row["query_id"]
                or any(p["done"] is not True for p in plan["assets"])
            ):
                raise StandError("DELETE_FAILED")
            connection.execute(units.delete().where(units.c.check_id == check_id))
            connection.execute(checks.delete().where(checks.c.id == check_id))
            remaining = connection.scalar(
                select(func.count()).select_from(checks).where(checks.c.group_id == row["group_id"])
            )
            if not remaining:
                connection.execute(groups.delete().where(groups.c.group_id == row["group_id"]))
                others = connection.scalar(
                    select(func.count())
                    .select_from(groups)
                    .where(groups.c.query_id == row["query_id"])
                )
                if not others:
                    connection.execute(uses.delete().where(uses.c.query_id == row["query_id"]))
                    connection.execute(query.delete().where(query.c.id == row["query_id"]))
            refs = [p["id"] for p in plan["assets"] if p["scope"] == "STAND"]
            connection.execute(
                assets.delete().where(
                    assets.c.id.in_(refs),
                    assets.c.scope == "STAND",
                    ~select(uses.c.id).where(uses.c.asset_id == assets.c.id).exists(),
                    ~select(units.c.check_id).where(units.c.asset_id == assets.c.id).exists(),
                )
            )

    def page(self, *, root_id, after, limit):
        # Metadata only: listing never opens query vectors or ranking/match files.
        summary = (
            select(
                groups.c.root_id.label("root_photo_check_id"),
                (func.max(case((checks.c.id == groups.c.root_id, 1), else_=0)) == 0).label(
                    "root_deleted"
                ),
                func.count().label("check_count"),
                func.max(checks.c.created_at).label("latest_created_at"),
            )
            .join(checks, checks.c.group_id == groups.c.group_id)
            .where(checks.c.delete_state == "ACTIVE")
            .group_by(groups.c.root_id)
            .subquery()
        )
        with self.engine.connect() as connection:
            if root_id is None:
                statement = select(summary)
                if after is not None:
                    at, key = after
                    statement = statement.where(
                        or_(
                            summary.c.latest_created_at < _time(at),
                            and_(
                                summary.c.latest_created_at == _time(at),
                                summary.c.root_photo_check_id > key,
                            ),
                        )
                    )
                rows = (
                    connection.execute(
                        statement.order_by(
                            summary.c.latest_created_at.desc(), summary.c.root_photo_check_id
                        ).limit(limit + 1)
                    )
                    .mappings()
                    .all()
                )
                more = len(rows) > limit
                result = [
                    dict(row, latest_created_at=_stamp(row["latest_created_at"]))
                    for row in rows[:limit]
                ]
                key = (
                    (result[-1]["latest_created_at"], result[-1]["root_photo_check_id"])
                    if more
                    else None
                )
                return {"groups": result, "next_key": key}
            group = (
                connection.execute(select(summary).where(summary.c.root_photo_check_id == root_id))
                .mappings()
                .first()
            )
            if group is None:
                raise StandError("NOT_FOUND")
            original = (
                select(assets.c.id)
                .join(uses, uses.c.asset_id == assets.c.id)
                .where(
                    uses.c.query_id == query.c.id,
                    assets.c.id == query.c.payload["original"].astext,
                    assets.c.digest == query.c.payload["photo_sha"].astext,
                    assets.c.content_ref == assets.c.id,
                    assets.c.scope == "STAND",
                    assets.c.availability == "AVAILABLE",
                    assets.c.kind.in_(("ORIGINAL", "IMAGE")),
                )
                .correlate(query)
                .limit(1)
                .scalar_subquery()
            )
            statement = (
                select(
                    checks.c.id,
                    checks.c.kind,
                    checks.c.parent_id,
                    checks.c.created_at,
                    checks.c.state,
                    checks.c.outcome,
                    checks.c.diagnostics,
                    groups.c.control,
                    original.label("photo_ref"),
                )
                .join(groups, checks.c.group_id == groups.c.group_id)
                .join(query, groups.c.query_id == query.c.id)
                .where(groups.c.root_id == root_id, checks.c.delete_state == "ACTIVE")
            )
            if after is not None:
                at, key = after
                statement = statement.where(
                    or_(
                        checks.c.created_at < _time(at),
                        and_(checks.c.created_at == _time(at), checks.c.id > key),
                    )
                )
            rows = (
                connection.execute(
                    statement.order_by(checks.c.created_at.desc(), checks.c.id).limit(limit + 1)
                )
                .mappings()
                .all()
            )
        items = [
            {
                "id": row["id"],
                "kind": row["kind"],
                "parent_photo_check_id": row["parent_id"],
                "root_photo_check_id": root_id,
                "created_at": _stamp(row["created_at"]),
                "state": row["state"],
                "outcome": row["outcome"],
                "expected_source_row_input": row["control"]["input"],
                "duration_ms": row["diagnostics"].get("duration_ms"),
                "photo_ref": row["photo_ref"],
            }
            for row in rows[:limit]
        ]
        return {
            "group": {k: group[k] for k in ("root_photo_check_id", "root_deleted", "check_count")},
            "items": items,
            "next_key": (items[-1]["created_at"], items[-1]["id"]) if len(rows) > limit else None,
        }

    def get(self, check_id):
        with self.engine.connect() as connection:
            statement = (
                select(
                    checks,
                    groups.c.root_id,
                    groups.c.corpus_version,
                    groups.c.processing_id,
                    groups.c.control,
                    groups.c.query_id,
                    query.c.payload,
                    corpus.c.profiles.label("corpus_profiles"),
                    processing.c.profiles.label("processing_profiles"),
                    processing.c.fingerprint.label("processing_fingerprint"),
                )
                .join(groups, checks.c.group_id == groups.c.group_id)
                .join(query, groups.c.query_id == query.c.id)
                .join(corpus, groups.c.corpus_version == corpus.c.corpus_version)
                .join(processing, groups.c.processing_id == processing.c.id)
                .where(checks.c.id == check_id, checks.c.delete_state == "ACTIVE")
            )
            row = connection.execute(statement).mappings().first()
            if row is None:
                return None
            parts = (
                connection.execute(
                    select(
                        units,
                        assets.c.digest.label("asset_digest"),
                        assets.c.content_ref,
                        assets.c.availability,
                        assets.c.scope,
                        assets.c.bytes.label("asset_bytes"),
                    )
                    .join(assets, units.c.asset_id == assets.c.id)
                    .where(units.c.check_id == check_id)
                )
                .mappings()
                .all()
            )
            original = (
                connection.execute(
                    select(assets)
                    .join(uses, uses.c.asset_id == assets.c.id)
                    .where(
                        uses.c.query_id == row["query_id"],
                        assets.c.id == row["payload"]["original"],
                    )
                )
                .mappings()
                .first()
            )
            query_owned = {
                a["id"]: a
                for a in connection.execute(
                    select(assets)
                    .join(uses, uses.c.asset_id == assets.c.id)
                    .where(uses.c.query_id == row["query_id"])
                ).mappings()
            }
        missing = []
        query_document = self._read_query(row, query_owned, missing)
        original_available = False
        try:
            ref = row["payload"]["original"]
            if (
                original is None
                or original["kind"] not in ("ORIGINAL", "IMAGE")
                or original["scope"] != "STAND"
                or original["availability"] != "AVAILABLE"
                or original["digest"] != ref
                or original["content_ref"] != ref
                or row["payload"]["photo_sha"] != ref
            ):
                raise ValueError()
            if len(self.artifacts.read(ref)) != original["bytes"]:
                raise ValueError()
            original_available = True
        except (StandError, ValueError, TypeError, KeyError):
            missing.append({"kind": "ORIGINAL", "key": row["payload"]["original"]})
        combinations = {name: {"MATCH": [], "RANKING": []} for name, _ in COMBINATIONS}
        for unit in parts:
            try:
                if (
                    unit["digest"] != unit["asset_digest"]
                    or unit["digest"] != unit["asset_id"]
                    or unit["content_ref"] != unit["asset_id"]
                    or unit["availability"] != "AVAILABLE"
                    or unit["scope"] != "STAND"
                ):
                    raise ValueError()
                raw = self.artifacts.read(unit["asset_id"])
                if len(raw) != unit["asset_bytes"]:
                    raise ValueError()
                data = json.loads(raw)
                if unit["kind"] == "MATCH":
                    if data["photo_id"] != unit["unit_key"]:
                        raise ValueError()
                    data["pairs"] = tuple(
                        (a, b, c, tuple(tuple(x) for x in d)) for a, b, c, d in data["pairs"]
                    )
                    for key in (
                        "scores",
                        "excluded_query",
                        "excluded_candidate",
                        "unmatched_query",
                        "unmatched_candidate",
                    ):
                        data[key] = tuple(data[key])
                    item = Match(**data)
                else:
                    if data["formula"] != unit["unit_key"]:
                        raise ValueError()
                    item = Ranking(data["formula"], tuple(RankedItem(**x) for x in data["items"]))
                combinations[unit["combination"]][unit["kind"]].append(item)
            except (StandError, ValueError, TypeError, KeyError):
                missing.append(
                    {
                        "combination": unit["combination"],
                        "kind": unit["kind"],
                        "key": unit["unit_key"],
                    }
                )
        result = tuple(
            CombinationResult(
                name,
                tuple(
                    sorted(
                        value["RANKING"],
                        key=lambda v: (v.formula != "all_query_regions", v.formula),
                    )
                ),
                tuple(sorted(value["MATCH"], key=lambda v: v.photo_id)),
            )
            for name, value in combinations.items()
            if value["RANKING"] or value["MATCH"]
        )
        # Preserve the original candidate traversal order, not lexical aliases.
        photo_ids = tuple(row["corpus_profiles"]["catalog_photo_ids"])
        order = {photo: i for i, photo in enumerate(photo_ids)}
        result = tuple(
            CombinationResult(
                c.combination, c.rankings, tuple(sorted(c.matches, key=lambda m: order[m.photo_id]))
            )
            for c in result
        )
        declared = row["diagnostics"].get("completeness", "NONE")
        if declared == "COMPLETE":
            try:
                _verified_result(
                    result,
                    photo_ids,
                    selection_value(row["selection"])
                    if row["kind"] == "MASK_RECALCULATION"
                    else None,
                )
            except StandError:
                if not missing:
                    missing.append({"kind": "UNAVAILABLE_RESULT_PARTS"})
        completeness = ("PARTIAL" if result else "NONE") if missing else declared
        record = {
            "id": row["id"],
            "kind": row["kind"],
            "parent_photo_check_id": row["parent_id"],
            "root_photo_check_id": row["root_id"],
            "corpus_version": row["corpus_version"],
            "processing_id": row["processing_id"],
            "catalog_photo_ids": photo_ids,
            "processing": {
                **row["processing_profiles"],
                "id": row["processing_id"],
                "fingerprint": row["processing_fingerprint"],
            },
            "query_representation_id": row["query_id"],
            "state": row["state"],
            "stage": row["stage"],
            "outcome": row["outcome"],
            "created_at": _stamp(row["created_at"]),
            "started_at": _stamp(row["started_at"]),
            "finished_at": _stamp(row["finished_at"]),
            "selection": row["selection"],
            "expected_source_row_input": row["control"]["input"],
            "photo_ref": row["payload"]["original"] if original_available else None,
            "original_asset_id": row["payload"]["original"],
            "original_available": original_available,
            "photo_sha": row["payload"]["photo_sha"],
            "query": query_document,
            "history_status": "PARTIAL" if missing else row["history_status"],
            "cleanup_status": row["cleanup_status"],
            "result": result,
            "completeness": completeness,
            "missing_parts": missing,
        }
        for key in ("error", "elapsed_ms", "duration_ms", "current_model"):
            record[key] = row["diagnostics"].get(key)
        return record
