# GRANTLY + ProofPath Integration Blueprint

## Product boundary

ProofPath remains the source-ingestion, quotation-validation, report-history,
and evidence-review product. Grantly's deterministic profile matching,
recommendations, comparisons, application lifecycle, document metadata, and
next actions become a subsystem that consumes verified requirements and
persists user-owned state through ProofPath's backend.

Unverified extraction output never becomes an eligibility rule. Fictional
Grantly seed data remains marked as demo-only. Missing profile facts,
unverified documents, unsupported normalization, and unresolved compiled
requirements block a positive eligibility decision.

## Proposed module boundaries

### Backend

- `requirement_compiler.py`: pure conversion/normalization and stable
  fingerprints; consumes only report claims validated against source IDs and
  quotation/page references.
- Database models: account/session, student profile, scholarship and
  requirement provenance, compiled requirements, saved opportunities,
  applications/checklists, and document metadata.
- Routers/services: authentication and current-user dependency; profile and
  scholarship catalogue; deterministic eligibility/recommendation services;
  application/document workflows; project evidence and compiled requirement
  review.
- `process_analysis_run()`: compile the successful report's verified claims
  and commit them with the report records; rollback and preserve failed-run
  behavior on persistence errors.
- Migrations: explicit, additive SQLite and PostgreSQL paths; legacy project
  ownership remains optional so project-token access continues to work.

### Frontend

- Shared Grantly domain/API types separated from ProofPath report types.
- Port the exact v1.4.0 engine logic, adding conservative handling for empty
  requirements, absent assessments, unknown amounts/dates, and invalid input.
- Adapt the existing ProofPath application shell rather than replacing it.
  New sections use backend data and explicit loading/error/empty states.
- Keep evidence links connected to project/source/page/quotation and preserve
  source coverage and historical report behavior.

## Data-trust rules

1. Compile only `exact_match` or `normalized_match` claims.
2. Require claim/source identity, a nonempty quotation, valid page, and traceable
   source metadata before persisting a compiled record.
3. Use allowlisted mappings and operators; do not infer structured rules from
   arbitrary prose.
4. Normalize INR/lakh/crore values only when currency and relevant period are
   explicit; retain raw and normalized representations.
5. Compare academic scores only when scales match or a documented conversion
   exists; this integration defines no implicit conversion.
6. Keep source-generated machine values immutable alongside any reviewer
   override and record review metadata.
7. Use stable fingerprints for idempotent compilation while retaining
   historical run/evidence records.

## Delivery stages and gates

1. **Audit/baseline:** completed and captured in `MERGE_AUDIT.md`.
2. **Engines/types:** v1.4.0 behavior and conservative safeguards are ported;
   focused Grantly engine tests are included in the Windows test script.
3. **Compiler:** verified-claim mapping, normalization, provenance,
   unresolved-claim handling, and idempotency are implemented and covered by
   backend tests.
4. **Persistence/migrations:** SQLAlchemy models and explicit SQLite and
   PostgreSQL migration scripts are implemented. Fresh/legacy SQLite cases
   are tested; a live PostgreSQL service was unavailable.
5. **Auth/APIs:** account sessions, CSRF, credentialed CORS, ownership checks,
   profile/catalogue/recommendation/application/document APIs, and
   project-token compatibility are implemented and covered by API tests.
6. **Pipeline:** compilation shares the report persistence transaction;
   success and rollback paths are tested.
7. **Frontend:** the Grantly workspace is integrated into the ProofPath shell,
   including connected profile, recommendations/comparisons, saves,
   applications, checklist, and next-action flows. Existing audit/report
   behavior remains available.
8. **Verification:** final local tests/build, docs, and donor/worktree checks
   passed. PostgreSQL execution and production deployment remain unverified.

Each stage is considered complete only after its targeted tests pass and its
compatibility/security constraints are checked. Do not merge, push, or claim
production readiness as part of this work.
