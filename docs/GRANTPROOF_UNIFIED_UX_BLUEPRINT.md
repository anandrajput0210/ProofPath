# GrantProof Unified UX Blueprint

## Product shell

GrantProof uses one application shell with four primary workflows:

1. **Opportunities** — curated listings, clearly fictional examples, and scholarships compiled from the user's audits.
2. **Audit New** — the existing multi-source audit setup, analysis state, persisted report, source history, evidence map, and inquiry tools.
3. **Application Tracker** — persisted applications plus saved opportunities that have not yet been added to the tracker.
4. **Profile & Documents** — the single account profile used by eligibility assessments and metadata-only document records.

The primary navigation is always visible. Product copy does not expose the legacy project names or imply that an audit is a determination of eligibility.

## Opportunity model and audit handoff

All opportunity cards use the existing scholarship and recommendation types. Each card presents its origin, award amount (or **Not stated**), deadline, explicit eligibility decision, and requirement evidence. Missing or insufficient information must not be presented as eligibility or receive a numeric fit score. Fictional records remain visibly labelled and are not represented as real funding offers.

After an audit report is persisted, the frontend reads `scholarship_id` from the project compiled-requirements response. The handoff passes that exact ID together with the existing project ID and capability token; it does not search by scholarship title or create a duplicate record. If the project was created anonymously, the signed-in user can claim it through the CSRF-protected project claim endpoint. The project and compiled scholarship are assigned to the account only when unowned or already owned by that account.

Audited requirement results retain source, claim, quotation, page, validation status, and source URL where available. Unresolved compiler claims remain unresolved and do not become positive requirements.

## Shared account behavior

- One authenticated profile is used for recommendation and eligibility recalculation.
- Account API calls include credentials; state-changing cookie-authenticated requests include the returned CSRF token.
- Successful sign-in clears stale sign-out notices.
- Saved opportunities not yet represented by an application remain visible in the tracker and can be added there.
- Document status is descriptive metadata. “Uploaded” is not “verified”; a user cannot self-verify a document through the frontend.

## Compatibility boundaries

- Existing project, source, run-history, report, and inquiry-draft behavior remains available under **Audit New**.
- Existing project capability-token checks remain in force. Account cookies do not replace project-token authorization.
- Existing account, opportunity, profile, document, saved-scholarship, and application API contracts remain unchanged except for the additive `scholarship_id` field and the authenticated project-claim endpoint.
- Eligibility and comparison continue to use the established frontend engines rather than parallel implementations.

## Regression checks

- Verify all four workflows are reachable from the shared primary navigation at desktop and mobile widths.
- Verify audit setup, multi-source submission, report history, source evidence, and inquiry actions still work.
- Verify completed audit handoff selects the persisted scholarship ID; anonymous audit handoff requires sign-in and claims only unowned projects.
- Verify two users cannot claim one another's project and that missing CSRF blocks a claim.
- Verify saved opportunities can enter the tracker, profile changes refresh recommendations, and document uploads are never implied by metadata-only records.
- Verify unknown awards display **Not stated**, fictional examples are unmistakable, and insufficient eligibility has no numeric score.
