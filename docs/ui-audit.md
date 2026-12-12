# UI audit

## Capture method and scope

Baseline captures were taken on 2026-12-12 at 1280x900 (desktop) and 375x812 CSS pixels (mobile). The Grantly reference was the clean local `Grantly-v1.4.0` checkout whose `origin` is `anandrajput0210/grantly-scholarship-workspace`; it was copied to a temporary directory to install dependencies and run, and the donor checkout was not modified. The deployed Vercel page could not be opened in the integrated browser, so the local reference checkout was used instead.

The merged app was run locally against a temporary SQLite database. Its screenshots show the signed-in workspace for a synthetic local review account; the six displayed scholarships remain visibly labelled fictional demos. The API had no Gemini key configured, so the baseline set-up screen was captured but a live report was not generated.

ProofPath's `frontend/package.json` does not include Tailwind. The merged UI will use CSS custom properties rather than adding a styling dependency. The existing stylesheet already uses DM Sans and Manrope; Grantly adds an Inter/system fallback, a neutral sage canvas, dark ink, green action colour, white surfaces, fine borders, soft shadows, and a visible green focus ring.

## Concrete differences

| Area | Grantly reference | Merged baseline |
| --- | --- | --- |
| Layout and navigation | A 268px left sidebar with five named destinations, a persistent top page header, and a drawer on small screens. | A centered, 1120px-wide page with a horizontal four-item header. Audit is a separate workflow; documents are combined with profile. |
| Information hierarchy | Opens on an overview with a welcome panel, four progress cards, recommendations, prioritized next actions, an application pipeline, and profile quality. | Opens directly on opportunities. The audit page has a large hero before the form; tracker and profile start as separate panels. There is no Today/action-center destination. |
| Colour and surfaces | Light `#F5F6F2` canvas, `#172B38` ink, `#278566` green, white cards, and `#E7EBE6` dividers. | Dark navy background, pale text, blue-violet actions, translucent panels, and green/amber status accents. |
| Typography | DM Sans body and Manrope display; mostly compact 10–14px supporting labels. | DM Sans, Manrope, and DM Mono; many report labels use 8–10px mono text, which competes with the evidence content at mobile sizes. |
| Spacing and components | Consistent rounded 12–24px cards, compact two-column discovery cards, dashboard summaries, badges, and a profile-quality panel. | The visual system is spread across a long stylesheet with many one-off dark colours. Opportunity cards carry dense evidence/history details; the dashboard grouping is absent. |
| Empty, loading, and error states | Local demo data keeps the main pages populated; the UI includes a clear demo-data notice and empty states for applications. | The new account starts with an empty tracker and profile/document center. Account loading and request errors are surfaced; an unconfigured Gemini key adds a prominent audit warning. |
| Accessibility and responsiveness | Skip-to-content link, active navigation state, keyboard-operable drawer with Escape/focus management, and reduced-motion support. | Navigation exposes `aria-current`, evidence sections use native disclosures, and the inquiry modal handles Escape. No skip link or drawer exists; at 375px the horizontal navigation wraps and the service-status label is cramped, though the measured page width did not overflow. |
| Evidence workflow | Focuses on recommendation, comparison, tracker, profile, and document metadata. | Adds source/page/quotation-linked report details, source-to-requirement coverage, rejected-claim explanations, and historical run context. Preserve these evidence features while applying Grantly's visual hierarchy. |

## Baseline screenshots

### Grantly reference — Overview

| Desktop | 375px |
| --- | --- |
| ![Grantly overview desktop](./ui-audit/baseline/donor/donor-overview-desktop.png) | ![Grantly overview mobile](./ui-audit/baseline/donor/donor-overview-mobile.png) |

### Grantly reference — Discover scholarships

| Desktop | 375px |
| --- | --- |
| ![Grantly discovery desktop](./ui-audit/baseline/donor/donor-discover-desktop.png) | ![Grantly discovery mobile](./ui-audit/baseline/donor/donor-discover-mobile.png) |

### Grantly reference — Application tracker

| Desktop | 375px |
| --- | --- |
| ![Grantly tracker desktop](./ui-audit/baseline/donor/donor-applications-desktop.png) | ![Grantly tracker mobile](./ui-audit/baseline/donor/donor-applications-mobile.png) |

### Grantly reference — Document center

| Desktop | 375px |
| --- | --- |
| ![Grantly documents desktop](./ui-audit/baseline/donor/donor-documents-desktop.png) | ![Grantly documents mobile](./ui-audit/baseline/donor/donor-documents-mobile.png) |

### Grantly reference — Profile

| Desktop | 375px |
| --- | --- |
| ![Grantly profile desktop](./ui-audit/baseline/donor/donor-profile-desktop.png) | ![Grantly profile mobile](./ui-audit/baseline/donor/donor-profile-mobile.png) |

### Merged baseline — Opportunities

| Desktop | 375px |
| --- | --- |
| ![Merged opportunities desktop](./ui-audit/baseline/merged/merged-opportunities-desktop.png) | ![Merged opportunities mobile](./ui-audit/baseline/merged/merged-opportunities-mobile.png) |

### Merged baseline — Audit setup

| Desktop | 375px |
| --- | --- |
| ![Merged audit setup desktop](./ui-audit/baseline/merged/merged-audit-setup-desktop.png) | ![Merged audit setup mobile](./ui-audit/baseline/merged/merged-audit-setup-mobile.png) |

### Merged baseline — Application tracker

| Desktop | 375px |
| --- | --- |
| ![Merged tracker desktop](./ui-audit/baseline/merged/merged-applications-desktop.png) | ![Merged tracker mobile](./ui-audit/baseline/merged/merged-applications-mobile.png) |

### Merged baseline — Profile and documents

| Desktop | 375px |
| --- | --- |
| ![Merged profile desktop](./ui-audit/baseline/merged/merged-profile-desktop.png) | ![Merged profile mobile](./ui-audit/baseline/merged/merged-profile-mobile.png) |

## Post-change review

The revised shell and Today action center were captured at desktop and mobile sizes. The integrated browser viewport was constrained during the post-change capture; the screenshots preserve the captured page and are not represented as a manual 1280x900 / 375x812 device test. The browser check confirmed no horizontal document overflow at a 360px CSS viewport and exercised drawer Escape close and Document Center navigation. The drawer and inquiry-dialog handlers return focus to their triggers.

| Today action center | Desktop | Mobile |
| --- | --- | --- |
| Post-change | ![Today desktop](./ui-audit/after/merged-today-desktop.png) | ![Today mobile](./ui-audit/after/merged-today-mobile.png) |

The final UI now has a fixed sidebar on desktop and a keyboard-operable drawer on small screens; a Today action center; separate opportunity, comparison, tracker, document, profile, and evidence-audit destinations; and a shared light palette applied to the report/evidence components. The document center and profile form, Today view, and app shell were extracted into feature/components modules. The inquiry dialog traps Tab focus and closes with Escape. CSS custom properties include color, type scale, spacing, radius, shadow, and focus-ring tokens. CSS reduced-motion and visible focus styles remain enabled.

The report view could not be populated from a live audit because Gemini was not configured. No claim is made that live Gemini, deployment, or a full manual register-to-logout smoke test was verified. The baseline report screenshot was consequently unavailable; the report UI remains covered by the source-level tests and production build.
