# Evidence, privacy, and security

## Evidence handling

- Uploaded and fetched source text is treated as untrusted data, not as model instructions.
- A displayed claim must refer to a source in the selected audit and a page extracted from that source.
- The quoted text must match the cited page exactly or after whitespace and line-break normalization.
- A quotation match confirms text presence; it does not prove the interpretation is correct, the source is authoritative, or the information is current or applicable to an applicant.
- A failed source is not treated as evidence that a requirement is missing. Findings are scoped to successfully reviewed material.
- Missing support is reported as `No validated evidence identified`, not as proof that a fact does not exist.
- Requirement compilation uses deterministic parsing first. A Gemini fallback may classify only verified claims in supported income, academic, residency/category, or document subfields; every source snippet is revalidated and fallback rules remain marked for human verification. Numeric values are derived from cited text, never accepted from the model. Unsupported criteria (including age details without the required explicit context, full-time enrolment, and institution recognition) remain unresolved and traceable.

## Comparison rules

- Claims are compared only when their requirement and relevant subfield match.
- Deadline comparisons require the same explicit date role, application cycle, and applicant scope. Opening and closing dates are different facts.
- Monetary comparisons require matching currency, payment period, application cycle, and applicant scope.
- Unknown or mismatched context produces a review signal rather than a confirmed conflict.
- A renewal period immediately following the target initial application cycle is not automatically considered stale.

## Data and access

- Project creation issues a high-entropy capability token. The database stores its SHA-256 hash; project endpoints require the token in `X-Project-Token`.
- The browser stores the token in local storage so the project can be reopened in that browser. Anyone who obtains the token can access that project. This is a prototype access model, not account-based authentication.
- Grantly accounts use Argon2id password hashes and opaque, hashed sessions in an HttpOnly cookie. Unknown-account logins perform a dummy password verification; login attempts are rate-limited per IP and normalized email. Sessions are revoked on logout and expire after 30 minutes idle or 14 days absolute.
- Unsafe authenticated mutations require a CSRF token. Login and registration reject unconfigured `Origin` values and require CSRF when an active account session is already present.
- Credentialed CORS is restricted to a non-empty, explicit `CORS_ORIGINS` allowlist, including `PUT` and `X-CSRF-Token`. Configure exact production origins and use HTTPS. Cookies default to `Secure; SameSite=Lax`; configure `SESSION_COOKIE_SAMESITE` as needed. `APP_ENV=production` requires Secure cookies and adds the `__Host-` prefix.
- `/api/profile/me` and `/api/grantly/profile` share one persisted profile service. The `/api/profile/me` contract validates GPA 0–10, non-negative family income, supported study levels, and canonical state/category values. User identity always comes from the authenticated session, not a client-supplied user id.
- Grantly document records contain metadata and status only; the application does not accept or store document uploads and does not independently verify them.
- Grantly's six demo opportunities are fictional and labeled as such. Recommendation fit is deterministic guidance, not an award probability.
- Reviewer overrides to source-compiled requirements retain the immutable machine value and operator, record the reviewer/time/reason and before/after state in an audit table, and can be reset to the source value. Disabling a rule excludes it from eligibility evaluation while retaining its provenance.
- Extracted source text and report snapshots are stored in the database. Original PDF binaries are not retained.
- Back up the database before upgrades or moving between project bundles. Do not commit `.env`, local database files, or access tokens.

## Source and network limits

- Up to three source inputs per audit.
- Text-based PDFs only; scanned/image-only and encrypted PDFs are not supported.
- PDF size, page count, and extracted-text limits are enforced by the backend.
- Web sources are limited to supported HTTP/HTTPS content types. Redirects, credential-bearing URLs, private IPs, loopback, link-local, and non-public destinations are rejected. The public IP resolved during validation is pinned for the outbound connection to prevent DNS rebinding.
- Webpage references use page 1 because HTML pages do not have PDF page numbers.

These controls are prototype safeguards. A public deployment should add strict outbound network egress controls, a durable worker, operational monitoring, backups, and deployment-specific PostgreSQL migration validation.
