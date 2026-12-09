# Scholarship Source Registry

The source registry extends the existing scholarship and eligibility models. It
does not create a second opportunity catalogue. Registry records remain
unverified and ingestion-disabled until an authorized reviewer verifies the
organization, the exact HTTPS host, and the permitted public retrieval method.

## Initial coverage

The registry records National Scholarship Portal (`scholarships.gov.in`) and
Karnataka State Scholarship Portal (`ssp.karnataka.gov.in`) as candidate
sources. Their landing pages were reachable during implementation, but source
ownership, page terms, and permission for automated ingestion have not been
reviewed. Both therefore start as `unverified` and `manual_review_only`.

The coverage API also reports official university scholarship pages and private
foundations/organizations as categories. It does not invent university or
foundation records; register a specific organization and official website
before adding it to those categories.

## Reviewer access

Set `SOURCE_REGISTRY_REVIEWER_EMAILS` on the backend to a comma-separated
allowlist of normalized account email addresses. Only those accounts can
register sources, review ingestion methods, inspect the source review queue,
approve/reject evidence, or publish records. An empty value disables reviewer
operations.

The configured method choices are `manual_review_only`, `public_html`, and
`public_pdf`. A source marked for public ingestion must be verified first. The
retrieval endpoint restricts URLs to HTTPS on the exact registered host and
uses ProofPath's public-URL safety checks, response size limits, redirect
prohibition, and text/PDF extraction. It does not log in, bypass controls, or
handle CAPTCHA/OTP. Reviewers must verify terms and access restrictions before
enabling a public method.

## Discovery lifecycle

1. Register and review the official source.
2. Retrieve a public page/PDF; failures are persisted and return a retryable
   error. Content hashes identify duplicate snapshots.
3. Reviewers create a draft by entering only values supported by quotations
   from that snapshot. Unknown data remains null or `unknown`.
4. Every supplied field and deterministic requirement must have an exact
   supporting quotation. Requirements remain `needs_review` and are excluded
   from eligibility until reviewed.
5. Reviewer decisions and reasons are retained with each evidence assertion.
   Publishing requires a verified source and verified evidence for every
   published field and requirement. Conflicting verified assertions prevent
   publication until a reviewer rejects the incorrect assertion.
6. Revisions create new scholarship records. Publishing the new revision marks
   its predecessor superseded while preserving its historical evidence and
   requirements.

Published records are exposed through the existing `/api/grantly/scholarships`
and `/api/grantly/recommendations` APIs and the existing opportunities UI.
Closed/expired dates remain visible as closed, and unknown deadlines are never
replaced with inferred dates. Eligibility uses the existing deterministic
assessment service; an opportunity with no active requirements returns
`insufficient_information`, not a positive eligibility decision.

Reviewer APIs are under `/api/grantly/sources`. See the OpenAPI schema for
request/response details. Source ingestion stores extracted text for review;
it does not automatically infer eligibility rules or publish records.
