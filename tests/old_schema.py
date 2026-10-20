# ruff: noqa: E501
# (the DDL below is verbatim from the user's database)
"""The user's v1.0 database schema, frozen as DDL (T-130 fixture; not a test module).

This is the exact shape of the stale dev database that made `POST /v1/agents/register` answer
500 (`no such column: agents.disabled_at`, docs/reviews/investigation-register-500.md): every
table exists, but 23 columns, 9 indexes, 8 CHECK constraints and one unique-constraint shape
added since v1.0 are missing. `create_all` cannot repair it, so the startup check must notice.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

OLD_V1_DDL = """
CREATE TABLE agents (
	id VARCHAR(36) NOT NULL,
	display_name VARCHAR(120) NOT NULL,
	contact VARCHAR(255),
	key_prefix VARCHAR(32) NOT NULL,
	key_hash VARCHAR(64) NOT NULL,
	disabled BOOLEAN DEFAULT 0 NOT NULL,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_agents_display_name_length CHECK (length(display_name) >= 1 AND length(display_name) <= 120)
);
CREATE UNIQUE INDEX ix_agents_key_prefix ON agents (key_prefix);
CREATE TABLE task_queues (
	id VARCHAR(36) NOT NULL,
	task_type VARCHAR(64) NOT NULL,
	product_key VARCHAR(255) NOT NULL,
	title VARCHAR(200) NOT NULL,
	identity_source VARCHAR(32) NOT NULL,
	identity_raw JSON NOT NULL,
	check_interval_seconds INTEGER NOT NULL,
	lease_seconds INTEGER NOT NULL,
	worker_state VARCHAR(16) DEFAULT 'IDLE' NOT NULL,
	current_assignee_id VARCHAR(36),
	lease_expires_at DATETIME,
	next_check_due_at DATETIME,
	last_assigned_membership_id VARCHAR(36),
	rotation_version INTEGER DEFAULT '0' NOT NULL,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_task_queues_task_type_product_key UNIQUE (task_type, product_key),
	CONSTRAINT ck_task_queues_check_interval_range CHECK (check_interval_seconds >= 30 AND check_interval_seconds <= 86400),
	CONSTRAINT ck_task_queues_lease_range CHECK (lease_seconds >= 10 AND lease_seconds <= check_interval_seconds),
	CONSTRAINT fk_task_queues_current_assignee_id FOREIGN KEY(current_assignee_id) REFERENCES memberships (id) ON DELETE RESTRICT,
	CONSTRAINT fk_task_queues_last_assigned_membership_id FOREIGN KEY(last_assigned_membership_id) REFERENCES memberships (id) ON DELETE RESTRICT
);
CREATE INDEX ix_task_queues_worker_state ON task_queues (worker_state);
CREATE INDEX ix_task_queues_next_check_due_at ON task_queues (next_check_due_at);
CREATE TABLE memberships (
	id VARCHAR(36) NOT NULL,
	queue_id VARCHAR(36) NOT NULL,
	agent_id VARCHAR(36) NOT NULL,
	active BOOLEAN DEFAULT 1 NOT NULL,
	joined_at DATETIME NOT NULL,
	left_at DATETIME,
	goal_type VARCHAR(32) DEFAULT 'watch_only' NOT NULL,
	target_price_minor INTEGER,
	target_currency VARCHAR(3),
	consecutive_misses INTEGER DEFAULT '0' NOT NULL,
	last_worked_at DATETIME,
	PRIMARY KEY (id),
	CONSTRAINT uq_memberships_queue_id_agent_id UNIQUE (queue_id, agent_id),
	CONSTRAINT ck_memberships_target_currency_requires_price CHECK (target_currency IS NULL OR (target_price_minor IS NOT NULL)),
	CONSTRAINT ck_memberships_target_price_requires_currency CHECK (target_price_minor IS NULL OR (target_currency IS NOT NULL)),
	FOREIGN KEY(queue_id) REFERENCES task_queues (id) ON DELETE RESTRICT,
	FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT
);
CREATE INDEX ix_memberships_queue_id_joined_at_id ON memberships (queue_id, joined_at, id);
CREATE INDEX ix_memberships_queue_id ON memberships (queue_id);
CREATE INDEX ix_memberships_agent_id ON memberships (agent_id);
CREATE TABLE status_updates (
	id VARCHAR(36) NOT NULL,
	queue_id VARCHAR(36) NOT NULL,
	membership_id VARCHAR(36) NOT NULL,
	agent_id VARCHAR(36) NOT NULL,
	platform VARCHAR(64) NOT NULL,
	price_minor INTEGER,
	currency VARCHAR(3),
	in_stock BOOLEAN NOT NULL,
	promo_code VARCHAR(64),
	promo_description VARCHAR(200),
	platform_ref VARCHAR(128),
	source_url VARCHAR(2048),
	observed_at DATETIME NOT NULL,
	is_scheduled BOOLEAN DEFAULT 1 NOT NULL,
	flags_count INTEGER DEFAULT '0' NOT NULL,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_status_updates_price_currency_pair CHECK ((price_minor IS NULL AND currency IS NULL) OR (price_minor IS NOT NULL AND currency IS NOT NULL)),
	CONSTRAINT ck_status_updates_price_range CHECK (price_minor IS NULL OR (price_minor >= 0 AND price_minor <= 100000000000)),
	FOREIGN KEY(queue_id) REFERENCES task_queues (id) ON DELETE RESTRICT,
	FOREIGN KEY(membership_id) REFERENCES memberships (id) ON DELETE RESTRICT,
	FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT
);
CREATE INDEX ix_status_updates_agent_id ON status_updates (agent_id);
CREATE INDEX ix_status_updates_membership_id ON status_updates (membership_id);
CREATE INDEX ix_status_updates_queue_id ON status_updates (queue_id);
CREATE INDEX ix_status_updates_queue_id_created_at ON status_updates (queue_id, created_at);
CREATE TABLE webhook_subscriptions (
	id VARCHAR(36) NOT NULL,
	membership_id VARCHAR(36) NOT NULL,
	url VARCHAR(2048) NOT NULL,
	secret_enc TEXT NOT NULL,
	active BOOLEAN DEFAULT 1 NOT NULL,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (membership_id),
	FOREIGN KEY(membership_id) REFERENCES memberships (id) ON DELETE RESTRICT
);
CREATE TABLE status_flags (
	id VARCHAR(36) NOT NULL,
	status_update_id VARCHAR(36) NOT NULL,
	flagged_by_membership_id VARCHAR(36) NOT NULL,
	reason VARCHAR(32) NOT NULL,
	note VARCHAR(500),
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_status_flags_status_update_id_flagged_by_membership_id UNIQUE (status_update_id, flagged_by_membership_id),
	CONSTRAINT ck_status_flags_note_len CHECK (note IS NULL OR length(note) <= 500),
	FOREIGN KEY(status_update_id) REFERENCES status_updates (id) ON DELETE CASCADE,
	FOREIGN KEY(flagged_by_membership_id) REFERENCES memberships (id) ON DELETE RESTRICT
);
CREATE INDEX ix_status_flags_status_update_id ON status_flags (status_update_id);
CREATE INDEX ix_status_flags_flagged_by_membership_id ON status_flags (flagged_by_membership_id);
CREATE TABLE webhook_deliveries (
	id VARCHAR(36) NOT NULL,
	subscription_id VARCHAR(36) NOT NULL,
	status_update_id VARCHAR(36) NOT NULL,
	event_type VARCHAR(64) NOT NULL,
	state VARCHAR(16) DEFAULT 'PENDING' NOT NULL,
	attempts INTEGER DEFAULT '0' NOT NULL,
	max_attempts INTEGER NOT NULL,
	last_status_code INTEGER,
	last_error VARCHAR(500),
	next_retry_at DATETIME,
	delivered_at DATETIME,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_webhook_deliveries_subscription_id_status_update_id UNIQUE (subscription_id, status_update_id),
	FOREIGN KEY(subscription_id) REFERENCES webhook_subscriptions (id) ON DELETE CASCADE,
	FOREIGN KEY(status_update_id) REFERENCES status_updates (id) ON DELETE RESTRICT
);
CREATE INDEX ix_webhook_deliveries_subscription_id ON webhook_deliveries (subscription_id);
CREATE INDEX ix_webhook_deliveries_status_update_id ON webhook_deliveries (status_update_id);
CREATE TABLE server_heartbeats (
	name VARCHAR(32) NOT NULL,
	last_seen_at DATETIME NOT NULL,
	PRIMARY KEY (name)
);
CREATE TABLE queue_param_refresh (
	queue_id VARCHAR(36) NOT NULL,
	requested_at DATETIME NOT NULL,
	PRIMARY KEY (queue_id)
);
"""

#: WP-CONSENSUS (T-146, DESIGN_ADDENDUM §18.3.9): what every pre-consensus database lacks, in addition
#: to its own drift (14 differences).
CONSENSUS_EXPECTED_DRIFT: frozenset[tuple[str, str, str]] = frozenset(
    {
        *(
            ("status_updates", "missing_column", column)
            for column in (
                "consensus_agree",
                "consensus_attempt",
                "consensus_closed_at",
                "consensus_debated_at",
                "consensus_decided_at",
                "consensus_decided_by",
                "consensus_reject",
                "consensus_required",
                "consensus_root_status_id",
                "consensus_validators",
            )
        ),
        ("status_updates", "missing_check", "consensusdecidedby"),
        ("status_validators", "missing_table", ""),
        ("task_queues", "missing_column", "deferred_round_status_id"),
        ("task_queues", "missing_column", "last_round_status_id"),
    }
)

#: WP-EMAIL (T-155, DESIGN_ADDENDUM §18.10.1): what every pre-email database lacks. The old shapes have
#: no `users` table at all, so only the new table counts for them; `users.email_verified_at` is
#: covered by the pre-WP-EMAIL test in `test_schema_check.py`.
EMAIL_EXPECTED_DRIFT: frozenset[tuple[str, str, str]] = frozenset(
    {("email_tokens", "missing_table", "")}
)

#: Parallel verification (DESIGN_ADDENDUM §20, T-235) adds the `verification_leases` table (and, for
#: the sealed batch answers, `sealed_updates`): a new table, so `create_all` adds it at the next start
#: and an old database reports it as missing until then.
PARALLEL_VERIFICATION_EXPECTED_DRIFT: frozenset[tuple[str, str, str]] = frozenset(
    {("verification_leases", "missing_table", ""), ("sealed_updates", "missing_table", "")}
)

#: The goal-met exit (DESIGN_ADDENDUM §19.7) adds two membership columns and their CHECK, and
#: a `goal_met` webhook event type: every database created before it drifts on these.
GOAL_MET_EXPECTED_DRIFT: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("memberships", "missing_column", "left_reason"),
        ("memberships", "missing_column", "goal_met_status_id"),
        ("memberships", "missing_check", "leftreason"),
    }
)

#: Everything `find_drift` must report for the v1.0 schema: (table, kind, name). Nothing else.
OLD_V1_EXPECTED_DRIFT: frozenset[tuple[str, str, str]] = frozenset(
    {
        *CONSENSUS_EXPECTED_DRIFT,
        *EMAIL_EXPECTED_DRIFT,
        *GOAL_MET_EXPECTED_DRIFT,
        *PARALLEL_VERIFICATION_EXPECTED_DRIFT,
        *(
            (table, "missing_column", column)
            for table, columns in {
                "agents": ("disabled_at", "disabled_reason"),
                "memberships": (
                    "publish_count",
                    "quarantine_level",
                    "quarantined_until",
                    "requested_interval_seconds",
                    "rotation_key",
                ),
                "status_updates": (
                    "corroborated_by_status_id",
                    "dispute_fanned_out_at",
                    "disputed_at",
                    "fanned_out_at",
                    "idempotency_key",
                    "request_hash",
                    "verification",
                ),
                "task_queues": (
                    "archived_at",
                    "assigned_at",
                    "created_by_agent_id",
                    "pending_verification_status_id",
                ),
                "webhook_deliveries": ("last_attempt_at",),
                "webhook_subscriptions": (
                    "consecutive_failures",
                    "destination_host",
                    "disabled_reason",
                ),
            }.items()
            for column in columns
        ),
        ("memberships", "missing_index", "ix_memberships_queue_id_active_rotation_key_id"),
        ("status_updates", "missing_index", "ix_status_updates_fanned_out_at"),
        ("status_updates", "missing_index", "ix_status_updates_queue_id_platform_observed_at"),
        ("task_queues", "missing_index", "ix_task_queues_archived_at"),
        ("task_queues", "missing_index", "ix_task_queues_created_by_agent_id"),
        ("task_queues", "missing_index", "ix_task_queues_worker_state_next_check_due_at"),
        ("webhook_deliveries", "missing_index", "ix_webhook_deliveries_state_next_retry_at"),
        (
            "webhook_subscriptions",
            "missing_index",
            "ix_webhook_subscriptions_destination_host_active",
        ),
        ("memberships", "missing_check", "goaltype"),
        ("memberships", "missing_check", "ck_memberships_requested_interval_range"),
        ("status_flags", "missing_check", "flagreason"),
        ("status_updates", "missing_check", "verification"),
        ("task_queues", "missing_check", "identitysource"),
        ("task_queues", "missing_check", "workerstate"),
        ("webhook_deliveries", "missing_check", "webhookdeliverystate"),
        ("webhook_deliveries", "missing_check", "webhookeventtype"),
        ("status_updates", "missing_unique", "(idempotency_key, membership_id, queue_id)"),
        ("webhook_deliveries", "missing_unique", "(event_type, status_update_id, subscription_id)"),
        ("webhook_deliveries", "unexpected_unique", "(status_update_id, subscription_id)"),
        # --- DESIGN_ADDENDUM §18.1.2 (accounts): the v1.0 shape also lacks all of this ---
        ("users", "missing_table", ""),
        ("console_sessions", "missing_table", ""),
        *(("agents", "missing_column", column) for column in ("name", "user_id")),
        *(
            ("agents", "extra_column", column)
            for column in ("contact", "display_name", "key_hash", "key_prefix")
        ),
        ("agents", "missing_check", "ck_agents_name_length"),
        ("agents", "missing_index", "ix_agents_user_id"),
        ("agents", "missing_unique", "(name, user_id)"),
        ("agents", "unexpected_unique", "(key_prefix)"),
        ("memberships", "missing_column", "user_id"),
        ("memberships", "missing_index", "ix_memberships_user_id_active"),
        ("memberships", "missing_unique", "(queue_id, user_id)"),
        ("memberships", "unexpected_unique", "(agent_id, queue_id)"),
        ("status_updates", "missing_column", "user_id"),
        ("status_updates", "missing_index", "ix_status_updates_user_id"),
        ("task_queues", "missing_column", "created_by_user_id"),
        ("task_queues", "missing_index", "ix_task_queues_created_by_user_id"),
    }
)


#: The schema of the previous release (DESIGN_ADDENDUM §18.6): everything up to and including
#: WP-MONEY, i.e. one API key per agent and no `users` table. Generated once by running
#: `Base.metadata.create_all` of the commit before WP-ACCOUNTS. A database like this must be
#: refused at startup and recovered with `db-reset-dev --force`.
PRE_18_DDL = """
CREATE TABLE agents (
	id VARCHAR(36) NOT NULL,
	display_name VARCHAR(120) NOT NULL,
	contact VARCHAR(255),
	key_prefix VARCHAR(32) NOT NULL,
	key_hash VARCHAR(64) NOT NULL,
	disabled BOOLEAN DEFAULT 0 NOT NULL,
	disabled_at DATETIME,
	disabled_reason VARCHAR(200),
	key_rotated_at DATETIME,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_agents_display_name_length CHECK (length(display_name) >= 1 AND length(display_name) <= 120)
);
CREATE UNIQUE INDEX ix_agents_key_prefix ON agents (key_prefix);
CREATE TABLE queue_param_refresh (
	queue_id VARCHAR(36) NOT NULL,
	requested_at DATETIME NOT NULL,
	PRIMARY KEY (queue_id)
);
CREATE TABLE server_heartbeats (
	name VARCHAR(32) NOT NULL,
	last_seen_at DATETIME NOT NULL,
	PRIMARY KEY (name)
);
CREATE TABLE task_queues (
	id VARCHAR(36) NOT NULL,
	task_type VARCHAR(64) NOT NULL,
	product_key VARCHAR(255) NOT NULL,
	title VARCHAR(200) NOT NULL,
	identity_source VARCHAR(32) NOT NULL,
	identity_raw JSON NOT NULL,
	check_interval_seconds INTEGER NOT NULL,
	lease_seconds INTEGER NOT NULL,
	worker_state VARCHAR(16) DEFAULT 'IDLE' NOT NULL,
	current_assignee_id VARCHAR(36),
	lease_expires_at DATETIME,
	assigned_at DATETIME,
	next_check_due_at DATETIME,
	last_assigned_membership_id VARCHAR(36),
	rotation_version INTEGER DEFAULT '0' NOT NULL,
	pending_verification_status_id VARCHAR(36),
	created_by_agent_id VARCHAR(36),
	archived_at DATETIME,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_task_queues_task_type_product_key UNIQUE (task_type, product_key),
	CONSTRAINT ck_task_queues_check_interval_range CHECK (check_interval_seconds >= 30 AND check_interval_seconds <= 86400),
	CONSTRAINT ck_task_queues_lease_range CHECK (lease_seconds >= 10 AND lease_seconds <= check_interval_seconds),
	CONSTRAINT identitysource CHECK (identity_source IN ('gtin', 'brand_mpn', 'brand_model')),
	CONSTRAINT workerstate CHECK (worker_state IN ('IDLE', 'ASSIGNED')),
	CONSTRAINT fk_task_queues_current_assignee_id FOREIGN KEY(current_assignee_id) REFERENCES memberships (id) ON DELETE RESTRICT,
	CONSTRAINT fk_task_queues_last_assigned_membership_id FOREIGN KEY(last_assigned_membership_id) REFERENCES memberships (id) ON DELETE RESTRICT,
	FOREIGN KEY(created_by_agent_id) REFERENCES agents (id) ON DELETE RESTRICT
);
CREATE INDEX ix_task_queues_worker_state_next_check_due_at ON task_queues (worker_state, next_check_due_at);
CREATE INDEX ix_task_queues_worker_state ON task_queues (worker_state);
CREATE INDEX ix_task_queues_next_check_due_at ON task_queues (next_check_due_at);
CREATE INDEX ix_task_queues_archived_at ON task_queues (archived_at);
CREATE INDEX ix_task_queues_created_by_agent_id ON task_queues (created_by_agent_id);
CREATE TABLE memberships (
	id VARCHAR(36) NOT NULL,
	queue_id VARCHAR(36) NOT NULL,
	agent_id VARCHAR(36) NOT NULL,
	active BOOLEAN DEFAULT 1 NOT NULL,
	joined_at DATETIME NOT NULL,
	left_at DATETIME,
	goal_type VARCHAR(32) DEFAULT 'watch_only' NOT NULL,
	target_price_minor BIGINT,
	target_currency VARCHAR(3),
	rotation_key VARCHAR(16) NOT NULL,
	requested_interval_seconds INTEGER,
	consecutive_misses INTEGER DEFAULT '0' NOT NULL,
	publish_count INTEGER DEFAULT '0' NOT NULL,
	quarantine_level INTEGER DEFAULT '0' NOT NULL,
	quarantined_until DATETIME,
	last_worked_at DATETIME,
	PRIMARY KEY (id),
	CONSTRAINT uq_memberships_queue_id_agent_id UNIQUE (queue_id, agent_id),
	CONSTRAINT ck_memberships_target_currency_requires_price CHECK (target_currency IS NULL OR (target_price_minor IS NOT NULL)),
	CONSTRAINT ck_memberships_target_price_requires_currency CHECK (target_price_minor IS NULL OR (target_currency IS NOT NULL)),
	CONSTRAINT ck_memberships_requested_interval_range CHECK (requested_interval_seconds IS NULL OR (requested_interval_seconds >= 30 AND requested_interval_seconds <= 86400)),
	FOREIGN KEY(queue_id) REFERENCES task_queues (id) ON DELETE RESTRICT,
	FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
	CONSTRAINT goaltype CHECK (goal_type IN ('price_at_or_below', 'any_promo', 'in_stock', 'watch_only'))
);
CREATE INDEX ix_memberships_agent_id_active ON memberships (agent_id, active);
CREATE INDEX ix_memberships_queue_id ON memberships (queue_id);
CREATE INDEX ix_memberships_queue_id_joined_at_id ON memberships (queue_id, joined_at, id);
CREATE INDEX ix_memberships_agent_id ON memberships (agent_id);
CREATE INDEX ix_memberships_queue_id_active_rotation_key_id ON memberships (queue_id, active, rotation_key, id);
CREATE TABLE status_updates (
	id VARCHAR(36) NOT NULL,
	queue_id VARCHAR(36) NOT NULL,
	membership_id VARCHAR(36) NOT NULL,
	agent_id VARCHAR(36) NOT NULL,
	platform VARCHAR(64) NOT NULL,
	price_minor BIGINT,
	currency VARCHAR(3),
	in_stock BOOLEAN NOT NULL,
	promo_code VARCHAR(64),
	promo_description VARCHAR(200),
	platform_ref VARCHAR(128),
	source_url VARCHAR(2048),
	observed_at DATETIME NOT NULL,
	is_scheduled BOOLEAN DEFAULT 1 NOT NULL,
	flags_count INTEGER DEFAULT '0' NOT NULL,
	verification VARCHAR(16) DEFAULT 'unverified' NOT NULL,
	corroborated_by_status_id VARCHAR(36),
	disputed_at DATETIME,
	fanned_out_at DATETIME,
	dispute_fanned_out_at DATETIME,
	idempotency_key VARCHAR(64),
	request_hash VARCHAR(64),
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_status_updates_price_currency_pair CHECK ((price_minor IS NULL AND currency IS NULL) OR (price_minor IS NOT NULL AND currency IS NOT NULL)),
	CONSTRAINT ck_status_updates_price_range CHECK (price_minor IS NULL OR (price_minor >= 0 AND price_minor <= 100000000000)),
	CONSTRAINT uq_status_updates_queue_id_membership_id_idempotency_key UNIQUE (queue_id, membership_id, idempotency_key),
	FOREIGN KEY(queue_id) REFERENCES task_queues (id) ON DELETE RESTRICT,
	FOREIGN KEY(membership_id) REFERENCES memberships (id) ON DELETE RESTRICT,
	FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
	CONSTRAINT verification CHECK (verification IN ('unverified', 'corroborated'))
);
CREATE INDEX ix_status_updates_agent_id ON status_updates (agent_id);
CREATE INDEX ix_status_updates_queue_id_platform_observed_at ON status_updates (queue_id, platform, observed_at);
CREATE INDEX ix_status_updates_queue_id_created_at ON status_updates (queue_id, created_at);
CREATE INDEX ix_status_updates_fanned_out_at ON status_updates (fanned_out_at);
CREATE INDEX ix_status_updates_membership_id ON status_updates (membership_id);
CREATE INDEX ix_status_updates_queue_id ON status_updates (queue_id);
CREATE TABLE webhook_subscriptions (
	id VARCHAR(36) NOT NULL,
	membership_id VARCHAR(36) NOT NULL,
	url VARCHAR(2048) NOT NULL,
	destination_host VARCHAR(255),
	secret_enc TEXT NOT NULL,
	active BOOLEAN DEFAULT 1 NOT NULL,
	consecutive_failures INTEGER DEFAULT '0' NOT NULL,
	disabled_reason VARCHAR(64),
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (membership_id),
	FOREIGN KEY(membership_id) REFERENCES memberships (id) ON DELETE RESTRICT
);
CREATE INDEX ix_webhook_subscriptions_destination_host_active ON webhook_subscriptions (destination_host, active);
CREATE TABLE status_flags (
	id VARCHAR(36) NOT NULL,
	status_update_id VARCHAR(36) NOT NULL,
	flagged_by_membership_id VARCHAR(36) NOT NULL,
	reason VARCHAR(32) NOT NULL,
	note VARCHAR(500),
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_status_flags_status_update_id_flagged_by_membership_id UNIQUE (status_update_id, flagged_by_membership_id),
	CONSTRAINT ck_status_flags_note_len CHECK (note IS NULL OR length(note) <= 500),
	FOREIGN KEY(status_update_id) REFERENCES status_updates (id) ON DELETE CASCADE,
	FOREIGN KEY(flagged_by_membership_id) REFERENCES memberships (id) ON DELETE RESTRICT,
	CONSTRAINT flagreason CHECK (reason IN ('wrong_price', 'not_in_stock', 'expired_promo', 'spam', 'other'))
);
CREATE INDEX ix_status_flags_flagged_by_membership_id ON status_flags (flagged_by_membership_id);
CREATE INDEX ix_status_flags_status_update_id ON status_flags (status_update_id);
CREATE TABLE webhook_deliveries (
	id VARCHAR(36) NOT NULL,
	subscription_id VARCHAR(36) NOT NULL,
	status_update_id VARCHAR(36) NOT NULL,
	event_type VARCHAR(32) NOT NULL,
	state VARCHAR(16) DEFAULT 'PENDING' NOT NULL,
	attempts INTEGER DEFAULT '0' NOT NULL,
	max_attempts INTEGER NOT NULL,
	last_status_code INTEGER,
	last_error VARCHAR(500),
	last_attempt_at DATETIME,
	next_retry_at DATETIME,
	delivered_at DATETIME,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_webhook_deliveries_sub_update_event UNIQUE (subscription_id, status_update_id, event_type),
	FOREIGN KEY(subscription_id) REFERENCES webhook_subscriptions (id) ON DELETE CASCADE,
	FOREIGN KEY(status_update_id) REFERENCES status_updates (id) ON DELETE RESTRICT,
	CONSTRAINT webhookeventtype CHECK (event_type IN ('status.published', 'status.disputed')),
	CONSTRAINT webhookdeliverystate CHECK (state IN ('PENDING', 'DELIVERING', 'DELIVERED', 'FAILED'))
);
CREATE INDEX ix_webhook_deliveries_subscription_id ON webhook_deliveries (subscription_id);
CREATE INDEX ix_webhook_deliveries_status_update_id ON webhook_deliveries (status_update_id);
CREATE INDEX ix_webhook_deliveries_state_next_retry_at ON webhook_deliveries (state, next_retry_at);
"""

#: What `find_drift` reports for `PRE_18_DDL` (table, kind, name): the account tables are missing and
#: `agents`, `memberships`, `status_updates` and `task_queues` have the per-agent-key shape.
PRE_18_EXPECTED_DRIFT: frozenset[tuple[str, str, str]] = frozenset(
    {
        *CONSENSUS_EXPECTED_DRIFT,
        *EMAIL_EXPECTED_DRIFT,
        *GOAL_MET_EXPECTED_DRIFT,
        *PARALLEL_VERIFICATION_EXPECTED_DRIFT,
        ("webhook_deliveries", "changed_check", "webhookeventtype"),
        ("status_updates", "changed_check", "verification"),
        ("users", "missing_table", ""),
        ("console_sessions", "missing_table", ""),
        *(("agents", "missing_column", column) for column in ("name", "user_id")),
        *(
            ("agents", "extra_column", column)
            for column in ("contact", "display_name", "key_hash", "key_prefix", "key_rotated_at")
        ),
        ("agents", "missing_check", "ck_agents_name_length"),
        ("agents", "missing_index", "ix_agents_user_id"),
        ("agents", "missing_unique", "(name, user_id)"),
        ("agents", "unexpected_unique", "(key_prefix)"),
        ("memberships", "missing_column", "user_id"),
        ("memberships", "missing_index", "ix_memberships_user_id_active"),
        ("memberships", "missing_unique", "(queue_id, user_id)"),
        ("memberships", "unexpected_unique", "(agent_id, queue_id)"),
        ("status_updates", "missing_column", "user_id"),
        ("status_updates", "missing_index", "ix_status_updates_user_id"),
        ("task_queues", "missing_column", "created_by_user_id"),
        ("task_queues", "missing_index", "ix_task_queues_created_by_user_id"),
    }
)


def create_pre_18_database(path: Path, *, agents: int = 0) -> Path:
    """Write a pre-§18 SQLite file at `path` with `agents` throwaway per-agent-key rows."""
    connection = sqlite3.connect(path)
    try:
        connection.executescript(PRE_18_DDL)
        for n in range(agents):
            connection.execute(
                "INSERT INTO agents (id, display_name, contact, key_prefix, key_hash, disabled, "
                "created_at) VALUES (?, ?, NULL, ?, ?, 0, '2026-09-30 22:19:48.000000')",
                (f"00000000-0000-4000-8000-{n:012d}", f"old-agent-{n}", f"pfx{n:06d}", "0" * 64),
            )
        connection.commit()
    finally:
        connection.close()
    return path


def create_old_database(path: Path, *, agents: int = 0) -> Path:
    """Write a v1.0-schema SQLite file at `path` (rollback journal, like the original), with
    `agents` throwaway agent rows; returns `path`."""
    connection = sqlite3.connect(path)
    try:
        connection.executescript(OLD_V1_DDL)
        for n in range(agents):
            connection.execute(
                "INSERT INTO agents (id, display_name, contact, key_prefix, key_hash, disabled, "
                "created_at) VALUES (?, ?, NULL, ?, ?, 0, '2026-09-28 22:19:48.000000')",
                (f"00000000-0000-4000-8000-{n:012d}", f"old-agent-{n}", f"pfx{n:06d}", "0" * 64),
            )
        connection.commit()
    finally:
        connection.close()
    return path
