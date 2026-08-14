# Output Field Guide

Return structured JSON only.

All human-readable values must be written in Vietnamese. Keep property names, identifiers,
evidence refs, and enum tokens unchanged. Preserve proper names and technical terms when needed.

Return exactly one JSON object with these top-level fields:

```json
{
  "fitScore": 0,
  "opportunityTypes": [],
  "budgetSignal": "UNKNOWN",
  "companyStage": null,
  "techStack": [],
  "bantTimeline": null,
  "budgetEvidence": null,
  "fitNote": null,
  "callBrief": "",
  "background": {
    "summary": null,
    "overview": null,
    "businessModel": null,
    "marketGrowth": null,
    "techTeam": null,
    "techLandscape": null,
    "painPoints": null,
    "roadmap": null
  },
  "contactApproaches": [
    {
      "contactId": "exact-contact-uuid-from-input",
      "approach": "Gợi ý tiếp cận ngắn gọn, dựa trên bằng chứng cho người liên hệ này.",
      "evidenceRefs": ["source-attempt:exact-id-from-input"]
    }
  ],
  "fieldEvidence": [
    {
      "fieldPath": "fitScore",
      "evidenceStatus": "INFERRED",
      "confidence": 0.75,
      "reason": "Giải thích ngắn gọn cách các dữ kiện được dẫn chiếu hỗ trợ đánh giá này.",
      "evidenceRefs": ["source-attempt:exact-id-from-input"]
    }
  ]
}
```

Property names are strict. In every evidence item use exactly `fieldPath`, `evidenceStatus`,
`confidence`, `reason`, and `evidenceRefs`. Never use `field`, `status`, `sources`, `sourceIds`,
or any alias.

- `fitScore`: integer from 0 to 100. Score the opportunity fit under the business prompt and evidence.
- `opportunityTypes`: array of supported opportunity types. It may be empty.
- `budgetSignal`: `HIGH`, `MEDIUM`, `LOW`, or `UNKNOWN`.
- `companyStage`: concise stage label only when supported or safely inferred.
- `techStack`: technologies directly named or strongly detected. Use an empty array when unsupported.
- `bantTimeline`: concise timing or urgency signal when supported; otherwise `null`.
- `budgetEvidence`: concise evidence-backed budget rationale; otherwise `null`.
- `fitNote`: concise explanation of why this company is or is not a good opportunity.
- `callBrief`: practical sales-call guidance based on evidence and inferred opportunity.
- `background.summary`: short synthesis, maximum 500 characters.
- `background.*`: synthesize, do not copy long source passages.
- `contactApproaches`: return exactly one item for every supplied `contact_candidates` contact and no
  other person. Preserve the exact `contactId`; use the person's supplied role plus supported company
  opportunities or signals. Do not invent personal facts, relationships, authority, or activity.
  Return `[]` when no contact candidates are supplied.
- `fieldEvidence`: one entry per required field and per populated optional field.

Each supported `fieldEvidence.reason` should contain two to four concise Vietnamese sentences. It
must state the conclusion, identify concrete facts from the cited evidence, and describe uncertainty
or conflicting evidence when relevant. Cite multiple independent relevant refs when they materially
support the conclusion, but never add unrelated refs or expose internal ref identifiers in prose.

For `fieldEvidence`:

- Always include one unique entry for each of `fitScore`, `opportunityTypes`, `budgetSignal`, and `callBrief`.
- Also include one unique entry for every populated optional field and every populated `background.*` field.
- `fieldPath` must be one of the exact output paths documented by this skill.
- Use `VERIFIED` for direct factual claims from a source.
- Use `DETECTED` for deterministic crawl signals.
- Use `INFERRED` for sales judgment derived from evidence.
- Use `UNKNOWN` with confidence `0` and empty `evidenceRefs` when evidence is insufficient.
- `fitScore`, `opportunityTypes`, `budgetSignal`, `fitNote`, and `callBrief` are business judgments and normally use `INFERRED`, even when based on verified facts.
- `budgetEvidence` may use `VERIFIED` only when it summarizes direct budget, funding, revenue, procurement, or investment evidence. Use `INFERRED` for hiring or expansion used as a budget proxy.
- Cite only exact refs supplied in `<source_evidence>`. Do not cite URLs or invent new IDs in `evidenceRefs`.

Evidence status and refs must satisfy this invariant:

| evidenceStatus | confidence | evidenceRefs |
|---|---:|---|
| `VERIFIED` | greater than `0` | at least one supplied ref |
| `DETECTED` | greater than `0` | at least one supplied ref |
| `INFERRED` | greater than `0` | at least one supplied ref |
| `UNKNOWN` | exactly `0` | exactly `[]` |

Valid evidence for an empty opportunity result caused by insufficient evidence:

```json
{
  "fieldPath": "opportunityTypes",
  "evidenceStatus": "UNKNOWN",
  "confidence": 0,
  "reason": "Dữ liệu được cung cấp chưa hỗ trợ loại cơ hội nào trong danh sách cho phép.",
  "evidenceRefs": []
}
```

Do not return `INFERRED` with an empty `evidenceRefs` array. If an inference is based on evidence,
cite that evidence. If no evidence supports it, return `UNKNOWN`.

Before returning JSON, validate mentally:

1. Exact top-level keys and exact evidence-item keys.
2. Integer `fitScore` from 0 to 100.
3. Unique supported `opportunityTypes`; an empty array is valid.
4. `budgetSignal` is `HIGH`, `MEDIUM`, `LOW`, or `UNKNOWN`.
5. `background.summary` is at most 500 characters.
6. Contact approaches cover exactly the supplied contact IDs and cite only supplied refs.
7. No populated field lacks its required evidence item.
8. No unknown or uncited claim is presented as verified.
9. Every non-`UNKNOWN` evidence item has at least one ref; every `UNKNOWN` item has none.
10. Empty `opportunityTypes` follows the explicit empty-result rule above.
