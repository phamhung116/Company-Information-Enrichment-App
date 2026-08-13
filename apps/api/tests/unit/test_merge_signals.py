import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.enrichment.merge import _insert_contacts_and_signals
from app.models.enums import SourceType


@pytest.mark.asyncio
async def test_insert_contacts_and_signals_expands_signal_content() -> None:
    company_id = uuid.uuid4()
    attempt = SimpleNamespace(
        id=uuid.uuid4(),
        source_type=SourceType.CAREERS,
        normalized_snapshot={
            "signals": [
                {
                    "type": "HIRING",
                    "summary": "Hiring-related content detected.",
                    "source_url": "https://example.com/careers",
                    "verification_state": "VERIFIED",
                }
            ]
        },
        request_target="https://example.com/",
    )

    session = AsyncMock()
    session.execute = AsyncMock()
    session.add = MagicMock()

    await _insert_contacts_and_signals(
        session,
        company_id=company_id,
        completed_attempts=[attempt],
    )

    assert session.add.call_count == 1
    assert session.execute.await_count == 2
    signal_call = session.add.call_args.args[0]
    assert "hiring signal" in signal_call.content.lower()
    assert "Hiring-related content detected." in signal_call.content
    assert signal_call.signal_type == "HIRING"
    assert signal_call.verification_state == "VERIFIED"
    assert signal_call.source_url == "https://example.com/careers"
