import json

from app.schemas import Provenance
from pathlib import Path
from app.service import validate_document_payload

FIXTURES_DIR = Path("samples/fixtures")


def test_fixtures_expected_statuses():
    expected = {
        "invoice_valid.json": "valid",
        "invoice_mismatch_total.json": "needs_review",
        "invoice_mismatch_items.json": "needs_review",
        "claim_valid.json": "valid",
        "claim_invalid_dates.json": "needs_review",
        "invalid_doc_type.json": "schema_error",
    }
    for filename, exp_status in expected.items():
        raw = (FIXTURES_DIR / filename).read_text(encoding="utf-8")
        result = validate_document_payload(raw)
        assert result.status == exp_status, f"{filename}: got {result.status}, errors={result.errors}"


def test_invoice_valid():
    payload = json.dumps(
        {
            "doc_type": "invoice",
            "vendor_name": "PT Lab Sehat",
            "invoice_number": "INV-2026-001",
            "issue_date": "2026-12-01",
            "currency": "IDR",
            "subtotal": "500.000",
            "tax": "55.000",
            "total": "555.000",
        }
    )
    prov = [Provenance(source_file="inv_01.pdf", page=1, snippet="INV-2026-001")]

    result = validate_document_payload(payload, provenance=prov)

    assert result.status == "valid"
    assert result.document is not None
    assert result.document.doc_type == "invoice"
    assert result.document.needs_review is False
    assert result.provenance[0].source_file == "inv_01.pdf"


def test_invoice_reconciliation_mismatch_needs_review():
    payload = json.dumps(
        {
            "doc_type": "invoice",
            "vendor_name": "Klinik Sehat",
            "invoice_number": "INV-101",
            "issue_date": "2026-12-01",
            "currency": "Rp",
            "subtotal": "1.000.000",
            "tax": "110.000",
            "total": "1.100.000",
        }
    )

    result = validate_document_payload(payload)

    assert result.status == "needs_review"
    assert result.document is not None
    assert result.document.needs_review is True
    assert any("total_mismatch" in err for err in result.errors)


def test_claim_invalid_date_range_needs_review():
    payload = json.dumps(
        {
            "doc_type": "medical_claim",
            "claim_id": "CLM-99",
            "patient_ref": "PAT-ANON-01",
            "admission_date": "2026-12-10",
            "discharge_date": "2026-12-08",
            "claimed_amount": "2.500.000",
        }
    )

    result = validate_document_payload(payload)

    assert result.status == "needs_review"
    assert result.document is not None
    assert result.document.doc_type == "medical_claim"
    assert "invalid_date_range: discharge_date < admission_date" in result.errors


def test_schema_error_on_unknown_doc_type():
    payload = json.dumps({"doc_type": "receipt", "vendor_name": "Toko A"})

    result = validate_document_payload(payload)

    assert result.status == "schema_error"
    assert result.document is None
    assert len(result.errors) > 0
