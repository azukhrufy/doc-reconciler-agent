from datetime import date
from typing import Annotated, Any, Literal, Union

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)


def _parse_money(value: Any) -> Any:
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return value

    cleaned = value.strip()
    if not cleaned or cleaned.upper() in {"N/A", "NA", "-", "NULL"}:
        return None

    for token in ("IDR", "RP", "USD", "$", " "):
        cleaned = cleaned.replace(token, "").replace(token.lower(), "")

    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "." in cleaned:
        parts = cleaned.split(".")
        # Format ribuan seperti 1.000.000 atau 110.000 (bukan desimal 12.5)
        if all(len(p) == 3 for p in parts[1:]):
            cleaned = "".join(parts)
    elif "," in cleaned:
        parts = cleaned.split(",")
        if len(parts[-1]) == 2:
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = "".join(parts)

    try:
        return float(cleaned)
    except ValueError:
        return value


MoneyAmount = Annotated[float, BeforeValidator(_parse_money)]
OptionalMoneyAmount = Annotated[float | None, BeforeValidator(_parse_money)]

class Provenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_file: str = Field(min_length=1)
    page: int = Field(default=1, ge=1)
    snippet: str = Field(default="", max_length=500)


class LineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1)
    quantity: MoneyAmount = Field(default=1.0, gt=0)
    unit_price: MoneyAmount = Field(ge=0)
    amount: MoneyAmount = Field(ge=0)

    _clean_qty = field_validator("quantity", mode="before")(_parse_money)
    _clean_unit_price = field_validator("unit_price", mode="before")(_parse_money)
    _clean_amount = field_validator("amount", mode="before")(_parse_money)


class BaseDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str = Field(default="IDR", min_length=3, max_length=3)
    provenance: list[Provenance] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    needs_review: bool = False

    @field_validator("currency", mode="before")
    @classmethod
    def normalize_currency(cls, value: Any) -> Any:
        if isinstance(value, str):
            v = value.strip().upper()
            mapping = {"RP": "IDR", "RUPIAH": "IDR", "$": "USD"}
            return mapping.get(v, v)
        return value


class InvoiceDoc(BaseDocument):
    doc_type: Literal["invoice"] = "invoice"
    vendor_name: str = Field(min_length=1)
    invoice_number: str = Field(min_length=1)
    issue_date: date
    subtotal: float = Field(ge=0)
    tax: float = Field(default=0.0, ge=0)
    total: float = Field(ge=0)
    items: list[LineItem] = Field(default_factory=list)

    _clean_subtotal = field_validator("subtotal", mode="before")(_parse_money)
    _clean_tax = field_validator("tax", mode="before")(_parse_money)
    _clean_total = field_validator("total", mode="before")(_parse_money)

    @model_validator(mode="after")
    def reconcile_totals(self) -> "InvoiceDoc":
        expected_total = round(self.subtotal + self.tax, 2)
        if round(self.total, 2) != expected_total:
            self.issues.append(
                f"total_mismatch: subtotal({self.subtotal}) + tax({self.tax}) != total({self.total})"
            )
            self.needs_review = True

        if self.items:
            items_sum = round(sum(item.amount for item in self.items), 2)
            if items_sum != round(self.subtotal, 2):
                self.issues.append(
                    f"items_subtotal_mismatch: sum(items)={items_sum} != subtotal({self.subtotal})"
                )
                self.needs_review = True
        return self


class ClaimDoc(BaseDocument):
    doc_type: Literal["medical_claim"] = "medical_claim"
    claim_id: str = Field(min_length=1)
    patient_ref: str = Field(min_length=1, description="Pseudonymized/anonymized ID")
    admission_date: date
    discharge_date: date
    claimed_amount: float = Field(ge=0)
    approved_amount: float | None = Field(default=None, ge=0)

    _clean_claimed = field_validator("claimed_amount", mode="before")(_parse_money)
    _clean_approved = field_validator("approved_amount", mode="before")(_parse_money)

    @model_validator(mode="after")
    def validate_claim_rules(self) -> "ClaimDoc":
        if self.discharge_date < self.admission_date:
            self.issues.append("invalid_date_range: discharge_date < admission_date")
            self.needs_review = True

        if self.approved_amount is not None and self.approved_amount > self.claimed_amount:
            self.issues.append("approved_exceeds_claimed")
            self.needs_review = True
        return self


DocumentUnion = Annotated[
    Union[InvoiceDoc, ClaimDoc],
    Field(discriminator="doc_type"),
]

DocumentAdapter = TypeAdapter(DocumentUnion)


def export_document_schema() -> dict[str, Any]:
    return DocumentAdapter.json_schema()
