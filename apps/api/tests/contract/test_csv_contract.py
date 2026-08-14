from app.api.errors import AppProblem
from app.imports.parser import parse_csv
from app.models.enums import ImportRowClassification


def test_known_unknown_and_apollo_fields_round_trip() -> None:
    parsed = parse_csv(
        b"name,website,linkedin,apolloLists;,futureColumn,shortDescription\r\n"
        b"Acme,https://acme.example,,List A,future value,A short description\r\n"
    )
    row = parsed.rows[0]
    assert row.classification == ImportRowClassification.VALID
    assert row.additional_fields == {
        "apolloLists": "List A",
        "futureColumn": "future value",
        "shortDescription": "A short description",
    }
    assert "apolloLists;" not in row.additional_fields


def test_no_additional_headers_produces_empty_object() -> None:
    row = parse_csv(b"name,website,linkedin\r\nAcme,,\r\n").rows[0]
    assert row.additional_fields == {}


def test_invalid_imported_budget_is_reported_per_row() -> None:
    row = parse_csv(
        b"name,website,linkedin,budgetSignal\r\nAcme,https://acme.example,,NOPE\r\n"
    ).rows[0]
    assert row.classification == ImportRowClassification.INVALID
    assert row.reason_code == "ROW_VALIDATION_FAILED"


def test_blank_name_is_invalid_but_remains_in_preview() -> None:
    row = parse_csv(b"name,website,linkedin\r\n,https://acme.example,\r\n").rows[0]
    assert row.row_number == 2
    assert row.classification == ImportRowClassification.INVALID


def test_common_header_aliases_and_semicolon_delimiter_are_supported() -> None:
    parsed = parse_csv(
        b"Company Name;Website URL;LinkedIn Company URL;Future Field\r\n"
        b"Acme;https://acme.example;https://linkedin.com/company/acme;kept\r\n"
    )

    assert parsed.header_map == {
        "Company Name": "name",
        "Website URL": "website",
        "LinkedIn Company URL": "linkedin",
        "Future Field": "Future Field",
    }
    row = parsed.rows[0]
    assert row.classification == ImportRowClassification.VALID
    assert row.canonical_values["name"] == "Acme"
    assert row.additional_fields == {"Future Field": "kept"}


def test_canonical_headers_are_case_and_separator_insensitive() -> None:
    row = parse_csv(
        b"NAME|Company Website|LinkedIn_URL\r\n"
        b"Acme|https://acme.example|https://linkedin.com/company/acme\r\n"
    ).rows[0]

    assert row.classification == ImportRowClassification.VALID
    assert row.canonical_values["website"] == "https://acme.example"


def test_invalid_urls_are_reported_per_row_in_vietnamese() -> None:
    row = parse_csv(
        b"name,website,linkedin\r\n"
        b"Acme,https://localhost,https://linkedin.com/in/someone\r\n"
    ).rows[0]

    assert row.classification == ImportRowClassification.INVALID
    assert row.reason_code == "ROW_VALIDATION_FAILED"
    assert row.reason_detail is not None
    assert "công khai" in row.reason_detail


def test_regional_linkedin_company_url_is_invalid_for_csv() -> None:
    row = parse_csv(
        b"name,website,linkedin\r\n"
        b"VNG,https://vng.com.vn,https://vn.linkedin.com/company/vng-group\r\n"
    ).rows[0]
    assert row.classification == ImportRowClassification.INVALID
    assert row.reason_detail is not None
    assert "www.linkedin.com" in row.reason_detail


def test_non_company_linkedin_url_is_reported_in_vietnamese() -> None:
    row = parse_csv(
        b"name,website,linkedin\r\n"
        b"Acme,,https://linkedin.com/in/someone\r\n"
    ).rows[0]

    assert row.classification == ImportRowClassification.INVALID
    assert row.reason_detail is not None
    assert "trang công ty" in row.reason_detail


def test_file_level_csv_errors_are_vietnamese() -> None:
    try:
        parse_csv(b"name\r\nAcme\r\n")
    except AppProblem as exc:
        assert exc.title == "File CSV không hợp lệ"
        assert "Thiếu các cột bắt buộc" in exc.detail
    else:
        raise AssertionError("Expected a missing-header problem")
