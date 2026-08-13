import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.infrastructure.settings import get_settings

logger = logging.getLogger("company_enrichment.services.financial_extractor")


@dataclass(frozen=True)
class FinancialExtractionResult:
    annual_revenue_usd: Decimal | None
    total_funding: Decimal | None
    latest_funding_round: str | None
    latest_funding_amount: Decimal | None
    last_raised_at: date | None


class FinancialExtractionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    annualRevenueUsd: float | None = Field(default=None, ge=0)
    totalFunding: float | None = Field(default=None, ge=0)
    latestFundingRound: str | None = None
    latestFundingAmount: float | None = Field(default=None, ge=0)
    lastRaisedAt: str | None = None

    @field_validator("lastRaisedAt")
    @classmethod
    def validate_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        date.fromisoformat(value[:10])
        return value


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


def _cast_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value
    try:
        candidate = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if candidate < 0:
        return None
    return candidate


def _cast_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def normalize_financial_extraction(payload: dict[str, Any]) -> FinancialExtractionResult | None:
    """Validate and cast extractor output into canonical Python types."""
    try:
        validated = FinancialExtractionSchema.model_validate(payload)
    except ValidationError:
        return None

    return FinancialExtractionResult(
        annual_revenue_usd=_cast_decimal(validated.annualRevenueUsd),
        total_funding=_cast_decimal(validated.totalFunding),
        latest_funding_round=validated.latestFundingRound.strip() if validated.latestFundingRound else None,
        latest_funding_amount=_cast_decimal(validated.latestFundingAmount),
        last_raised_at=_cast_date(validated.lastRaisedAt),
    )


def _default_result() -> FinancialExtractionResult:
    return FinancialExtractionResult(
        annual_revenue_usd=None,
        total_funding=None,
        latest_funding_round=None,
        latest_funding_amount=None,
        last_raised_at=None,
    )


async def extract_financial_data(crawled_text: str) -> FinancialExtractionResult:
    """Asynchronously extract financial data from raw text using an LLM.
    
    Args:
        crawled_text: A single string containing unstructured data (e.g., About Us, News, LinkedIn posts).
        
    Returns:
        A validated dictionary matching the FinancialExtractionSchema, with nulls for missing fields.
    """
    if not crawled_text or not crawled_text.strip():
        return _default_result()

    settings = get_settings()
    if not settings.gemini_api_key:
        logger.warning("financial_extraction_failed: GEMINI_API_KEY not configured")
        return _default_result()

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
            return _default_result()

        parsed = response.parsed
        if isinstance(parsed, dict):
            normalized = normalize_financial_extraction(parsed)
            return normalized or _default_result()

        return _default_result()
    except Exception as e:
        logger.exception("financial_extraction_error", extra={"error": str(e)})
        return _default_result()
