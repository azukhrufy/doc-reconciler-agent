from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx
from pydantic import ValidationError

from app.config import AISettings, get_settings
from app.schemas import DocumentAdapter, DocumentUnion, Provenance

ValidationStatus = Literal["valid", "needs_review", "schema_error"]


@dataclass
class ValidationResult:
    status: ValidationStatus
    document: DocumentUnion | None = None
    errors: list[str] = field(default_factory=list)
    provenance: list[Provenance] = field(default_factory=list)


def validate_document_payload(
    raw_json: str,
    provenance: list[Provenance] | None = None,
) -> ValidationResult:
    prov = provenance or []
    try:
        doc = DocumentAdapter.validate_json(raw_json)
    except ValidationError as exc:
        formatted_errors = [
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
            for err in exc.errors()
        ]
        return ValidationResult(
            status="schema_error",
            document=None,
            errors=formatted_errors,
            provenance=prov,
        )

    if prov and not doc.provenance:
        doc.provenance = prov

    status: ValidationStatus = "needs_review" if doc.needs_review else "valid"
    return ValidationResult(
        status=status,
        document=doc,
        errors=list(doc.issues),
        provenance=doc.provenance or prov,
    )


def build_extraction_messages(text: str, source_file: str, page: int = 1) -> list[dict[str, str]]:
    schema_json = json.dumps(DocumentAdapter.json_schema(), ensure_ascii=False)
    system_prompt = (
        "You are a document extraction engine. Output ONLY valid JSON matching the schema. "
        "Set doc_type to 'invoice' or 'medical_claim'. Keep currency as ISO 3-letter code when clear. "
        f"Schema:\n{schema_json}"
    )
    user_prompt = (
        f"Source: {source_file} (page {page})\n"
        f"Document text:\n{text}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def extract_document_from_text(
    text: str,
    source_file: str,
    page: int = 1,
    settings: AISettings | None = None,
) -> ValidationResult:
    cfg = settings or get_settings()
    prov = [Provenance(source_file=source_file, page=page, snippet=text[:400])]

    url = f"{cfg.base_url_str}/chat/completions"
    print(url)
    headers = {
        "Authorization": f"Bearer {cfg.llm_api_key.get_secret_value()}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": cfg.llm_model,
        "temperature": 0,
        "messages": build_extraction_messages(text=text, source_file=source_file, page=page),
    }

    last_error: str = ""
    attempts = cfg.max_retries + 1

    for _ in range(attempts):
        try:
            with httpx.Client(timeout=cfg.request_timeout_s) as client:
                resp = client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                body = resp.json()

            content = body["choices"][0]["message"]["content"]
            cleaned = _strip_markdown_fences(content)
            result = validate_document_payload(cleaned, provenance=prov)
            if result.status != "schema_error":
                return result
            last_error = "; ".join(result.errors)
        except (httpx.HTTPError, KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            last_error = f"transport_or_parse_error: {exc}"

    return ValidationResult(
        status="schema_error",
        document=None,
        errors=[last_error or "extraction_failed"],
        provenance=prov,
    )


def _strip_markdown_fences(content: str) -> str:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text
