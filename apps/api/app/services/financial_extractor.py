import json
import logging
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict

from app.infrastructure.settings import get_settings

logger = logging.getLogger("company_enrichment.services.financial_extractor")

class FinancialExtractionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")
    
    annualRevenueUsd: float | None = None
    totalFunding: float | None = None
    latestFundingRound: str | None = None
    latestFundingAmount: float | None = None
    lastRaisedAt: str | None = None


_SYSTEM_PROMPT = """You are a strict financial data extraction assistant.
Your task is to parse unstructured company text and extract exactly 5 financial fields into JSON.

RULES:
1. Extract any explicitly mentioned revenue or funding data. 
2. If the data is in USD, use it directly.
3. If the data is in VND (e.g., 'tỷ đồng', 'triệu đồng'), you MUST convert it to USD using an exchange rate of 1 USD = 25,000 VND. Example: 'Doanh thu 10.894 tỷ đồng' means 10,894,000,000,000 VND, which is 435760000 USD. Output 435760000.
4. If a specific field is not explicitly mentioned in the text, return null for that field.
5. Convert human-readable numbers like "$1.5M" or "2 billion" into raw numbers (e.g., 1500000, 2000000000).
6. The 'lastRaisedAt' field MUST be formatted as an ISO 8601 date (YYYY-MM-DD) if found, otherwise null.
7. Output strictly valid JSON matching the requested schema.
"""


async def extract_financial_data(crawled_text: str) -> dict[str, Any]:
    """Asynchronously extract financial data from raw text using an LLM.
    
    Args:
        crawled_text: A single string containing unstructured data (e.g., About Us, News, LinkedIn posts).
        
    Returns:
        A validated dictionary matching the FinancialExtractionSchema, with nulls for missing fields.
    """
    default_fallback = {
        "annualRevenueUsd": None,
        "totalFunding": None,
        "latestFundingRound": None,
        "latestFundingAmount": None,
        "lastRaisedAt": None,
    }

    if not crawled_text or not crawled_text.strip():
        return default_fallback

    settings = get_settings()
    if not settings.gemini_api_key:
        logger.warning("financial_extraction_failed: GEMINI_API_KEY not configured")
        return default_fallback

    client = genai.Client(api_key=settings.gemini_api_key)
    model_name = settings.gemini_model or "gemini-3.6-flash"

    try:
        response = await client.aio.models.generate_content(
            model=model_name,
            contents=f"Extract financial data from the following text:\n\n<raw_text>\n{crawled_text}\n</raw_text>",
            config=types.GenerateContentConfig(
                system_instruction=_SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_json_schema=FinancialExtractionSchema.model_json_schema(),
                temperature=0,
            ),
        )

        if not response.text:
            return default_fallback

        parsed = json.loads(response.text)
        
        # Validation: Ensure amounts are actually numbers before returning
        for key in ["annualRevenueUsd", "totalFunding", "latestFundingAmount"]:
            val = parsed.get(key)
            if val is not None and not isinstance(val, (int, float)):
                try:
                    parsed[key] = float(val)
                except (ValueError, TypeError):
                    parsed[key] = None
                    
        # Ensure we return exactly the 5 fields, no more, no less
        return {
            "annualRevenueUsd": parsed.get("annualRevenueUsd"),
            "totalFunding": parsed.get("totalFunding"),
            "latestFundingRound": parsed.get("latestFundingRound") if isinstance(parsed.get("latestFundingRound"), str) else None,
            "latestFundingAmount": parsed.get("latestFundingAmount"),
            "lastRaisedAt": parsed.get("lastRaisedAt") if isinstance(parsed.get("lastRaisedAt"), str) else None,
        }
        
    except Exception as e:
        logger.exception("financial_extraction_error", extra={"error": str(e)})
        return default_fallback
