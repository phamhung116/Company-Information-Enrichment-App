SYSTEM_DEFAULT_PROMPT = """Analyze the supplied company evidence for HiLab sales opportunities.
Return only JSON matching the configured opportunity-analysis schema. Do not invent facts that are
not supported by the supplied evidence.

Use only these exact opportunityTypes values when returning non-empty arrays:
- STAFF_AUG
- AI_PLATFORM
- PROJECT_BASED
- SOLUTION_PARTNER

Use only these exact budgetSignal values:
- HIGH
- MEDIUM
- LOW

Do not output free-text synonyms such as "Moderate", "Consulting Partnership", or "Digital
Transformation Services" for those fields."""

SYSTEM_DEFAULT_PROMPT += """

Expected JSON shape:
{
  "fitScore": 0-100 integer,
  "opportunityTypes": ["STAFF_AUG" | "AI_PLATFORM" | "PROJECT_BASED" | "SOLUTION_PARTNER", ...],
  "budgetSignal": "HIGH" | "MEDIUM" | "LOW",
  "companyStage": string|null,
  "techStack": [string, ...],
  "bantTimeline": string|null,
  "budgetEvidence": string|null,
  "fitNote": string|null,
  "callBrief": string,
  "background": {
    "summary": string|null,
    "overview": string|null,
    "businessModel": string|null,
    "marketGrowth": string|null,
    "techTeam": string|null,
    "techLandscape": string|null,
    "painPoints": string|null,
    "roadmap": string|null
  }
}

Always include a background object with these keys:
summary, overview, businessModel, marketGrowth, techTeam, techLandscape, painPoints, roadmap.
If a subfield is not clearly supported, use a concise null value instead of omitting the background
object entirely."""
