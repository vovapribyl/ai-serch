"""No database connections: check emitted schema and transaction boundaries."""

from contextlib import contextmanager
from datetime import UTC

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from product_search.infrastructure.stand_repository import StandRepository, metadata


def test_schema_has_independent_variant_refs_and_one_active_constraint():
    assert set(metadata.tables) == {
        "stand_corpus",
        "stand_processing",
        "stand_query",
        "stand_groups",
        "stand_checks",
        "stand_commands",
        "stand_units",
        "stand_assets",
        "stand_asset_uses",
    }
    checks = metadata.tables["stand_checks"]
    assert not checks.c.parent_id.foreign_keys
    assert not metadata.tables["stand_groups"].c.root_id.foreign_keys
    sql = str(
        CreateTable(metadata.tables["stand_asset_uses"]).compile(dialect=postgresql.dialect())
    )
    assert "check_id IS NULL" in sql and "query_id IS NULL" in sql
    ddl = " ".join(
        str(CreateIndex(i).compile(dialect=postgresql.dialect())) for i in checks.indexes
    )
    assert "UNIQUE" in ddl and "QUEUED" in ddl and "RUNNING" in ddl


class Tx:
    def __init__(self, fail=False):
        self.statements = []
        self.committed = False
        self.fail = fail

    @contextmanager
    def begin(self):
        try:
            yield self
        except Exception:
            self.statements = []
            raise
        else:
            self.committed = True

    def execute(self, statement, values=None):
        if self.fail and len(self.statements) == 1:
            raise RuntimeError("injected storage failure")
        self.statements.append((statement, values))


def test_receipt_and_check_are_in_one_transaction_and_failure_rolls_back():
    tx = Tx()
    repo = StandRepository(tx)
    repo.accept(
        [],
        {"key": "k", "digest": "sha", "kind": "INITIAL", "check_id": "c", "deleted": False},
        {"id": "c", "group_id": "g", "kind": "INITIAL", "state": "QUEUED", "stage": "WAITING"},
    )
    assert tx.committed and len(tx.statements) == 2
    tx = Tx(fail=True)
    with pytest.raises(RuntimeError):
        StandRepository(tx).accept([], {"key": "k"}, {"id": "c"})
    assert not tx.committed and tx.statements == []


def test_nullable_json_is_sql_null_not_a_json_null_literal():
    for name in ("selection", "delete_plan"):
        processor = (
            metadata.tables["stand_checks"].c[name].type.bind_processor(postgresql.dialect())
        )
        assert processor(None) is None


@pytest.mark.integration
def test_frozen_migration_upgrade_constraints_and_downgrade_on_owned_test_db():
    import importlib.util
    import os
    from datetime import datetime
    from pathlib import Path
    from uuid import uuid4

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import IntegrityError

    dsn = os.environ.get("STAND_TEST_DATABASE_URL")
    if os.environ.get("STAND_ALLOW_DB_TESTS") != "1" or not dsn:
        pytest.skip("requires separate owner-approved stand test database")
    url = make_url(dsn)
    if (
        url.drivername != "postgresql+psycopg"
        or url.host not in ("localhost", "127.0.0.1")
        or not url.database
        or not url.database.startswith("stand_test_")
    ):
        pytest.fail("stand test database identity rejected")
    migration_path = (
        Path(__file__).resolve().parents[1] / "migrations/versions/local_test_stand_v1.py"
    )
    spec = importlib.util.spec_from_file_location("stand_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine(url)
    schema = "stand_test_" + uuid4().hex
    try:
        with engine.begin() as conn:
            if conn.execute(text("SELECT current_database()")).scalar_one() != url.database:
                pytest.fail("stand database identity mismatch")
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            conn.execute(text(f'SET LOCAL search_path TO "{schema}", pg_catalog'))
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                conn.execute(text("INSERT INTO stand_corpus VALUES ('c','ref','digest','{}')"))
                conn.execute(text("INSERT INTO stand_processing VALUES ('p','fingerprint','{}')"))
                conn.execute(text("INSERT INTO stand_query VALUES ('q','p','{}')"))
                conn.execute(text("INSERT INTO stand_groups VALUES ('g','root','c','q','p','{}')"))
                values = {
                    "id": "first",
                    "group_id": "g",
                    "kind": "INITIAL",
                    "state": "QUEUED",
                    "stage": "WAITING",
                    "created_at": datetime.now(UTC),
                    "history_status": "SAVED",
                    "cleanup_status": "NOT_STARTED",
                    "diagnostics": {},
                    "selection": None,
                    "delete_plan": None,
                }
                conn.execute(metadata.tables["stand_checks"].insert(), values)
                with pytest.raises(IntegrityError), conn.begin_nested():
                    conn.execute(
                        metadata.tables["stand_checks"].insert(), dict(values, id="second")
                    )
                with pytest.raises(IntegrityError), conn.begin_nested():
                    conn.execute(
                        text(
                            "INSERT INTO stand_assets VALUES ('a','MASK','WRONG',NULL,NULL,NULL,NULL,'AVAILABLE')"
                        )
                    )
                migration.downgrade()
                assert (
                    conn.execute(
                        text(
                            "SELECT count(*) FROM information_schema.tables WHERE table_schema=:s"
                        ),
                        {"s": schema},
                    ).scalar_one()
                    == 0
                )
            conn.execute(text(f'DROP SCHEMA "{schema}"'))
    finally:
        engine.dispose()
