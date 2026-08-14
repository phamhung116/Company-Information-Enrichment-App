import re
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import AppProblem
from app.companies.identity import find_duplicate
from app.imports.parser import ParsedRow, parse_csv
from app.imports.schemas import ImportPreviewResponse, ImportRowResponse
from app.models.enums import DataOrigin, EnrichmentStatus, ImportRowClassification, ImportStatus
from app.models.tables import Company, Contact, FieldProvenance, Import, ImportRow, Signal

FIELD_TO_COLUMN = {
    "name": "name",
    "website": "website",
    "linkedin": "linkedin",
    "facebook": "facebook",
    "twitter": "twitter",
    "street": "street",
    "city": "city",
    "state": "state",
    "country": "country",
    "postcode": "postcode",
    "employeeCount": "employee_count",
    "industry": "industry",
    "foundedYear": "founded_year",
    "companyPhone": "company_phone",
    "keywords": "keywords",
    "technologies": "technologies",
    "sicCodes": "sic_codes",
    "naicsCodes": "naics_codes",
    "retailLocations": "retail_locations",
    "annualRevenueUsd": "annual_revenue_usd",
    "totalFunding": "total_funding",
    "latestFundingRound": "latest_funding_round",
    "latestFundingAmount": "latest_funding_amount",
    "lastRaisedAt": "last_raised_at",
    "parentCompanyName": "parent_company_name",
    "fitScore": "fit_score",
    "companyStage": "company_stage",
    "budgetSignal": "budget_signal",
    "potentialFit": "potential_fit",
    "techStack": "tech_stack",
    "manuallyEdited": "manually_edited",
    "bgSummary": "bg_summary",
    "bgOverview": "bg_overview",
    "bgBusinessModel": "bg_business_model",
    "bgMarketGrowth": "bg_market_growth",
    "bgTechTeam": "bg_tech_team",
    "bgTechLandscape": "bg_tech_landscape",
    "bgPainPoints": "bg_pain_points",
    "bgRoadmap": "bg_roadmap",
    "bantTimeline": "bant_timeline",
    "budgetEvidence": "budget_evidence",
    "fitNote": "fit_note",
    "bgCallBrief": "bg_call_brief",
}


def _existing_duplicate_message(matched_by: str) -> str:
    labels = {
        "websiteDomain": "tên miền website",
        "linkedinUrl": "URL LinkedIn",
        "companyName": "tên công ty",
    }
    return f"Trùng với công ty đã tồn tại theo {labels.get(matched_by, matched_by)} đã chuẩn hóa."


def _duplicate_in_preview(row: ParsedRow, seen: dict[str, dict[str, int]]) -> str | None:
    checks = (
        ("website", row.normalized_website_domain, "tên miền website"),
        ("linkedin", row.normalized_linkedin_url, "URL LinkedIn"),
        ("name", row.normalized_name, "tên công ty"),
    )
    for kind, value, label in checks:
        if value and value in seen[kind]:
            return f"Trùng với dòng {seen[kind][value]} theo {label} đã chuẩn hóa."
    return None


def _remember_preview_identity(row: ParsedRow, seen: dict[str, dict[str, int]]) -> None:
    for kind, value in (
        ("website", row.normalized_website_domain),
        ("linkedin", row.normalized_linkedin_url),
        ("name", row.normalized_name),
    ):
        if value:
            seen[kind][value] = row.row_number


async def create_preview(
    session: AsyncSession, *, content: bytes, filename: str, user_id: uuid.UUID
) -> Import:
    parsed = parse_csv(content)
    import_record = Import(
        created_by_user_id=user_id,
        status=ImportStatus.PREVIEWED,
        original_filename=filename[:500] or "upload.csv",
        header_map=parsed.header_map,
    )
    session.add(import_record)
    await session.flush()

    seen: dict[str, dict[str, int]] = {"website": {}, "linkedin": {}, "name": {}}
    for parsed_row in parsed.rows:
        existing_company_id = None
        if parsed_row.classification == ImportRowClassification.VALID:
            duplicate = await find_duplicate(
                session,
                normalized_website_domain=parsed_row.normalized_website_domain,
                normalized_linkedin_url=parsed_row.normalized_linkedin_url,
                normalized_name=parsed_row.normalized_name or "",
            )
            in_file_reason = _duplicate_in_preview(parsed_row, seen)
            if duplicate:
                parsed_row.classification = ImportRowClassification.DUPLICATE
                parsed_row.reason_code = "DUPLICATE_COMPANY"
                parsed_row.reason_detail = _existing_duplicate_message(duplicate.matched_by)
                existing_company_id = duplicate.company_id
            elif in_file_reason:
                parsed_row.classification = ImportRowClassification.DUPLICATE
                parsed_row.reason_code = "DUPLICATE_PREVIEW_ROW"
                parsed_row.reason_detail = in_file_reason
            else:
                _remember_preview_identity(parsed_row, seen)

        session.add(
            ImportRow(
                import_id=import_record.id,
                row_number=parsed_row.row_number,
                classification=parsed_row.classification,
                raw_values=parsed_row.raw_values,
                canonical_values=parsed_row.canonical_values,
                additional_fields=parsed_row.additional_fields,
                reason_code=parsed_row.reason_code,
                reason_detail=parsed_row.reason_detail,
                existing_company_id=existing_company_id,
            )
        )
    await session.flush()
    return import_record


