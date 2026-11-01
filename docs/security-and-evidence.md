# Evidence, privacy, and security

## Evidence handling

- Uploaded and fetched source text is treated as untrusted data, not as model instructions.
- A displayed claim must refer to a source in the selected audit and a page extracted from that source.
- The quoted text must match the cited page exactly or after whitespace and line-break normalization.
- A quotation match confirms text presence; it does not prove the interpretation is correct, the source is authoritative, or the information is current or applicable to an applicant.
- A failed source is not treated as evidence that a requirement is missing. Findings are scoped to successfully reviewed material.
- Missing support is reported as `No validated evidence identified`, not as proof that a fact does not exist.

## Comparison rules

- Claims are compared only when their requirement and relevant subfield match.
- Deadline comparisons require the same explicit date role, application cycle, and applicant scope. Opening and closing dates are different facts.
- Monetary comparisons require matching currency, payment period, application cycle, and applicant scope.
- Unknown or mismatched context produces a review signal rather than a confirmed conflict.
- A renewal period immediately following the target initial application cycle is not automatically considered stale.

## Data and access

- Project creation issues a high-entropy capability token. The database stores its SHA-256 hash; project endpoints require the token in `X-Project-Token`.
- The browser stores the token in local storage so the project can be reopened in that browser. Anyone who obtains the token can access that project. This is a prototype access model, not account-based authentication.
- Extracted source text and report snapshots are stored in the database. Original PDF binaries are not retained.
- Back up the database before upgrades or moving between project bundles. Do not commit `.env`, local database files, or access tokens.

## Source and network limits

- Up to three source inputs per audit.
- Text-based PDFs only; scanned/image-only and encrypted PDFs are not supported.
- PDF size, page count, and extracted-text limits are enforced by the backend.
- Web sources are limited to supported HTTP/HTTPS content types. Redirects, credential-bearing URLs, private IPs, loopback, link-local, and non-public destinations are rejected.
- Webpage references use page 1 because HTML pages do not have PDF page numbers.

These controls are prototype safeguards. A public deployment should add strict outbound network egress controls, a durable worker, operational monitoring, backups, and an account/authorization model appropriate to its users.
