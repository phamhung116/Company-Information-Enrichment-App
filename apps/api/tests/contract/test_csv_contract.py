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
