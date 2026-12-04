from __future__ import annotations

import hashlib
import io
import re
from typing import List, Optional, Tuple

import pdfplumber

from .schemas import DocumentType, LineItem, ParsedDocument


def _clean_money(val: str) -> Optional[float]:
    if not val:
        return None
    cleaned = re.sub(r"[^\d.\-]", "", val.replace(",", ""))
    if not cleaned or cleaned in {".", "-", "-."}:
        return None
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return None


def _detect_doc_type(text: str, filename: str) -> DocumentType:
    upper = (text + " " + filename).upper()
    if "BILL OF LADING" in upper or "BOL-" in upper or "FREIGHT" in upper and "VESSEL" in upper:
        return DocumentType.BILL_OF_LADING
    if "STATEMENT" in upper and "INVOICE" not in upper:
        return DocumentType.STATEMENT
    return DocumentType.INVOICE


def _extract_regex(pattern: str, text: str, default: str = "") -> str:
    match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    if match:
        return match.group(1).strip()
    return default


def _parse_table_rows(tables: List[List[List[Optional[str]]]]) -> List[LineItem]:
    items: List[LineItem] = []
    line_no = 1
    for table in tables:
        if not table or len(table) < 2:
            continue
        header_idx = 0
        header = [str(c or "").strip().lower() for c in table[0]]
        # Find header row if first row isn't header
        for idx, row in enumerate(table[:3]):
            joined = " ".join(str(c or "").lower() for c in row)
            if any(k in joined for k in ["description", "item", "qty", "quantity", "unit price", "amount", "total"]):
                header_idx = idx
                header = [str(c or "").strip().lower() for c in row]
                break

        # Map column indices heuristically
        sku_col = next((i for i, h in enumerate(header) if any(k in h for k in ["sku", "code", "part", "item #"])), None)
        desc_col = next((i for i, h in enumerate(header) if any(k in h for k in ["desc", "service", "cargo", "product"])), None)
        qty_col = next((i for i, h in enumerate(header) if any(k in h for k in ["qty", "quantity", "units", "ctn"])), None)
        price_col = next((i for i, h in enumerate(header) if any(k in h for k in ["unit price", "rate", "price"])), None)
        total_col = next((i for i, h in enumerate(header) if any(k in h for k in ["total", "amount", "extended"])), None)

        if qty_col is None or price_col is None or total_col is None:
            continue

        for row in table[header_idx + 1 :]:
            if not row or len(row) <= max(qty_col, price_col, total_col):
                continue
            qty = _clean_money(str(row[qty_col] or ""))
            unit_price = _clean_money(str(row[price_col] or ""))
            line_total = _clean_money(str(row[total_col] or ""))
            if qty is None or unit_price is None or line_total is None:
                continue

            desc = str(row[desc_col] or "").strip() if desc_col is not None else "Line Item"
            sku = str(row[sku_col] or "").strip() if sku_col is not None else f"ITEM-{line_no:03d}"
            expected = round(qty * unit_price, 2)
            delta = round(line_total - expected, 2)
            valid = abs(delta) <= 0.02

            items.append(
                LineItem(
                    line_no=line_no,
                    sku=sku,
                    description=desc.replace("\n", " "),
                    quantity=qty,
                    unit_price=unit_price,
                    line_total=line_total,
                    expected_total=expected,
                    checksum_valid=valid,
                    checksum_delta=delta,
                )
            )
            line_no += 1
    return items


def parse_pdf_bytes(pdf_bytes: bytes, filename: str) -> ParsedDocument:
    """Parse an unstructured PDF document into a strictly validated Pydantic schema."""
    file_hash = hashlib.sha256(pdf_bytes).hexdigest()
    all_text_parts: List[str] = []
    all_tables: List[List[List[Optional[str]]]] = []

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        page_count = len(pdf.pages)
        for page in pdf.pages:
            text = page.extract_text() or ""
            all_text_parts.append(text)
            tables = page.extract_tables() or []
            all_tables.extend(tables)

    full_text = "\n".join(all_text_parts)
    doc_type = _detect_doc_type(full_text, filename)

    invoice_number = _extract_regex(
        r"(?:Invoice\s*(?:No\.?|#|Number)|BOL\s*(?:No\.?|#)|Statement\s*(?:No\.?|#))\s*[:\-]?\s*([A-Z0-9\-]+)",
        full_text,
    )
    po_number = _extract_regex(r"(?:PO\s*(?:No\.?|#|Number)|Purchase\s*Order)\s*[:\-]?\s*([A-Z0-9\-]+)", full_text)
    invoice_date = _extract_regex(r"(?:Date|Invoice\s*Date|Issue\s*Date)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})", full_text)
    vendor_name = _extract_regex(r"(?:Vendor|From|Carrier|Supplier)\s*[:\-]?\s*([^\n]+)", full_text, default="Unknown Vendor")
    # Clean trailing metadata if on same line
    vendor_name = re.split(r"\s{2,}|Invoice\s*#|Date\s*:", vendor_name)[0].strip()

    subtotal_str = _extract_regex(r"\bSubtotal\s*[:\-]?\s*\$?([\d,]+\.\d{2})", full_text)
    tax_str = _extract_regex(r"\b(?:Tax|VAT|GST)(?:\s*\([^)]+\))?\s*[:\-]?\s*\$?([\d,]+\.\d{2})", full_text)
    total_str = (
        _extract_regex(r"\b(?:Total\s*Due|Grand\s*Total|Total\s*Amount)\s*[:\-]?\s*\$?([\d,]+\.\d{2})", full_text)
        or _extract_regex(r"(?m)^Total\s*[:\-]?\s*\$?([\d,]+\.\d{2})", full_text)
    )

    line_items = _parse_table_rows(all_tables)

    subtotal = _clean_money(subtotal_str) or round(sum(item.line_total for item in line_items), 2)
    tax = _clean_money(tax_str) or 0.0
    total_amount = _clean_money(total_str) or round(subtotal + tax, 2)

    # Confidence heuristic (0.0 - 1.0)
    checks = [
        bool(invoice_number),
        bool(vendor_name and vendor_name != "Unknown Vendor"),
        bool(invoice_date),
        len(line_items) > 0,
        total_amount > 0,
    ]
    confidence = round(sum(checks) / len(checks), 2)

    return ParsedDocument(
        filename=filename,
        file_hash=file_hash,
        doc_type=doc_type,
        vendor_name=vendor_name,
        invoice_number=invoice_number,
        po_number=po_number,
        invoice_date=invoice_date,
        currency="USD",
        subtotal=subtotal,
        tax=tax,
        total_amount=total_amount,
        page_count=page_count,
        extraction_confidence=confidence,
        line_items=line_items,
        raw_text_preview=full_text[:1500],
    )
