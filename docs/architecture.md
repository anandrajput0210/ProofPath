# Architecture

ProofPath is a React application backed by a FastAPI service. The service extracts source text, asks Gemini to identify candidate claims, validates each quotation against its original source page, and applies deterministic rules to assess coverage and comparison context.

## Request flow

1. The React workspace sends scholarship context, selected requirements, and source files or public URLs to the API.
2. `source_ingestion.py` extracts PDF pages or readable webpage text while enforcing file, page, size, URL, and network restrictions.
3. `ai_extraction.py` sends the selected source text and checklist context to Gemini and validates the structured response shape.
4. `analysis_engine.py` validates source IDs, page numbers, and quotations, then computes requirement coverage, comparison signals, and verification tasks.
5. `project_api.py` manages saved projects, sources, immutable analysis runs, report history, and inquiry drafts.
6. `database.py` provides SQLAlchemy models and the SQLite/PostgreSQL connection layer.

## Application structure

- `frontend/src/App.tsx` — primary workspace and report composition.
- `frontend/src/components/SourceCoverageMap.tsx` — run-scoped source/requirement coverage UI.
- `frontend/src/features/reporting/coverageMapModel.ts` — pure source coverage model.
- `frontend/src/styles.css` — shared application styling.
- `backend/app/main.py` — FastAPI application and stateless audit endpoints.
- `backend/app/project_api.py` — saved-project and report lifecycle endpoints.
- `backend/app/analysis_engine.py` — deterministic evidence and comparison rules.

## User-interface modes

Shinchan Mode changes presentation copy and visual treatment only. It does not alter extraction prompts, audit rules, statuses, or evidence. The version comparison view uses only accepted claims from the selected analysis runs and preserves their source/page metadata. Inquiry drafts are generated from the selected report context; supporting quotations and page references remain visible to the user.

## Persistence

SQLite is used by default. Set `DATABASE_URL` to a PostgreSQL connection string to use PostgreSQL. Completed analysis runs retain their own input snapshots and report data. Editing project inputs marks the latest report as outdated; a failed rerun does not replace the last successful report.

The analysis runner currently uses FastAPI in-process background tasks. It is suitable for a single-instance prototype, not a durable distributed queue. A multi-instance production deployment should use a persistent job queue or managed worker.
