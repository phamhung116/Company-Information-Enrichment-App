import asyncio
import os
import sys

# Thêm thư mục gốc vào sys.path để có thể import app
sys.path.insert(
    0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "apps", "api"))
)

from dotenv import load_dotenv

load_dotenv(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env")))
os.environ["DATABASE_URL"] = (
    "postgresql+asyncpg://app:change-me-local-only@localhost:5432/company_enrichment"
)

from app.infrastructure.db import SessionFactory
from app.models.tables import SourceAttempt
from sqlalchemy import select


async def main():
    try:
        async with SessionFactory() as session:
            result = await session.execute(
                select(SourceAttempt)
                .order_by(SourceAttempt.started_at.desc())
                .limit(10)
            )
            attempts = result.scalars().all()
            for attempt in attempts:
                print(
                    f"Source: {attempt.source_type.name if attempt.source_type else attempt.source_type}"
                )
                print(f"Target: {attempt.request_target}")
                print(
                    f"Status: {attempt.status.name if attempt.status else attempt.status}"
                )
                if attempt.normalized_snapshot:
                    print(
                        f"Normalized Keys: {list(attempt.normalized_snapshot.keys())}"
                    )
                    for f in [
                        "annualRevenueUsd",
                        "totalFunding",
                        "latestFundingRound",
                        "latestFundingAmount",
                        "lastRaisedAt",
                    ]:
                        if f in attempt.normalized_snapshot:
                            print(f"  {f}: {attempt.normalized_snapshot[f]}")

                print("-" * 60)
    except Exception as e:
        print(f"Error: {e}")


if __name__ == "__main__":
    asyncio.run(main())
