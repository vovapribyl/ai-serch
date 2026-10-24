"""Stand metadata only. No DDL on import; separate DB admission required."""

from alembic import op

revision = "0011_local_test_stand_v1"
down_revision = "0010_corpus_replenishment_v1"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE stand_assets (
	id TEXT NOT NULL,
	kind TEXT NOT NULL,
	scope TEXT NOT NULL,
	content_ref TEXT,
	digest TEXT,
	mime TEXT,
	bytes INTEGER,
	availability TEXT NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT stand_asset_scope CHECK (scope IN ('STAND','CORPUS')),
	CONSTRAINT stand_asset_size CHECK (bytes IS NULL OR bytes >= 0)
)

;

CREATE TABLE stand_commands (
	key TEXT NOT NULL,
	digest TEXT NOT NULL,
	kind TEXT NOT NULL,
	base_id TEXT,
	check_id TEXT NOT NULL,
	deleted BOOLEAN NOT NULL,
	PRIMARY KEY (key)
)

;

CREATE TABLE stand_corpus (
	corpus_version TEXT NOT NULL,
	manifest_ref TEXT NOT NULL,
	digest TEXT NOT NULL,
	profiles JSONB NOT NULL,
	PRIMARY KEY (corpus_version)
)

;

CREATE TABLE stand_processing (
	id TEXT NOT NULL,
	fingerprint TEXT NOT NULL,
	profiles JSONB NOT NULL,
	PRIMARY KEY (id)
)

;

CREATE TABLE stand_query (
	id TEXT NOT NULL,
	processing_id TEXT NOT NULL,
	payload JSONB NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(processing_id) REFERENCES stand_processing (id)
)

;

CREATE TABLE stand_groups (
	group_id TEXT NOT NULL,
	root_id TEXT NOT NULL,
	corpus_version TEXT NOT NULL,
	query_id TEXT NOT NULL,
	processing_id TEXT NOT NULL,
	control JSONB NOT NULL,
	PRIMARY KEY (group_id),
	UNIQUE (root_id),
	FOREIGN KEY(corpus_version) REFERENCES stand_corpus (corpus_version),
	FOREIGN KEY(query_id) REFERENCES stand_query (id),
	FOREIGN KEY(processing_id) REFERENCES stand_processing (id)
)

;

CREATE TABLE stand_checks (
	id TEXT NOT NULL,
	group_id TEXT NOT NULL,
	parent_id TEXT,
	kind TEXT NOT NULL,
	state TEXT NOT NULL,
	stage TEXT NOT NULL,
	outcome TEXT,
	selection JSONB,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	started_at TIMESTAMP WITH TIME ZONE,
	finished_at TIMESTAMP WITH TIME ZONE,
	history_status TEXT NOT NULL,
	cleanup_status TEXT NOT NULL,
	diagnostics JSONB NOT NULL,
	delete_state TEXT DEFAULT 'ACTIVE' NOT NULL,
	delete_plan JSONB,
	PRIMARY KEY (id),
	CONSTRAINT stand_check_kind CHECK (kind IN ('INITIAL','MASK_RECALCULATION')),
	CONSTRAINT stand_check_state CHECK (state IN ('QUEUED','RUNNING','COMPLETED','FAILED','INTERRUPTED')),
	CONSTRAINT stand_recalc_selection CHECK ((kind='INITIAL' OR selection IS NOT NULL)),
	CONSTRAINT stand_delete_plan CHECK ((delete_state='ACTIVE' AND delete_plan IS NULL) OR (delete_state='PENDING' AND delete_plan IS NOT NULL)),
	FOREIGN KEY(group_id) REFERENCES stand_groups (group_id)
)

;

CREATE TABLE stand_asset_uses (
	id SERIAL NOT NULL,
	asset_id TEXT NOT NULL,
	check_id TEXT,
	query_id TEXT,
	PRIMARY KEY (id),
	CONSTRAINT stand_asset_owner_xor CHECK ((check_id IS NULL) <> (query_id IS NULL)),
	CONSTRAINT stand_asset_check_unique UNIQUE (asset_id, check_id),
	CONSTRAINT stand_asset_query_unique UNIQUE (asset_id, query_id),
	FOREIGN KEY(asset_id) REFERENCES stand_assets (id),
	FOREIGN KEY(check_id) REFERENCES stand_checks (id),
	FOREIGN KEY(query_id) REFERENCES stand_query (id)
)

;

CREATE TABLE stand_units (
	check_id TEXT NOT NULL,
	combination TEXT NOT NULL,
	kind TEXT NOT NULL,
	unit_key TEXT NOT NULL,
	asset_id TEXT NOT NULL,
	digest TEXT NOT NULL,
	PRIMARY KEY (check_id, combination, kind, unit_key),
	CONSTRAINT stand_unit_kind CHECK (kind IN ('MATCH','RANKING')),
	FOREIGN KEY(check_id) REFERENCES stand_checks (id),
	FOREIGN KEY(asset_id) REFERENCES stand_assets (id)
)

;
CREATE UNIQUE INDEX stand_one_active ON stand_checks ((1)) WHERE state IN ('QUEUED', 'RUNNING');
"""
DOWNGRADE_SQL = """
DROP TABLE stand_units;
DROP TABLE stand_asset_uses;
DROP TABLE stand_checks;
DROP TABLE stand_groups;
DROP TABLE stand_query;
DROP TABLE stand_processing;
DROP TABLE stand_corpus;
DROP TABLE stand_commands;
DROP TABLE stand_assets;
"""


def upgrade():
    op.execute(UPGRADE_SQL)


def downgrade():
    op.execute(DOWNGRADE_SQL)
