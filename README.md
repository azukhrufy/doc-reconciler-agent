# doc-reconciler-agent

A small FastAPI service for validating structured invoice and medical-claim data. It parses incoming JSON against strict Pydantic schemas, normalizes common Indonesian currency formats, checks document-level reconciliation rules, and marks records that need manual review.

## What it does

- Supports invoices (`doc_type: "invoice"`) and medical claims (`doc_type: "medical_claim"`).
- Rejects unknown fields and invalid document types.
- Parses dates and common money representations such as `"1.000.000"`, `"1,000.00"`, and `"Rp 1.000.000"`.
- Checks invoice totals (`subtotal + tax`) and, when line items are present, checks their sum against the subtotal.
- Checks claim date order and that an approved amount does not exceed the claimed amount.
- Returns source provenance and flags reconciliation problems for human review.
- Publishes the generated JSON schema for clients.

The HTTP API validates structured JSON; it does not currently accept PDF/image uploads, run OCR, or provide an extraction endpoint. An internal text-extraction helper is present in `app/service.py`, but it is not wired to an HTTP route.

## Requirements

- Python 3.10 or newer
- pip

## Install

From the project directory:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

On Windows PowerShell, activate the environment with:

```powershell
.venv\Scripts\Activate.ps1
```

## Run the API

```bash
uvicorn app.main:app --reload
```

The service listens at `http://127.0.0.1:8000` by default. Interactive API documentation is available at `/docs`.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Liveness check |
| `GET` | `/schema` | Generated JSON schema for supported documents |
| `POST` | `/documents/validate` | Validate a JSON-encoded document payload |

### Validate a document

`raw_json` is a string containing the document JSON. The optional `source_file` and `page` fields are used to attach provenance.

```bash
curl -X POST http://127.0.0.1:8000/documents/validate \
  -H "Content-Type: application/json" \
  -d '{
    "source_file": "invoice-001.pdf",
    "page": 1,
    "raw_json": "{\"doc_type\":\"invoice\",\"vendor_name\":\"Example Clinic\",\"invoice_number\":\"INV-001\",\"issue_date\":\"2026-12-01\",\"subtotal\":\"100.000\",\"tax\":\"11.000\",\"total\":\"111.000\"}"
  }'
```

Responses have a `status`, `document`, `errors`, and `provenance`:

- `valid`: the payload matches its schema and reconciliation checks pass.
- `needs_review`: the payload matches its schema but one or more business checks flagged it.
- `schema_error`: the payload is malformed or fails schema validation; `document` is `null`.

## Document shapes

### Invoice

Required fields: `doc_type`, `vendor_name`, `invoice_number`, `issue_date`, `subtotal`, and `total`. `tax` defaults to `0`, `currency` defaults to `IDR`, and `items` defaults to an empty list.

Each optional line item has a required `description`, `unit_price`, and `amount`; `quantity` defaults to `1`. Amounts may be supplied as numbers or common formatted strings.

### Medical claim

Required fields: `doc_type`, `claim_id`, `patient_ref`, `admission_date`, `discharge_date`, and `claimed_amount`. `approved_amount` is optional. `patient_ref` is intended to be a pseudonymized or anonymized identifier.

Both document types may include `currency`, `provenance`, `issues`, and `needs_review`. Unknown fields are rejected. See `/schema` or `app/schemas.py` for the complete field constraints.

## Configuration

`app/config.py` defines optional settings for the internal text-extraction helper. It reads these environment variables (or values from a local `.env` file):

| Variable | Required by settings | Description |
| --- | --- | --- |
| `LLM_BASE_URL` | Yes | Base URL for an OpenAI-compatible chat-completions service |
| `LLM_API_KEY` | Yes | API key for that service |
| `LLM_MODEL` | Yes | Model identifier |
| `APP_ENV` | No | `dev`, `test`, or `prod`; defaults to `dev` |
| `REQUEST_TIMEOUT_S` | No | Request timeout in seconds; defaults to `30` |
| `MAX_RETRIES` | No | Retry count; defaults to `2` |

These settings are not required to run the current validation API. Keep credentials in an untracked `.env` file and never commit secrets.

## Tests

```bash
pytest
```

The fixtures under `samples/fixtures/` cover valid invoices and claims, reconciliation mismatches, invalid claim dates, and an unsupported document type.

## Project layout

```text
app/
  config.py       Environment-backed AI settings
  main.py         FastAPI application and HTTP routes
  schemas.py      Document models, normalization, and reconciliation rules
  service.py      Validation and internal extraction helpers
samples/
  fixtures/       Example valid and invalid document payloads
tests/
  test_schemas.py Schema and reconciliation tests
pyproject.toml    Package metadata, dependencies, and test configuration
```