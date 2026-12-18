from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel, Field

from app.schemas import Provenance, export_document_schema
from app.service import ValidationResult, validate_document_payload

app = FastAPI(title="doc-reconciler-agent", version="0.1.0")


class ValidateRequest(BaseModel):
    raw_json: str = Field(min_length=1)
    source_file: str = "inline_input"
    page: int = Field(default=1, ge=1)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/schema")
def get_schema() -> dict:
    return export_document_schema()


@app.post("/documents/validate")
def validate_document(req: ValidateRequest) -> dict:
    prov = [Provenance(source_file=req.source_file, page=req.page)]
    result: ValidationResult = validate_document_payload(req.raw_json, provenance=prov)
    return {
        "status": result.status,
        "document": result.document.model_dump() if result.document else None,
        "errors": result.errors,
        "provenance": [p.model_dump() for p in result.provenance],
    }
