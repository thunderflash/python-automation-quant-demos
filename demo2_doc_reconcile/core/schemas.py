from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class DocumentType(str, Enum):
    INVOICE = "INVOICE"
    BILL_OF_LADING = "BILL_OF_LADING"
    STATEMENT = "STATEMENT"


class ReconciliationStatus(str, Enum):
    MATCHED = "MATCHED"
    AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
    CHECKSUM_ERROR = "CHECKSUM_ERROR"
    MISSING_IN_ERP = "MISSING_IN_ERP"
    DUPLICATE_SUBMISSION = "DUPLICATE_SUBMISSION"


class LineItem(BaseModel):
    line_no: int
    sku: str = ""
    description: str
    quantity: float = Field(ge=0)
    unit_price: float = Field(ge=0)
    line_total: float = Field(ge=0)
    expected_total: float = 0.0
    checksum_valid: bool = True
    checksum_delta: float = 0.0


class ParsedDocument(BaseModel):
    filename: str
    file_hash: str
    doc_type: DocumentType = DocumentType.INVOICE
    vendor_name: str = "Unknown Vendor"
    invoice_number: str = ""
    po_number: str = ""
    invoice_date: str = ""
    currency: str = "USD"
    subtotal: float = 0.0
    tax: float = 0.0
    total_amount: float = 0.0
    page_count: int = 1
    extraction_confidence: float = 0.0
    line_items: List[LineItem] = Field(default_factory=list)
    raw_text_preview: str = ""


class ReconciliationRecord(BaseModel):
    filename: str
    file_hash: str
    doc_type: DocumentType
    vendor_name: str
    invoice_number: str
    po_number: str
    invoice_date: str
    pdf_subtotal: float
    pdf_tax: float
    pdf_total: float
    erp_total: Optional[float] = None
    erp_vendor: Optional[str] = None
    variance: float = 0.0
    variance_pct: float = 0.0
    checksum_passed: bool = True
    checksum_issues_count: int = 0
    extraction_confidence: float = 0.0
    status: ReconciliationStatus
    requires_human_review: bool = False
    notes: str = ""


class AuditEvent(BaseModel):
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"))
    event_type: str
    filename: str
    file_hash: str
    invoice_number: str
    status: str
    details: str
