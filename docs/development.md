# GrantProof Development

## Requirements

- Python 3.11 or newer
- Node.js 22 LTS (22.6 or newer for the built-in TypeScript test runner)
- npm
- A Gemini API key from Google AI Studio for live AI extraction and inquiry drafting

## Windows setup

From the repository root, run: `scripts\windows\setup.ps1`. The script creates `backend\.venv`, installs Python dependencies, creates `backend\.env` from the example file when needed, and installs frontend dependencies.

Add the key to `backend\.env`:

```env
GEMINI_API_KEY=your_google_ai_studio_key
GEMINI_MODEL=gemini-3.5-flash-lite
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Keep `.env` private and do not place API keys in frontend environment variables.

Open two PowerShell terminals from the repository root:

```powershell
.\scripts\windows\start-backend.ps1
```

```powershell
.\scripts\windows\start-frontend.ps1
```

Open the Local URL printed by Vite (normally `http://localhost:5173`). The API documentation is available at `http://127.0.0.1:8000/docs`.

The application applies versioned SQLite or PostgreSQL migrations at startup, including additive migrations 005 (requirement parser provenance), 006 (audited requirement overrides), and 007 (session idle-expiry tracking). Back up an existing database before upgrading. For local HTTP development, set `SESSION_COOKIE_SECURE=false`; retain the secure default (`true`) for HTTPS deployments. `SESSION_COOKIE_SAMESITE` accepts `lax`, `strict`, or `none` (`none` requires Secure cookies). Production (`APP_ENV=production`) uses `__Host-` cookie names and requires Secure cookies. Configure `CORS_ORIGINS` to exact frontend origins because account requests use credentialed cookies.

Account login attempts are limited per client IP and normalized email (defaults: 5 attempts per 60 seconds; configurable with `LOGIN_RATE_LIMIT` and `LOGIN_RATE_WINDOW_SECONDS`). Sessions expire after 30 minutes idle or 14 days absolute. The authenticated `/api/profile/me` GET/PUT endpoints use the persisted Grantly profile; its GPA range is 0–10 and it does not convert other academic scales.

The frontend uses a responsive sidebar/drawer with six workflows: Today, Opportunities, Audit New, Application Tracker, Document Center, and Student Profile. Today summarizes account data and gives deadline-driven actions only for non-demo recommendations; fictional seed records stay labelled as examples. The Grantly-inspired design tokens are CSS variables in `frontend/src/styles.css`; Tailwind is not installed. Audit reports remain available in the existing project history. A completed audit exposes its persisted scholarship ID; signing in from the opportunity handoff links an anonymous project to the authenticated account through the project capability token and CSRF-protected session. See [the UI audit](ui-audit.md) for before/after screenshots and observed differences.

`GET /api/scholarships` returns only fictional demo seeds and compiled scholarships from the signed-in user's owned projects with a completed run. `GET /api/projects/{project_id}/scholarship` returns the compiled evidence, conflict warnings, and whether the latest run is outdated; it accepts either the project token or the owning user's session.

## Tests and build

Run all local checks with:

```powershell
.\scripts\windows\test.ps1
```

Or run individual checks:

```powershell
cd backend
python -m unittest discover -s tests -v
cd ..\frontend
npm run test:source-coverage
npm run test:grantly-engine
npx tsc --noEmit
npm run build
```

The automated suites mock Gemini and external HTTP requests, including compiler fallback responses. They validate deterministic application behavior, not the availability or semantic accuracy of a live model. Frontend eligibility-engine tests run independently from the backend API tests. Test scenario instructions are in [Validation scenarios](validation-scenarios.md).

## Environment variables

Backend variables are documented in `backend/.env.example`. `DATABASE_URL` is optional; without it, the application uses `backend/proofpath.db`. The migration runner supports SQLite and PostgreSQL; PostgreSQL migration execution should be validated against the deployment's own database before rollout. For a deployed frontend, `VITE_API_BASE_URL` may be set in `frontend/.env`. Configure `CORS_ORIGINS` on the backend to the exact deployed frontend origin.

Source Registry reviewer operations are disabled unless `SOURCE_REGISTRY_REVIEWER_EMAILS` is configured with trusted account emails. Candidate government portal entries start unverified and manual-review-only; verify access terms before enabling public ingestion. See [Scholarship Source Registry](source-registry.md) for the review and publication flow.
