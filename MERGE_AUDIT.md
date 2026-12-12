# GRANTLY v1.4.0 + ProofPath Integration Audit

Audit performed on `feat/grantly-merge` against ProofPath commit
`13c52a474a6b78cdd07c39617daaa10b5cf7ad1a` and the read-only Grantly donor
commit `688ebdbb1a6ddbc2a084e380c28e10d06127c81b` (`package.json` version
`1.4.0`). The donor working tree was clean at inspection. All integration work
belongs in this repository; the donor is not modified.

## Existing ProofPath architecture

- **Backend:** FastAPI (`backend/app/main.py`), Pydantic request/report models,
  source ingestion, Gemini extraction, and deterministic report analysis.
- **Persistence:** SQLAlchemy 2.x models in `backend/app/database.py` for
  `ResearchProject`, requirements, sources, analysis runs, claims, findings,
  verification tasks, and finding/claim links. `create_all()` creates missing
  tables at startup but does not migrate existing tables.
- **Project access:** Random project access tokens are stored as SHA-256 hashes
  and checked through `X-Project-Token`. There are no user accounts or
  authenticated ownership relationships.
- **Pipeline:** `process_analysis_run()` in `backend/app/project_api.py` builds
  a report, persists accepted claims/findings/tasks, then marks the run
  completed in one SQLAlchemy session/commit. `VerifiedClaim` includes source
  ID, URL, quotation, page, validation status, value, currency/period, cycle,
  and applicant category. Accepted quote statuses are `exact_match` and
  `normalized_match`; raw extraction candidates are not report claims.
- **Frontend:** One React/TypeScript `App.tsx` owns the ProofPath audit flow,
  project-token references in browser storage, reports, and inquiry drafts.
  `SourceCoverageMap` and `coverageMapModel` provide run-scoped evidence
  coverage. There is no separate pages/types architecture yet. Styling is in
  `frontend/src/styles.css`.
- **Configuration/tests:** FastAPI CORS uses configured origins with
  `allow_credentials=False`; allowed methods are GET/POST/PATCH/DELETE and
  headers are Content-Type and X-Project-Token. Tests use Python unittest and
  frontend Node's test runner. There is one existing PostgreSQL schema file;
  no versioned SQLite/PostgreSQL migration runner exists.

## Existing Grantly v1.4.0 architecture

- A frontend-only React/TypeScript SPA with a single `src/App.tsx`, Tailwind
  styling, a typed fictional seed catalogue, and `useLocalStorage`.
- Pure deterministic engines live in `src/engine/eligibility.ts`,
  `recommendations.ts`, and `comparison.ts`; they cover requirement operators,
  profile/document assessment, application stages, next actions, ranking,
  deadlines, and comparison highlights.
- The engine relies on `src/types/index.ts`; its original `Scholarship.amount`
  and `deadline` are required, and `rankScholarships` assumes an assessment
  exists. Empty requirement lists currently yield 100%/eligible, and
  comparison treats all award amounts as known numbers.
- `src/data/seed.ts` explicitly labels all six records as fictional demo data.
  Persistence is browser-local only; there is no backend, account system, or
  source-verification connection.
- `README.md` documents 36 deterministic engine/workflow tests. Donor tests
  are not run from the donor folder to keep that folder unchanged; the
  v1.4.0 tests will be ported and run in the target repository.

## Shared concepts and conflicts

| Concept | ProofPath | Grantly | Integration decision |
| --- | --- | --- | --- |
| Scholarship | Project name plus source-backed report | Catalogue record and profile requirements | Persist catalogue/provenance separately from ProofPath project and compiled requirements. |
| Requirement | Evidence-review category and selected subfields | Typed field/operator/expected value | Compile only traced, verified claims; unmappable claims remain unresolved. |
| Eligibility | Not currently evaluated | Deterministic profile/document rules | Use Grantly engine with explicit unresolved states and source evidence metadata. |
| Identity/access | Anonymous project token | No identity layer | Add account sessions without removing project-token compatibility. |
| Documents | Source PDFs/webpages used for audit | Metadata statuses only; no file upload | Preserve distinction between audit sources and student document metadata. |
| Persistence | SQLAlchemy/SQLite or PostgreSQL | Browser localStorage | Backend becomes the source of truth for user-owned Grantly data. |
| UI | ProofPath evidence-focused UI | Standalone Grantly workspace | Retain ProofPath report flow and integrate Grantly sections into its shell. |

