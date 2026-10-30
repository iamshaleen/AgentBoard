"""Explicit browser consent and hashed one-use codes. Revision0006 ->0005."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from agents_collective.db import UTCDateTime

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ac_oauth_consents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_user_id", sa.String(length=36), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("console_session_id", sa.String(length=36), nullable=True),
        sa.Column("originating_session_id", sa.String(length=36), nullable=False),
        sa.Column("resource", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("approved_at", UTCDateTime(), nullable=False),
        sa.Column("issuance_expires_at", UTCDateTime(), nullable=False),
        sa.Column("lifecycle", sa.String(length=16), nullable=False),
        sa.Column("activated_at", UTCDateTime(), nullable=True),
        sa.Column("terminal_at", UTCDateTime(), nullable=True),
        sa.Column("ownership_released_at", UTCDateTime(), nullable=True),
        sa.Column("revoked_at", UTCDateTime(), nullable=True),
        sa.CheckConstraint(
            (
                "(lifecycle = 'issued' AND activated_at IS NULL AND terminal_at IS"
                " NULL AND revoked_at IS NULL) OR (lifecycle = 'active' AND activa"
                "ted_at IS NOT NULL AND terminal_at IS NULL AND revoked_at IS NULL"
                ") OR (lifecycle = 'abandoned' AND activated_at IS NULL AND termin"
                "al_at IS NOT NULL AND terminal_at = issuance_expires_at AND revok"
                "ed_at IS NULL) OR (lifecycle = 'revoked' AND revoked_at IS NOT NU"
                "LL AND terminal_at IS NOT NULL AND terminal_at = revoked_at)"
            ),
            name=op.f("ck_ac_oauth_consents_lifecycle_state"),
        ),
        sa.CheckConstraint(
            "ownership_released_at IS NULL OR (lifecycle = 'revoked' AND activated_at IS NOT NULL)",
            name=op.f("ck_ac_oauth_consents_ownership_release"),
        ),
        sa.CheckConstraint(
            "scope = 'collective'", name=op.f("ck_ac_oauth_consents_collective_scope")
        ),
        sa.CheckConstraint(
            "issuance_expires_at > approved_at",
            name=op.f("ck_ac_oauth_consents_expiry_after_approval"),
        ),
        sa.ForeignKeyConstraint(
            ["client_id"],
            ["ac_oauth_clients.client_id"],
            name=op.f("fk_ac_oauth_consents_client_id_ac_oauth_clients"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["console_session_id"],
            ["ac_console_sessions.id"],
            name=op.f("fk_ac_oauth_consents_console_session_id_ac_console_sessions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["ac_users.id"],
            name=op.f("fk_ac_oauth_consents_owner_user_id_ac_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_oauth_consents")),
    )
    with op.batch_alter_table("ac_oauth_consents", schema=None) as batch_op:
        batch_op.create_index(
            "ix_ac_oauth_consent_issuance", ["lifecycle", "issuance_expires_at", "id"], unique=False
        )
        batch_op.create_index(
            "ix_ac_oauth_consent_owner_issuance",
            ["owner_user_id", "client_id", "lifecycle", "issuance_expires_at", "id"],
            unique=False,
        )
        batch_op.create_index(
            "ix_ac_oauth_consent_owner_terminal",
            ["owner_user_id", "client_id", "lifecycle", "terminal_at", "id"],
            unique=False,
        )
        batch_op.create_index(
            "ix_ac_oauth_consent_terminal", ["lifecycle", "terminal_at", "id"], unique=False
        )

    op.create_table(
        "ac_oauth_authorization_codes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("consent_id", sa.String(length=36), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("owner_user_id", sa.String(length=36), nullable=False),
        sa.Column("console_session_id", sa.String(length=36), nullable=False),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("redirect_uri_provided_explicitly", sa.Boolean(), nullable=False),
        sa.Column("resource", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("code_challenge", sa.Text(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        sa.Column("consumed_at", UTCDateTime(), nullable=True),
        sa.CheckConstraint(
            "scope = 'collective'", name=op.f("ck_ac_oauth_authorization_codes_collective_scope")
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f("ck_ac_oauth_authorization_codes_expiry_after_creation"),
        ),
        sa.CheckConstraint(
            "length(code_challenge) = 43",
            name=op.f("ck_ac_oauth_authorization_codes_challenge_length"),
        ),
        sa.CheckConstraint(
            "length(code_hash) = 64", name=op.f("ck_ac_oauth_authorization_codes_hash_length")
        ),
        sa.ForeignKeyConstraint(
            ["client_id"],
            ["ac_oauth_clients.client_id"],
            name=op.f("fk_ac_oauth_authorization_codes_client_id_ac_oauth_clients"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["consent_id"],
            ["ac_oauth_consents.id"],
            name=op.f("fk_ac_oauth_authorization_codes_consent_id_ac_oauth_consents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["console_session_id"],
            ["ac_console_sessions.id"],
            name=op.f("fk_ac_oauth_code_session"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"],
            ["ac_users.id"],
            name=op.f("fk_ac_oauth_authorization_codes_owner_user_id_ac_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ac_oauth_authorization_codes")),
        sa.UniqueConstraint("code_hash", name=op.f("uq_ac_oauth_authorization_codes_code_hash")),
    )
    with op.batch_alter_table("ac_oauth_authorization_codes", schema=None) as batch_op:
        batch_op.create_index("ix_ac_oauth_code_consent", ["consent_id", "id"], unique=False)
        batch_op.create_index("ix_ac_oauth_code_expiry", ["expires_at", "id"], unique=False)
        batch_op.create_index(
            "ix_ac_oauth_code_owner_expiry",
            ["owner_user_id", "client_id", "expires_at", "id"],
            unique=False,
        )

    with op.batch_alter_table("ac_oauth_pending_authorizations", schema=None) as batch_op:
        batch_op.add_column(sa.Column("browser_nonce_hash", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("console_session_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("owner_user_id", sa.String(length=36), nullable=True))
        batch_op.create_check_constraint(
            "session_owner_pair",
            (
                "(console_session_id IS NULL AND owner_user_id IS NULL) OR (consol"
                "e_session_id IS NOT NULL AND owner_user_id IS NOT NULL)"
            ),
        )
        batch_op.create_foreign_key(
            batch_op.f("fk_ac_oauth_pending_owner"),
            "ac_users",
            ["owner_user_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            batch_op.f("fk_ac_oauth_pending_session"),
            "ac_console_sessions",
            ["console_session_id"],
            ["id"],
            ondelete="CASCADE",
        )

    with op.batch_alter_table("ac_login_pending", schema=None) as batch_op:
        batch_op.add_column(sa.Column("oauth_pending_id", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column("oauth_browser_nonce_hash", sa.String(length=64), nullable=True)
        )
        batch_op.create_check_constraint(
            "oauth_context_pair",
            (
                "(oauth_pending_id IS NULL AND oauth_browser_nonce_hash IS NULL) O"
                "R (oauth_pending_id IS NOT NULL AND oauth_browser_nonce_hash IS N"
                "OT NULL)"
            ),
        )
        batch_op.create_foreign_key(
            batch_op.f("fk_ac_login_pending_oauth_pending"),
            "ac_oauth_pending_authorizations",
            ["oauth_pending_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    with op.batch_alter_table("ac_login_pending", schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f("fk_ac_login_pending_oauth_pending"),
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            batch_op.f("ck_ac_login_pending_oauth_context_pair"), type_="check"
        )
        batch_op.drop_column("oauth_browser_nonce_hash")
        batch_op.drop_column("oauth_pending_id")

    with op.batch_alter_table("ac_oauth_pending_authorizations", schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f("fk_ac_oauth_pending_session"),
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            batch_op.f("fk_ac_oauth_pending_owner"),
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            batch_op.f("ck_ac_oauth_pending_authorizations_session_owner_pair"), type_="check"
        )
        batch_op.drop_column("owner_user_id")
        batch_op.drop_column("console_session_id")
        batch_op.drop_column("browser_nonce_hash")

    with op.batch_alter_table("ac_oauth_authorization_codes", schema=None) as batch_op:
        batch_op.drop_index("ix_ac_oauth_code_owner_expiry")
        batch_op.drop_index("ix_ac_oauth_code_expiry")
        batch_op.drop_index("ix_ac_oauth_code_consent")

    op.drop_table("ac_oauth_authorization_codes")
    with op.batch_alter_table("ac_oauth_consents", schema=None) as batch_op:
        batch_op.drop_index("ix_ac_oauth_consent_terminal")
        batch_op.drop_index("ix_ac_oauth_consent_owner_terminal")
        batch_op.drop_index("ix_ac_oauth_consent_owner_issuance")
        batch_op.drop_index("ix_ac_oauth_consent_issuance")

    op.drop_table("ac_oauth_consents")
