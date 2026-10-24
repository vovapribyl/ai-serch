from copy import deepcopy
from threading import RLock

import pytest

from product_search.search.stand_application import StandApplication
from product_search.search.stand_contracts import StandError


class History:
    def pending_deletions(self):
        return ()

    def __init__(self):
        self.records = {}
        self.commands = {}
        self.fail_accept = False
        self.fail_save = False

    def interrupt_unfinished(self, at):
        count = 0
        for record in self.records.values():
            if record["state"] in ("QUEUED", "RUNNING"):
                record.update(
                    state="INTERRUPTED",
                    outcome="RESTART_INTERRUPTED",
                    finished_at=at,
                    cleanup_status="CONFIRMED",
                )
                count += 1
        return count

    def lookup(self, key):
        return deepcopy(self.commands.get(key))

    def accept(self, command, check):
        if self.fail_accept:
            raise OSError("private path must not escape")
        self.commands[command["key"]] = deepcopy(command)
        self.records[check["id"]] = deepcopy(check)

    def save(self, check):
        if self.fail_save:
            raise OSError("write failed")
        self.records[check["id"]] = deepcopy(check)

    def get(self, check_id):
        return deepcopy(self.records.get(check_id))


class Jobs:
    def is_ready(self):
        return True

    def check_admission(self):
        if self.active is not None:
            raise StandError("BUSY")
        if self.cleanup_status == "UNCONFIRMED":
            raise StandError("CLEANUP_UNCONFIRMED")

    def __init__(self):
        self.guard = RLock()
        self.active = None
        self.cleanup_status = "CONFIRMED"
        self.calls = []

    def submit(self, cid, command):
        self.active = cid
        self.calls.append((cid, command))


@pytest.fixture
def app():
    return StandApplication(
        History(),
        Jobs(),
        iter(["first", "second"]).__next__,
        lambda: "2026-10-21T10:00:00Z",
        {
            "corpus_version": "frozen",
            "processing_id": "profile",
            "catalog_photo_ids": ("1",),
            "catalog_ready": True,
            "models_ready": True,
            "storage_ready": True,
        },
    )


def test_accept_is_durable_before_worker_and_duplicate_lookup_precedes_busy(app):
    check = app.accept_initial("key", "asset", "a" * 64, "18")
    assert check["id"] == "first" and check["state"] == "QUEUED"
    assert app.history.records["first"]["state"] == "QUEUED"
    assert len(app.jobs.calls) == 1
    assert app.accept_initial("key", "asset", "a" * 64, "18")["id"] == "first"
    assert len(app.jobs.calls) == 1
    with pytest.raises(StandError, match="BUSY"):
        app.accept_initial("other", "asset", "a" * 64)
    with pytest.raises(StandError, match="IDEMPOTENCY_CONFLICT"):
        app.accept_initial("key", "asset", "b" * 64, "18")


def test_failed_accept_never_starts_worker(app):
    app.history.fail_accept = True
    with pytest.raises(StandError, match="STORAGE_ERROR"):
        app.accept_initial("key", "asset", "a" * 64)
    assert not app.jobs.calls and app.jobs.active is None


def test_complete_in_memory_survives_final_history_failure_and_is_not_partial(app):
    app.accept_initial("key", "asset", "a" * 64)
    app.history.fail_save = True
    from product_search.search.stand_ranking import rank
    from tests.helpers.stand_fixtures import photo, product

    result = rank(photo(1), (product(1),))
    app.complete("first", result)
    check = app.get("first")
    assert check["state"] == "COMPLETED" and check["history_status"] == "FAILED"
    assert check["result"] == result and check["completeness"] == "COMPLETE"
    check["state"] = "changed by caller"
    assert app.get("first")["state"] == "COMPLETED"


def test_deleted_key_never_recreates_check(app):
    app.history.commands["key"] = {"key": "key", "deleted": True}
    with pytest.raises(StandError, match="PHOTO_CHECK_DELETED"):
        app.accept_initial("key", "asset", "a" * 64)
    assert not app.jobs.calls


def test_source_control_is_stored_as_text_and_never_becomes_matching_input(app):
    c = app.accept_initial("key", "asset", "a" * 64, "invalid")
    assert c["expected_source_row_input"] == "invalid"
    assert "control" not in app.jobs.calls[0][1]


def test_invalid_or_incomplete_worker_result_cannot_be_published_complete(app):
    app.accept_initial("key", "asset", "a" * 64)
    with pytest.raises(StandError, match="INVALID_OUTPUT"):
        app.complete("first", ("not a verified ranking",))
    assert app.get("first")["state"] == "QUEUED"


def test_truncated_ranking_cannot_be_labelled_complete(app):
    from dataclasses import replace

    from product_search.search.stand_ranking import rank
    from tests.helpers.stand_fixtures import photo, product

    app.context["catalog_photo_ids"] = ("1", "2")
    app.accept_initial("key", "asset", "a" * 64)
    result = rank(photo(1), (product(1), product(2)))
    first = result[0]
    truncated = replace(first.rankings[0], items=first.rankings[0].items[:1])
    forged = (replace(first, rankings=(truncated, first.rankings[1])),) + result[1:]
    with pytest.raises(StandError, match="INVALID_OUTPUT"):
        app.complete("first", forged)
    assert app.get("first")["state"] == "QUEUED"


def test_not_ready_is_rejected_before_durable_command(app):
    from product_search.infrastructure.stand_jobs import StandJobs
    from tests.test_stand_jobs import Driver

    app.jobs = StandJobs(Driver(), lambda: 0, None)
    with pytest.raises(StandError, match="STAND_NOT_READY"):
        app.accept_initial("key", "asset", "a" * 64)
    assert not app.history.commands and not app.history.records


def test_missing_all_catalog_matches_cannot_be_reported_complete(app):
    from dataclasses import replace

    from product_search.search.stand_ranking import rank
    from tests.helpers.stand_fixtures import photo, product

    app.accept_initial("key", "asset", "a" * 64)
    result = rank(photo(1), (product(1),))
    forged = tuple(
        replace(c, matches=(), rankings=tuple(replace(r, items=()) for r in c.rankings))
        for c in result
    )
    with pytest.raises(StandError, match="INVALID_OUTPUT"):
        app.complete("first", forged)
    assert app.get("first")["state"] == "QUEUED"


def test_failure_after_durable_accept_returns_failed_receipt_not_eternal_queue(app):
    def fail_start(*args):
        app.jobs.cleanup_status = "UNCONFIRMED"
        raise StandError("CLEANUP_UNCONFIRMED")

    app.jobs.submit = fail_start
    record = app.accept_initial("key", "asset", "a" * 64)
    assert record["state"] == "FAILED" and record["outcome"] == "TECHNICAL_ERROR"
    assert record["cleanup_status"] == "UNCONFIRMED"
    assert app.accept_initial("key", "asset", "a" * 64)["state"] == "FAILED"
