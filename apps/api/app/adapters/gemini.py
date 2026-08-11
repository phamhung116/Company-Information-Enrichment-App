import json
import logging
from typing import Any, Literal

from google import genai
from google.genai import types

from app.adapters.protocols import AnalysisRequest
from app.infrastructure.settings import Settings

logger = logging.getLogger("company_enrichment.adapters.gemini")

_OPPORTUNITY_TYPE = Literal[
    "STAFF_AUG",
    "AI_PLATFORM",
    "PROJECT_BASED",
    "SOLUTION_PARTNER",
]
_BUDGET_SIGNAL = Literal["LOW", "MEDIUM", "HIGH"]

class GeminiAnalysisAdapter:
    """AI analysis adapter using Google Gemini."""

    def __init__(self, settings: Settings) -> None:
        if not settings.gemini_api_key:
            raise ValueError("GEMINI_API_KEY is not configured.")
        self.client = genai.Client(api_key=settings.gemini_api_key)
        self.model_name = settings.gemini_model or "gemini-3.6-flash"

    async def analyze(self, request: AnalysisRequest) -> dict[str, Any]:
        """Run analysis using Gemini."""
        from app.enrichment.analysis import OpportunityAnalysisOutput
        
        system_instruction = request.prompt_snapshot
        
        # Build the prompt by converting snapshots to JSON
        user_prompt = "Source data:\n" + json.dumps(request.source_snapshots, indent=2, default=str)
        
        logger.info(
            "gemini_analysis_started",
            extra={
                "job_id": str(request.job_id),
                "attempt_id": str(request.attempt_id),
                "model": self.model_name,
            },
        )
        
        # Create proxy Pydantic models to avoid 'extra="forbid"' which Gemini API rejects 
        # (due to 'additionalProperties' or 'additional_properties' in JSON schema).
        from pydantic import BaseModel
        
        class BackgroundInfoProxy(BaseModel):
            summary: str | None
            overview: str | None
            businessModel: str | None
            marketGrowth: str | None
            techTeam: str | None
            techLandscape: str | None
            painPoints: str | None
            roadmap: str | None

        class OpportunityAnalysisOutputProxy(BaseModel):
            fitScore: int
            opportunityTypes: list[_OPPORTUNITY_TYPE]
            budgetSignal: _BUDGET_SIGNAL
            companyStage: str | None
            techStack: list[str]
            bantTimeline: str | None
            budgetEvidence: str | None
            fitNote: str | None
            callBrief: str
            background: BackgroundInfoProxy

        schema_hint = json.dumps(
            {
                "fitScore": "integer 0..100",
                "opportunityTypes": [
                    "STAFF_AUG",
                    "AI_PLATFORM",
                    "PROJECT_BASED",
                    "SOLUTION_PARTNER",
                ],
                "budgetSignal": ["LOW", "MEDIUM", "HIGH"],
                "companyStage": "string|null",
                "techStack": ["string"],
                "bantTimeline": "string|null",
                "budgetEvidence": "string|null",
                "fitNote": "string|null",
                "callBrief": "string",
                "background": {
                    "summary": "string|null",
                    "overview": "string|null",
                    "businessModel": "string|null",
                    "marketGrowth": "string|null",
                    "techTeam": "string|null",
                    "techLandscape": "string|null",
                    "painPoints": "string|null",
                    "roadmap": "string|null",
                },
            },
            indent=2,
        )

        response = await self.client.aio.models.generate_content(
            model=self.model_name,
            contents=f"{user_prompt}\n\nSchema hint:\n{schema_hint}",
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_schema=OpportunityAnalysisOutputProxy,
                temperature=0,
            )
        )
        
        if not response.text:
            raise ValueError("Empty response from Gemini")
            
        raw_output = json.loads(response.text)
        return raw_output