## Baseline verification

After restoring dependencies from existing manifests/lockfile:

- `backend`: `python -m unittest discover -s tests -v` — **PASS**, 74 tests.
- `frontend`: `npm run test:source-coverage` — **PASS**, 19 tests.
- `frontend`: `npm run build` — **PASS**, TypeScript and Vite production build.
- First attempts without dependencies failed because SQLAlchemy and `tsc` were
  unavailable; isolated backend dependencies and the locked frontend packages
  were then installed, and the baselines above passed.
- No live Gemini, PostgreSQL service, browser automation, or deployed
  authentication checks were part of the baseline.

## Implemented integration

- Ported shared Grantly types and engines under `frontend/src/types/`,
  `frontend/src/engine/`, and target-owned engine tests.
- `backend/app/requirement_compiler.py` plus dedicated compiler tests.
- SQLAlchemy account/session/profile/catalogue/application/document/compiled
  requirement models, with explicit SQLite and PostgreSQL migration scripts.
- Auth, profile, scholarship, eligibility, application, document, and
  evidence-aware API routers registered by `main.py`.
- Transactional requirement compilation in `process_analysis_run()`.
- Integrated ProofPath frontend modules/components and API contracts; keep
  `App.tsx` audit flow and `SourceCoverageMap` behavior.
- Updated environment example, Windows test script, install/migration docs,
  this audit, and the integration blueprint.

The Grantly workspace is integrated into the existing ProofPath shell. It
stores account-owned profile, document metadata, saved opportunities, and
application/checklist records through authenticated APIs. Source-compiled
requirements retain traceable provenance and unresolved claims; reviewer
overrides are separately audited without replacing the original machine value.
The six seed opportunities remain visibly fictional. Student document records
do not include file uploads or independent document verification.

## Risks and compatibility requirements

1. Existing SQLite databases may already exist; migrations must be explicit,
   additive, tested against copies/temporary databases, and never rely on
   `create_all()` to alter existing tables.
2. Existing projects have no owner. New ownership must remain nullable or
   otherwise preserve token-only access for legacy projects.
3. Grantly seed records are fictional and must remain visibly identified as
   demonstrations. They must not be presented as real opportunities.
4. Extraction claims do not define reliable operators by themselves.
   Unsupported mappings, incomplete periods, and incomparable academic scales
   must remain unresolved and traceable.
5. Authentication introduces cookie, CSRF, password hashing, CORS, and
   ownership risks. Do not expose cookie-authenticated mutations to wildcard
   origins or accept client-supplied user IDs as authorization.
6. Original engine behavior needs targeted safeguards for empty/disabled
   requirements, missing assessments, nullable award/deadline values,
   malformed dates, and comparison ties.
7. PostgreSQL migration execution cannot be claimed verified without an
   available PostgreSQL test database.

## Final status and verification

The integration tasks are implemented on `feat/grantly-merge-v2` in separate
commits for Tasks 0–5.

Final local verification:

- `backend`: `python -m unittest discover -s tests -v` — **147 tests passed**.
- `frontend`: `npm run test:source-coverage` — **19 tests passed**.
- `frontend`: `npm run test:grantly-engine` — **77 tests passed**.
- `frontend`: `npm run build` — **TypeScript check and Vite production build
  passed**.
- A local browser check exercised the responsive navigation drawer, Escape
  close, and Document Center route. The document width did not
  exceed the 360px mobile viewport.
- `docs/ui-audit.md` records baseline screenshots, post-change Today captures,
  concrete design differences, and the limitations of the integrated browser
  capture.

Measured production assets, built from the Task 4 commit and the final UI
working tree with the same installed dependencies:

| Asset | Before (raw / gzip) | After (raw / gzip) |
| --- | ---: | ---: |
| JavaScript | 343.91 / 99.46 kB | 352.68 / 101.83 kB |
| CSS | 61.89 / 12.07 kB | 79.46 / 15.36 kB |

SQLite migrations and account/API behavior are covered by the backend tests.
PostgreSQL migrations were not run against a live PostgreSQL server. No live
Gemini key or deployment was available. Therefore the full manual register,
profile-save, sample-source ingestion, evidence-report, override,
recommendation/comparison, and logout smoke test was not completed. No skipped
or deleted tests are reported. Do not treat this branch as merged, deployed,
or production-ready.
