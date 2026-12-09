# GrantProof — Scholarship Research and Application Support

GrantProof brings opportunity discovery, source-based scholarship audits, application tracking, and profile/document records into one student workflow. Applicants can compare curated examples with source-linked opportunities compiled from an audit, inspect evidence, and manage application next steps.

GrantProof is an information and organization assistant. It does not certify eligibility, establish that a source is authoritative, or guarantee that an application is complete.

## Four workflows

- **Opportunities** combines curated listings and source-linked audited scholarships. Eligibility is rule-based and insufficient information remains explicit.
- **Audit New** reviews text-based PDFs and permitted public webpages against an editable checklist, then offers a direct handoff to the persisted scholarship record.
- **Application Tracker** tracks saved opportunities and application checklists.
- **Profile & Documents** stores user-provided profile facts and privately uploaded documents; an upload is not treated as verified.
- **Source Registry** tracks candidate official sources, access-method review, ingestion history, evidence review, and publication into the existing opportunity catalogue.

## What it does

- Reviews text-based PDFs and permitted public webpages.
- Uses Gemini to extract candidate scholarship claims from selected source material.
- Validates each accepted quotation against its cited source and page before including it in the report.
- Assesses six common requirements: eligibility, deadline and cycle, required documents, award amount, application process, and renewal conditions.
- Compares claims only when their relevant cycle, applicant, date, currency, and payment-period context is sufficiently clear.
- Produces prioritized verification actions and optional Gemini-assisted inquiry drafts tied to the selected report.
- Preserves completed report history and source coverage for each analysis run.
- Uses one account profile for opportunity matching, saved scholarships, and application readiness.
- Compiles only source-revalidated audit claims into requirement records; unsupported claims remain unresolved, and any reviewer override is stored separately from the original machine value.

## Project layout

```text
GrantProof/
├── backend/
│   ├── app/                 # API, extraction, analysis, persistence
│   ├── migrations/          # Database schema migrations
│   ├── tests/                # Backend regression and scenario tests
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   ├── src/                  # React application and UI features
│   ├── tests/                # Frontend model tests
│   ├── package.json
│   └── vite.config.ts
├── docs/                     # Architecture, development, evidence, testing
├── sample-data/              # Synthetic demonstration PDFs
├── scripts/windows/          # Windows setup, run, and test commands
├── .gitignore
└── README.md
```

## Quick start — Windows

### 1. Install prerequisites

Install Python 3.11+, Node.js 22 LTS, and npm. A Gemini API key is required for live extraction and inquiry generation.

### 2. Set up the project

Open PowerShell in the project root and run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
.\scripts\windows\setup.ps1
```

The setup script creates `backend\.venv`, installs backend and frontend dependencies, and creates `backend\.env` from `backend\.env.example` if it does not exist.

### 3. Configure Gemini

Edit `backend\.env` and set your key:

```env
GEMINI_API_KEY=your_google_ai_studio_key
GEMINI_MODEL=gemini-3.5-flash-lite
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Do not commit this file or put the key in the frontend.

### 4. Start the application

Open two PowerShell terminals in the project root. Run one command in each terminal:

```powershell
.\scripts\windows\start-backend.ps1
```

```powershell
.\scripts\windows\start-frontend.ps1
```

Open the Local URL printed by Vite (usually `http://localhost:5173`). The API and interactive API documentation are available at `http://127.0.0.1:8000` and `http://127.0.0.1:8000/docs`.

## Run tests and build

```powershell
.\scripts\windows\test.ps1
```

This runs the backend regression suite, the frontend coverage-model tests, the TypeScript check, and the Vite production build. See [Development](docs/development.md) for individual commands.

## Evidence and known limitations

A quotation match verifies that text is present on the cited page. It does not prove that the AI interpretation is semantically correct or that the source is current, official, or applicable to an applicant. Failed sources are never treated as evidence that a requirement is absent. Missing support is described as **No validated evidence identified**.

The current analysis worker uses FastAPI in-process background tasks and is intended for a single-instance prototype. Scanned/image-only PDFs are not supported. Audit projects use browser-held capability tokens; authenticated project creation associates them with the account, and an authenticated handoff can claim an anonymous project. The source registry does not enable public ingestion until a reviewer has checked source permissions. Student document uploads remain unverified until separately reviewed. Review [Security and evidence](docs/security-and-evidence.md) before exposing the application publicly.

## Documentation

- [Architecture](docs/architecture.md)
- [Development and local commands](docs/development.md)
- [Security and evidence rules](docs/security-and-evidence.md)
- [Scholarship source registry](docs/source-registry.md)
- [Validation scenarios](docs/validation-scenarios.md)
- [Unified UX blueprint](docs/GRANTPROOF_UNIFIED_UX_BLUEPRINT.md)
- [Synthetic sample data](sample-data/README.md)
