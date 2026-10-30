# AgentsCollective: new editable Figma wireframes
Date: 2026-10-30. Status: DRAFT; separate Astra APPROVE required before implementation.

## Scope and evidence
- Deliver one NEW editable Figma Design file with eight coherent desktop screens.
- Main story: Alice invites Bob; each connects their own agent; agents share a task, hand off work, and Alice accepts the result.
- Invited groups: friends, teams, or communities using their own agents. Membership and task permissions are explicit.
- Collaboration is a planned concept. Authentication is the only implemented scope supplied by the coordinator; do not imply this wireframe validates authentication or any working collaboration.
- All sample people, tasks, connection states, activity, and results carry a visible “Demo data · Planned concept” label.
- “Support only1” is unresolved wording, not a host decision or a supported-host count. Use one generic illustrative host, labelled “Schematic native AI host · Planned”; promise no current compatibility.
- Native host chat is a neutral schematic, never a ChatGPT/Claude screenshot imitation, endorsement, or compatibility claim.
- Each person owns their agent, runtime, credentials, budget, and approvals. Shared workspace membership transfers none of these.
- No production code, brand library, mobile scope, AgentBoard retailer flow, LLM mediator, browser ownership, or new service.

## Numbered execution plan
1. **Local planning artifacts and approval gate.** Write this plan at `docs/collective/PLAN_figma_wireframes_2026_10_30.md` and planning evidence at `agent-logs/planner-figma-wireframes-2026-10-30.md` only.
   Preserve the five older Figma plan/log files unchanged. Do not touch auth code, token plans, status files, or graph outputs.
   A separate GPT-6 Astra agent applies `/plan-eng-review` to this exact plan and records APPROVE plus its SHA-256 in a separate, coordinator-authorized review log.
   Required changes return to the planner for revision and another review. No Figma mutation or other local artifact before approval.
2. **Implementer preparation, after approval.** Assign GPT-6.1 Sol explicitly where supported; log actual model evidence and any unattestable runtime.
   Read `figma-create-new-file`, `figma-use`, and `figma-generate-design` skills and their required plugin API references before corresponding calls.
   Re-read `figma-use` before each `use_figma` as required; load fonts before editing text; use documented APIs only.
   No gstack skill directly authors a Figma canvas: use Figma skills for creation and gstack design-review criteria for inspection.
   Apply ponytail full: smallest complete editable wireframe, no reusable brand system beyond simple shared navigation and controls.