def _company_values(row: ImportRow) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for field, column in FIELD_TO_COLUMN.items():
        value = row.canonical_values.get(field)
        if value is None:
            continue
        if field == "lastRaisedAt":
            value = date.fromisoformat(value)
        if field in {"name", "website", "linkedin"} and isinstance(value, str):
            value = value.strip()
        values[column] = value
    return values


def _split_lines(value: Any) -> list[str]:
    if not value:
        return []
    return [line.strip() for line in re.split(r"[\r\n]+", str(value)) if line.strip()]


def _add_import_relationships(session: AsyncSession, company: Company, row: ImportRow) -> None:
    for source_line in _split_lines(row.canonical_values.get("sourceUrls")):
        source_url = re.split(r"\s+[—–-]\s+", source_line, maxsplit=1)[0].strip()
        session.add(
            FieldProvenance(
                company_id=company.id,
                field_name="sourceUrls",
                origin=DataOrigin.IMPORTED,
                import_row_id=row.id,
                source_url=source_url,
            )
        )
    for person_line in _split_lines(row.canonical_values.get("people")):
        parts = [part.strip() for part in person_line.split("|")]
        if parts and parts[0]:
            session.add(
                Contact(
                    company_id=company.id,
                    name=parts[0],
                    title=parts[1] if len(parts) > 1 and parts[1] else None,
                    linkedin_url=parts[2] if len(parts) > 2 and parts[2] else None,
                    is_email_predicted=False,
                )
            )
    for signal_line in _split_lines(row.canonical_values.get("signals")):
        session.add(Signal(company_id=company.id, signal_type="IMPORTED", content=signal_line))


