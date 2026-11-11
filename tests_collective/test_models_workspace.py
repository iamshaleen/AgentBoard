from __future__ import annotations

from typing import cast

from sqlalchemy import Index, Table

from agents_collective.models.workspace import Member, Workspace


def test_workspace_metadata_has_required_fields_and_partial_indexes() -> None:
    assert set(Workspace.__table__.columns.keys()) == {
        "id",
        "name",
        "brief",
        "brief_version",
        "owner_user_id",
        "state",
        "allow_self_review",
        "secret_scan",
        "created_at",
        "archived_at",
        "deleted_at",
        "purge_after",
    }
    assert set(Member.__table__.columns.keys()) == {
        "id",
        "workspace_id",
        "user_id",
        "role",
        "participation_note",
        "joined_at",
        "left_at",
        "revoked_at",
        "revoked_by",
    }
    indexes = {str(index.name): index for index in cast(Table, Member.__table__).indexes}
    for name in ("uq_ac_members_active_workspace_user", "uq_ac_members_active_owner"):
        index = indexes[name]
        assert isinstance(index, Index) and index.unique
        assert index.dialect_options["sqlite"]["where"] is not None
        assert index.dialect_options["postgresql"]["where"] is not None
