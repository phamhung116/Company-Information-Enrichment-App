# Project Instructions

These instructions apply to the entire repository.

## Source priority

For approved business behavior and interface work, use sources in this order:

1. Approved feature specification under `specs/001-company-enrichment-mvp/`.
2. Project constitution at `.specify/memory/constitution.md`.
3. Prototype at `docs/product-inputs/company-enrichment/Company Enrichment Prototype.dc.html` for user flows, screen structure, labels, ordering, and visible states.
4. `docs/product-inputs/company-enrichment/uploads/apple-DESIGN (1).md` for visual language and typography.
5. Backend contracts under `specs/001-company-enrichment-mvp/contracts/` for available data and operations.
6. Existing application code.

If two sources conflict, preserve the higher-priority source and report the conflict. Do not silently reconcile it.

## Reference-backed frontend work

Before editing a screen backed by the prototype or design guide:

- Read the affected reference completely and inventory routes, section order, labels, controls, fields, and empty/loading/error/success states.
- Map visible data to the verified API contract. Do not invent fields, values, endpoints, labels, sections, or explanatory copy.
- Preserve referenced grouping, ordering, visibility, typography roles, and interaction behavior. Treat deviations as product changes requiring explicit approval.
- If required data is unavailable, keep the approved field visible with its empty state and report the contract gap.
- Add regression tests for required and forbidden elements, material ordering, and empty states. Compare relevant viewports with the reference when practical.

For Company Detail and Contact Detail, the sub-header title must resolve to the loaded entity name. Generic route labels such as "Hồ sơ công ty" or "Người liên hệ" are not valid final titles.

## Implementation boundaries

- Use `apps/web/` for frontend code and `apps/api/` for backend code.
- Keep frontend behavior within the documented API contract. When a documented operation is absent at runtime, implement the smallest contract-compatible backend gap only when the requested UI depends on it.
- Never commit or log secrets, credentials, cookies, tokens, or API keys.
- Preserve unrelated user changes and run proportionate lint, tests, builds, and contract checks after edits.