async def confirm_import(
    session: AsyncSession,
    import_id: uuid.UUID,
    *,
    selected_row_numbers: list[int],
) -> Import:
    import_record = await session.scalar(
        select(Import).where(Import.id == import_id).with_for_update()
    )
    if import_record is None:
        raise AppProblem(404, "IMPORT_NOT_FOUND", "Không tìm thấy", "Không tìm thấy lần import.")
    if import_record.status != ImportStatus.PREVIEWED:
        raise AppProblem(
            409,
            "IMPORT_NOT_PREVIEWED",
            "Xung đột trạng thái",
            "Chỉ có thể xác nhận một lần import đang ở trạng thái xem trước.",
        )

    rows = (
        await session.scalars(
            select(ImportRow)
            .where(ImportRow.import_id == import_id)
            .order_by(ImportRow.row_number)
            .with_for_update()
        )
    ).all()
    selected = set(selected_row_numbers)
    valid_row_numbers = {
        row.row_number
        for row in rows
        if row.classification == ImportRowClassification.VALID
    }
    unavailable = sorted(selected - valid_row_numbers)
    if unavailable:
        raise AppProblem(
            422,
            "IMPORT_ROWS_NOT_SELECTABLE",
            "Dòng import không hợp lệ",
            "Chỉ được chọn các dòng đang có trạng thái hợp lệ.",
            {
                "errors": [
                    {
                        "path": "selectedRowNumbers",
                        "message": (
                            "Không thể chọn các dòng: "
                            f"{', '.join(map(str, unavailable))}."
                        ),
                    }
                ]
            },
        )
    for row in rows:
        if row.classification != ImportRowClassification.VALID:
            continue
        if row.row_number not in selected:
            continue
        canonical = row.canonical_values
        normalized_name = canonical["name"].strip()
        from app.companies.identity import (
            normalize_company_name,
            normalize_linkedin_url,
            normalize_website_domain,
        )

        normalized_name = normalize_company_name(normalized_name)
        normalized_website = normalize_website_domain(canonical.get("website"))
        normalized_linkedin = normalize_linkedin_url(canonical.get("linkedin"))
        duplicate = await find_duplicate(
            session,
            normalized_website_domain=normalized_website,
            normalized_linkedin_url=normalized_linkedin,
            normalized_name=normalized_name,
        )
        if duplicate:
            row.classification = ImportRowClassification.DUPLICATE
            row.reason_code = "DUPLICATE_AT_CONFIRMATION"
            row.reason_detail = _existing_duplicate_message(duplicate.matched_by)
            row.existing_company_id = duplicate.company_id
            continue

        company = Company(
            **_company_values(row),
            normalized_name=normalized_name,
            normalized_website_domain=normalized_website,
            normalized_linkedin_url=normalized_linkedin,
            enrichment_status=EnrichmentStatus.PENDING,
            enriched_at=None,
            additional_fields=row.additional_fields,
            budget_signal_origin=(
                DataOrigin.IMPORTED if canonical.get("budgetSignal") is not None else None
            ),
        )
        try:
            async with session.begin_nested():
                session.add(company)
                await session.flush()
                row.created_company_id = company.id
                _add_import_relationships(session, company, row)
                for field_name, value in canonical.items():
                    if value is not None and field_name not in {
                        "sourceUrls",
                        "people",
                        "signals",
                        "enrichmentStatus",
                        "enrichedAt",
                    }:
                        session.add(
                            FieldProvenance(
                                company_id=company.id,
                                field_name=field_name,
                                origin=DataOrigin.IMPORTED,
                                import_row_id=row.id,
                            )
                        )
                await session.flush()
        except IntegrityError:
            duplicate = await find_duplicate(
                session,
                normalized_website_domain=normalized_website,
                normalized_linkedin_url=normalized_linkedin,
                normalized_name=normalized_name,
            )
            if duplicate is None:
                raise
            row.created_company_id = None
            row.classification = ImportRowClassification.DUPLICATE
            row.reason_code = "DUPLICATE_AT_CONFIRMATION"
            row.reason_detail = _existing_duplicate_message(duplicate.matched_by)
            row.existing_company_id = duplicate.company_id

    import_record.status = ImportStatus.CONFIRMED
    import_record.confirmed_at = datetime.now(UTC)
    await session.flush()
    return import_record


async def cancel_import(session: AsyncSession, import_id: uuid.UUID) -> None:
    import_record = await session.scalar(
        select(Import).where(Import.id == import_id).with_for_update()
    )
    if import_record is None:
        raise AppProblem(404, "IMPORT_NOT_FOUND", "Không tìm thấy", "Không tìm thấy lần import.")
    if import_record.status != ImportStatus.PREVIEWED:
        raise AppProblem(
            409,
            "IMPORT_NOT_PREVIEWED",
            "Xung đột trạng thái",
            "Chỉ có thể hủy một lần import đang ở trạng thái xem trước.",
        )
    import_record.status = ImportStatus.CANCELLED
    await session.flush()


async def get_import_report(session: AsyncSession, import_id: uuid.UUID) -> ImportPreviewResponse:
    import_record = await session.get(Import, import_id)
    if import_record is None:
        raise AppProblem(404, "IMPORT_NOT_FOUND", "Không tìm thấy", "Không tìm thấy lần import.")
    rows = (
        await session.scalars(
            select(ImportRow).where(ImportRow.import_id == import_id).order_by(ImportRow.row_number)
        )
    ).all()
    counts = {classification: 0 for classification in ImportRowClassification}
    imported_count = 0
    responses = []
    for row in rows:
        counts[row.classification] += 1
        imported_count += int(row.created_company_id is not None)
        messages = [row.reason_detail] if row.reason_detail else []
        responses.append(
            ImportRowResponse(
                row_number=row.row_number,
                classification=row.classification,
                values=row.raw_values,
                messages=messages,
                existing_company_id=row.existing_company_id,
            )
        )
    return ImportPreviewResponse(
        id=import_record.id,
        status=import_record.status,
        valid_count=counts[ImportRowClassification.VALID],
        invalid_count=counts[ImportRowClassification.INVALID],
        duplicate_count=counts[ImportRowClassification.DUPLICATE],
        imported_count=imported_count,
        rows=responses,
    )
