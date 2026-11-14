"""Frozen audit projection for schema 0016 and checkpoint encoding 1.

Only recorded time, action, transport and outcome enter the projection. Audit
IDs bind queue entries locally. Actor/resource IDs, IPs and detail stay out.
Add a new vocabulary migration before introducing a new action or transport.
"""

from __future__ import annotations

ACTIONS = frozenset(
    """
    a2a.cancel a2a.canceled a2a.card a2a.completed a2a.get a2a.list a2a.participants a2a.send
    a2a.submitted a2a.transport a2a.unsupported agent.deleted agent.disabled agent.grant
    agent.list agent.registered agent.revoke agent.task_granted agent.task_revoked
    agent.workspace_granted agent.workspace_revoked agent_delete.refused agent_disable.refused
    agent_grant.refused agent_list.refused agent_register.refused agent_revoke_grant.refused
    api_key.created api_key.revoked auth.login auth.logout auth.refused auth.session_issued
    connection.list connection_list.refused credential.issue credential.list credential.revoke
    deleted_history.refused deleted_task_history.refused history.deleted history.deleted_task
    history.task history.workspace identity.read invite.accepted invite.created invite.list
    invite.previewed invite.redeemed invite.revoked invite.selected invite_create.refused
    invite_list.refused invite_preview.refused invite_redeem.refused invite_revoke.refused
    invite_select.refused join.cancelled join.staged join_cancel.refused join_stage.refused
    mcp.transport mcp.whoami member.left member.list member.note member.note_changed member.revoke
    member.revoked member.role member.role_changed member_list.refused member_note.refused
    member_revoke.refused member_set_role.refused messaging.granted messaging.revoked
    messaging_grant.refused messaging_revoke.refused oauth.authorize oauth.consent
    oauth.consent_approved oauth.consent_continue oauth.consent_denied oauth.register oauth.revoke
    oauth.token oauth.token_issued oauth.token_refreshed session.callback session.login_page
    session.logout session.read session.start system.db_check system.db_upgrade
    system.oauth_cleanup system.oauth_sweep task.cancel task.claim task.create task.deleted
    task.get task.lease_released task.list task.release task.review task.review_feedback_redacted
    task.submit task_cancel.refused task_claim.refused task_create.refused task_delete.refused
    task_get.refused task_grant.grant task_grant.list task_grant.refused task_grant.revoke
    task_grant_list.refused task_history.refused task_list.refused
    task_redact_review_feedback.refused task_release.refused task_review.refused
    task_revoke.refused task_submit.refused workspace.created workspace.deleted workspace.get
    workspace.leave workspace.list workspace.owner_transferred workspace.transfer
    workspace_create.refused workspace_delete.refused workspace_get.refused
    workspace_history.refused workspace_leave.refused workspace_list.refused
    workspace_transfer_owner.refused
    """.split()
)
ORIGINS = frozenset(("a2a", "console", "credential", "mcp", "rest", "system"))
OUTCOMES = frozenset(("success", "no_change", "replay", "denied", "failed"))

# 0017 extends the vocabulary without changing checkpoint encoding.
PRIVACY_ACTIONS = frozenset(
    {
        "privacy.view",
        "privacy.export_created",
        "privacy.export_downloaded",
        "privacy_page.refused",
        "privacy_export_create.refused",
        "privacy_export_download.refused",
    }
)

# 0018 adds the operator expiry sweep action to the same encoding.
RETENTION_ACTIONS = frozenset({"system.retention_sweep"})

# 0019 extends the vocabulary for local erasure acceptance and capability status.
ERASURE_ACTIONS = frozenset(
    {
        "privacy.erasure_confirmation",
        "privacy.erasure_accepted",
        "privacy.erasure_status",
        "erasure_confirm.refused",
        "erasure_accept.refused",
        "erasure_status.refused",
    }
)


LISTENER_ACTIONS = frozenset(
    {
        "listener.issued",
        "listener.revoked",
        "listener_issue.refused",
        "listener_revoke.refused",
        "a2a.listener_acquire",
        "a2a.listener_renew",
        "a2a.listener_release",
    }
)
