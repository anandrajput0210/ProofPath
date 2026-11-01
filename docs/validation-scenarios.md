# Validation scenarios

All PDFs in `sample-data/` are fabricated test fixtures. They are not real scholarship rules, official notices, or authoritative guidance. Do not publish their sample dates or amounts as facts.

## Scenario A - Same-cycle deadline and award conflicts

**Purpose:** Confirm that ProofPath raises potential conflicts when two different sources state different values for the same scholarship, cycle, applicant scope, and comparable value context.

1. Start the backend and frontend.
2. Enter:
   - Scholarship: `Demo Scholarship`
   - Target cycle: `2026-27`
   - Applicant category: `Undergraduate`
3. Upload these two PDFs:
   - `sample-scholarship-notice.pdf`
   - `sample-scholarship-conflict-notice.pdf`
4. Enable `Application deadline and cycle` and select `Closing date`.
5. Enable `Scholarship amount` and select `Award amount`.
6. Run the audit.

**Expected signals if Gemini extracts the facts and metadata correctly:**

- A `potential_conflict` finding for `application_deadline` (15 Dec 2026 versus 20 Dec 2026).
- A `potential_conflict` finding for `scholarship_amount` (INR 20,000 versus INR 25,000, single payment).
- Both claims in each finding should retain the correct source name and page reference.
- The verification checklist should ask the user to confirm the official value.

A missing finding does not by itself prove that the deterministic comparison engine is broken. First inspect the extracted claims: Gemini must return the correct value, `date_role`, currency, payment period, cycle, applicant category, and matching subfield. If that metadata is absent or different, the comparison should remain unclear or not be made.

## Scenario B - Earlier-cycle information

**Purpose:** Confirm that older application-cycle details are warned about, not misrepresented as a same-cycle conflict.

1. Use the same scholarship name, target cycle `2026-27`, and applicant category `Undergraduate`.
2. Upload:
   - `sample-scholarship-notice.pdf`
   - `sample-scholarship-earlier-cycle.pdf`
3. Enable the application deadline and scholarship amount requirements.
4. Run the audit.

**Expected signals if the claims are extracted correctly:**

- Earlier-cycle information for claims explicitly scoped to `2025-26`.
- Comparison-context mismatch for values that belong to different cycles.
- No `potential_conflict` solely because the older and target-cycle values differ.
- A verification task to locate the official notice for `2026-27`.

## Scenario C - Incomplete checklist coverage

**Purpose:** Confirm that evidence for one eligibility subfield does not make the entire requirement look complete.

1. Upload `sample-scholarship-notice.pdf` (the FAQ may be added as a second source).
2. Enable `Eligibility criteria`.
3. Select these subfields:
   - `Academic qualifications`
   - `Age limits`
   - `Income limits`
4. Run the audit.

**Expected result:**

- Academic qualifications should have evidence if Gemini extracts the explicit 70-percent criterion.
- Age limits and income limits should be `not_identified_in_reviewed_material` because the synthetic sources do not state them.
- The requirement should be `partially_answered`, not fully covered.
- A verification task should name the unresolved subfields.

## Scenario D - Source-review failure

**Purpose:** Ensure an unreadable or unavailable source is not treated as evidence that a requirement is missing.

1. Upload a valid sample PDF.
2. Add an HTTP URL that the local backend blocks, such as `http://127.0.0.1:8000/api/health`.
3. Run the audit.

**Expected result:**

- The local URL should be listed as failed/rejected by URL security checks.
- Findings from the valid PDF may still be displayed.
- The report should mark the review as partial and warn that conclusions are limited to successfully analyzed material.
- A source-review verification task should be created.

## How to interpret a mismatch between expected and observed results

For each potential conflict, inspect the two individual claims before blaming the comparison engine. A direct comparison requires:

- The same requirement and comparable subfield.
- For deadlines, the same explicit date role (for example, closing date versus closing date).
- The same explicit application cycle.
- Comparable applicant-category scope.
- For monetary values, the same currency and payment period.

If context is missing, ProofPath should report that comparison context is unclear rather than asserting a contradiction. Opening dates and closing dates are different facts. A renewal cycle immediately following the target initial application cycle is not automatically stale.

## Test evidence and limits

Run the deterministic backend suite from `backend/`:

```powershell
python -m unittest discover -s tests -v
```

The fixture tests load the actual PDFs, validate page-specific quotations, and exercise the comparison and coverage rules with controlled candidate claims. The Gemini call is mocked in these tests. They prove that the deterministic validator/comparison path behaves as expected for the fixture cases; they do **not** prove that a live Gemini model will extract every claim or metadata field perfectly. Live results can vary, so inspect source quotations and extracted metadata in Swagger/the report.
