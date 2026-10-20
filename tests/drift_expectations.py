"""Drift expectations for the frozen v1 schema (`tests/old_schema.py`), updated for T-236.

`old_schema.py` is the v1.0 DDL and is not edited. T-236 added `memberships.ai_model` (NOT NULL)
and its named CHECK, so a v1 database differs from the models by these two items as well.
"""

from __future__ import annotations

from tests.old_schema import OLD_V1_EXPECTED_DRIFT, PRE_18_EXPECTED_DRIFT

T236_DRIFT: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("memberships", "missing_column", "ai_model"),
        ("memberships", "missing_check", "ck_memberships_ai_model_length"),
    }
)

#: Every difference of a v1 database against the current models (81 before T-236, 83 after).
OLD_V1_DRIFT_T236: frozenset[tuple[str, str, str]] = OLD_V1_EXPECTED_DRIFT | T236_DRIFT

#: The same for a pre-WP-ACCOUNTS database (43 before T-236, 45 after).
PRE_18_DRIFT_T236: frozenset[tuple[str, str, str]] = PRE_18_EXPECTED_DRIFT | T236_DRIFT
