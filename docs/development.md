# Development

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
npx tsc --noEmit
npm run build
```

The automated suites mock Gemini and external HTTP requests. They validate deterministic application behavior, not the availability or semantic accuracy of a live model. Test scenario instructions are in [Validation scenarios](validation-scenarios.md).

## Environment variables

Backend variables are documented in `backend/.env.example`. `DATABASE_URL` is optional; without it, the application uses `backend/proofpath.db`. For a deployed frontend, `VITE_API_BASE_URL` may be set in `frontend/.env`. Configure `CORS_ORIGINS` on the backend to the exact deployed frontend origin.