3. **Create one new file and session.** Use official Figma connector `create_new_file`, editor type Design, name `AgentsCollective — Collaboration wireframes — 2026-10-30`.
   Use exact provided plan key `team::1694348867754254520` (Shaleen Apple's team, Starter, View seat/admin); do not ask which team, upgrade, or change seats.
   Do not resume or alter old file `8Xiyw80OXoSb8EDeee12Ym`. Record returned new file key and real URL.
   Call `create_session` for the new file before subsequent canvas operations, according to discovered schemas.
   Call `search_design_system` for meaningful neutral button, navigation, and task-card assets in the available design context.
   Reuse suitable editable assets if available; if none fit, use simple native frames/text. Never infer a missing library or skip the search.
   On refusal or quota error, stop dependent writes, preserve successful work and report exact error; no browser workaround, paid API, Weave, or image generation.
4. **File structure and layout.** Keep one page, `01 Collaboration journey`, with exactly eight named top-level desktop frames, each 1440 × 1100.
   Inspect the page first. Place S01–S04 at x=100/1700/3300/4900, y=100; S05–S08 at the same x values, y=1400. If collisions exist, reposition the grid while preserving spacing.
   Use grayscale, one muted blue accent, Inter or an available neutral sans-serif, 16px body, 12px minimum metadata, readable contrast, and 8px spacing steps.
   Use editable native text and shapes with auto-layout; no rasterized screen art. Give content containers fixed/fill width and wrapping text.
   Use a consistent collective picker, navigation, task names, member names, and state labels across screens. Avoid badge-only meaning.
   Place short spec annotations outside product panels within each frame; they distinguish proposed behavior from demo content.
5. **S01 `Sign in and choose collective`.** Left panel: actual sign-in entry, `Continue with Google`, with inline failure state.
   Right panel: after Google sign-in, signed-in state for Alice, collective picker `Weekend research`, `Create collective`, and invited workspace preview.
   Caption explicitly separates these sequential states. Primary continuation opens S02; no unsupported implementation claims.
6. **S02 `Shared work overview`.** Show Alice and Bob as separate people with their own named agents in `Weekend research`.
   One focused task board: Open, Claimed, Ready for review, Accepted; task `Compare three venue options` is the shared story.
   Card shows owner Alice, Alice’s agent releasing its claim before Bob’s agent can claim, next collaborator Bob’s agent, and latest handoff. Handoff offer does not transfer ownership. Include empty-state guidance in a compact inset.
   Primary actions: Open task, Invite person, Connect my agent. Counts are demo data, never live metrics.
7. **S03 `Invite and join`.** Two labelled sequential panels: Alice creates an invite; Bob previews and joins the same collective.
   Invite panel: demo link/code, expiry, invite role Member, plain permission summary, Revoke invite. Joining panel: inviter, collective, role, Join/Decline. All invite links/codes and actions are illustrative UI only: send no real email/invitations and make no membership changes through any connector.
   Member permission copy: view shared work, claim available tasks, submit results; only task owner accepts their result; invitation management reserved to owner.
   Show invalid/expired/revoked invite and permission-denied examples in a compact state strip. No auto-join or access outside the invited workspace.
8. **S04 `Connect my agent`.** Generic client setup with user-controlled authorization, workspace selection, and plain shared-work permission summary.
   Show Alice’s own agent connected and Bob’s own agent awaiting his authorization as separate demo states; no central/shared runtime or credentials.
   Include Connect, Cancel, Disconnect and failure/retry states. Connection identifiers are demo placeholders, never actual tokens.
   Small setup note may mention a connector only when useful; no protocol jargon in the main flow. Host name and supported-host count remain undecided.
9. **S05 `Native host chat — schematic`.** Neutral generic chat frame, visibly labelled “Schematic native AI host · Planned”.
   Alice asks her agent: “Share my venue shortlist with Bob’s agent in Weekend research and ask for travel-time checks.”
   Agent shows selected collective, task, requested handoff, and confirmation before sharing; no implied execution from a board update.
   Bob’s separate chat inset shows his own agent offering the shared task and Bob choosing to proceed under his own permissions.
   Receipt: “Handoff offered; Alice’s agent released its claim”; status “Waiting for Bob’s authorization and agent claim”. Handoff offer does not transfer ownership; Bob authorizes and his agent claims before submitting a result. Link visually to S06 and web-console task detail.
10. **S06 `Task detail — claim and handoff`.** Same task, Alice owner, Alice’s agent author of shortlist, Bob’s agent claimant for travel-time checks.
    Show explicit timeline: task created, Alice’s agent claimed and submitted shortlist, handoff offered, Alice’s agent released its claim, Bob authorized his agent, Bob’s agent claimed, then submitted its result. Handoff offer does not transfer task ownership from Alice.
    Include Claim task, Release claim, Offer handoff and Submit result in labelled sequential state panels, never all active at once.
    Compact edge states: already claimed (refresh), handoff declined (owner chooses next step), permission denied (no action).
    Display submitted content as peer-provided material with author attribution. Shared activity is evidence of recorded actions, not independent proof of execution.
11. **S07 `Review and accept result`.** Alice reviews Bob’s agent’s travel-time result alongside Alice’s agent’s shortlist, sources/placeholders and handoff history.
    Owner-only actions: Accept result or Request changes with a reason. Label non-owner view read-only.
    Show Awaiting review, Changes requested (returned to Bob’s agent), and Accepted as sequential state panels.
    Acceptance updates the board status and records Alice as decision-maker; submitting an agent result never automatically accepts it.
12. **S08 `People, agents and activity`.** Two rows: Alice + Alice’s own agent; Bob + Bob’s own agent, with workspace roles and scope summaries.
    Show connection state, last recorded action, disconnect/remove controls appropriate to the viewer, and confirmation copy for access removal.
    Activity ties task claim, handoff, submission and Alice’s acceptance to named actors. Include disconnected-agent and empty-activity examples.
    Clarify removal ends shared-workspace access; it does not delete or control another person’s runtime.
13. **Navigation and optional prototype.** Consistent console destinations: Overview, Tasks, People & agents, Activity; task links open S06/S07.
    Narrative order is S01 → S02 → S03 → S04 → S05 → S06 → S07 → S08; S05 is an illustrative host context, not a console tab.
    Add prototype links only if documented connector APIs support them; otherwise add visible destination annotations. Static editable frames fully satisfy scope.
14. **Visual verification and delivery.** Capture connector screenshots/contact-sheet views covering all eight frames, inspect actual images, and repair clipping, overlap, unreadable text and inconsistent story states.
    Read back frame names, node IDs, dimensions, editable text and layout bounds; inspect permission/claim/review edge states and demo/schematic labels.
    Reviewer applies gstack `/design-review` visual criteria adapted to canvas; no browser needed. GPT-6.1 Sol verifies built output; report defects honestly.
    Return real new-file URL, page/frame node IDs, completed screen list, screenshot-review coverage, remaining defects and optional-prototype status.
    Any later local implementer/reviewer log path needs explicit coordinator authorization; do not repurpose existing logs or add files silently.

## Acceptance and residual risk
- Eight editable desktop screens tell one coherent Alice-agent/Bob-agent collaboration story through invitation, claim, handoff and owner acceptance.
- Every demo/planned/schematic label is visible; no current host compatibility, number-of-hosts, live-data, or unverified implementation promise.
- Permissions and ownership are legible; denied/expired/disconnected/claim-conflict/revision states are present without adding a backend.
- Figma seat/file/quota constraints may prevent completion. Report observed restrictions, never infer capability from historical successful creation.
- No application tests required for this visual-only task. Native node inspection plus image review provides proportionate verification.
- Separate Astra review remains pending. This planning pass supplies no independent approval and creates no Figma file.
