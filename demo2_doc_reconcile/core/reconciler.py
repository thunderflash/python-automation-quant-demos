from __future__ import annotations

import re
from typing import Dict, List, Set, Tuple
import pandas as pd

from .schemas import AuditEvent, ParsedDocument, ReconciliationRecord, ReconciliationStatus


_INVOICE_COL_ALIASES = {
    "invoice_number", "invoice_no", "invoice_#", "invoice", "inv_no", "inv_#",
    "inv_number", "document_number", "doc_no", "bol_no", "bill_no",
}
_AMOUNT_COL_ALIASES = {
    "erp_amount", "amount", "total", "total_amount", "erp_total",
    "invoice_amount", "net_amount", "balance", "amt",
}
_VENDOR_COL_ALIASES = {
    "vendor_name", "vendor", "supplier", "supplier_name", "carrier", "merchant",
}


def normalize_erp_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize custom ERP CSV column names and currency values."""
    out = df.copy()
    raw_cols = list(out.columns)
    norm_map = {
        c: re.sub(r"[\s\-]+", "_", str(c).replace("\ufeff", "").strip().lower())
        for c in raw_cols
    }
    out = out.rename(columns=norm_map)

    if "invoice_number" not in out.columns:
        match = next((c for c in out.columns if c in _INVOICE_COL_ALIASES), None)
        if match:
            out = out.rename(columns={match: "invoice_number"})

    if "erp_amount" not in out.columns:
        match = next((c for c in out.columns if c in _AMOUNT_COL_ALIASES), None)
        if match:
            out = out.rename(columns={match: "erp_amount"})

    if "vendor_name" not in out.columns:
        match = next((c for c in out.columns if c in _VENDOR_COL_ALIASES), None)
        if match:
            out = out.rename(columns={match: "vendor_name"})
        else:
            out["vendor_name"] = "Unknown Vendor"

    missing = [req for req in ("invoice_number", "erp_amount") if req not in out.columns]
    if missing:
        raise ValueError(
            f"Custom ERP CSV is missing required column(s): {', '.join(missing)}. "
            f"Detected columns: {raw_cols}. "
            f"Expected e.g. 'invoice_number' (or 'Invoice #') and 'erp_amount' (or 'Amount')."
        )

    out["invoice_number"] = out["invoice_number"].astype(str).str.strip().str.upper()
    out["erp_amount"] = (
        out["erp_amount"]
        .astype(str)
        .str.replace(r"[^\d.\-]", "", regex=True)
        .replace("", "0")
        .astype(float)
    )
    return out


class ReconciliationEngine:
    """Idempotent document reconciliation engine against ERP ledger records."""

    def __init__(self, erp_df: pd.DataFrame, tolerance: float = 0.05) -> None:
        self.erp_df = normalize_erp_dataframe(erp_df) if not erp_df.empty else erp_df.copy()
        self.tolerance = tolerance
        self.processed_hashes: Set[str] = set()
        self.processed_invoices: Set[str] = set()
        self.audit_log: List[AuditEvent] = []

    def reconcile_batch(self, documents: List[ParsedDocument]) -> Tuple[List[ReconciliationRecord], List[AuditEvent]]:
        records: List[ReconciliationRecord] = []
        for doc in documents:
            rec = self.reconcile_one(doc)
            records.append(rec)
        return records, list(self.audit_log)

    def reconcile_one(self, doc: ParsedDocument) -> ReconciliationRecord:
        inv_key = doc.invoice_number.strip().upper()
        line_checksum_failures = [item for item in doc.line_items if not item.checksum_valid]
        items_sum = round(sum(item.line_total for item in doc.line_items), 2)
        header_math_ok = abs((items_sum + doc.tax) - doc.total_amount) <= self.tolerance if doc.line_items else True
        checksum_passed = len(line_checksum_failures) == 0 and header_math_ok
        checksum_issues_count = len(line_checksum_failures) + (0 if header_math_ok else 1)

        # 1. Idempotency Guard
        if doc.file_hash in self.processed_hashes or (inv_key and inv_key in self.processed_invoices):
            status = ReconciliationStatus.DUPLICATE_SUBMISSION
            notes = (
                f"Idempotency Guard triggered: {'SHA-256 hash' if doc.file_hash in self.processed_hashes else 'Invoice #'} "
                f"already processed in current batch/ledger. Blocked from duplicate ERP posting."
            )
            self._log("IDEMPOTENCY_BLOCK", doc, status.value, notes)
            return ReconciliationRecord(
                filename=doc.filename,
                file_hash=doc.file_hash,
                doc_type=doc.doc_type,
                vendor_name=doc.vendor_name,
                invoice_number=doc.invoice_number,
                po_number=doc.po_number,
                invoice_date=doc.invoice_date,
                pdf_subtotal=doc.subtotal,
                pdf_tax=doc.tax,
                pdf_total=doc.total_amount,
                erp_total=None,
                erp_vendor=None,
                variance=0.0,
                variance_pct=0.0,
                checksum_passed=checksum_passed,
                checksum_issues_count=checksum_issues_count,
                extraction_confidence=doc.extraction_confidence,
                status=status,
                requires_human_review=True,
                notes=notes,
            )

        self.processed_hashes.add(doc.file_hash)
        if inv_key:
            self.processed_invoices.add(inv_key)

        # 2. ERP Lookup
        erp_match = self.erp_df[self.erp_df["invoice_number"] == inv_key] if inv_key else pd.DataFrame()
        if erp_match.empty:
            status = ReconciliationStatus.MISSING_IN_ERP
            notes = f"Invoice '{doc.invoice_number}' not found in ERP ledger. Routed to AP exception queue."
            self._log("ERP_LOOKUP_MISS", doc, status.value, notes)
            return ReconciliationRecord(
                filename=doc.filename,
                file_hash=doc.file_hash,
                doc_type=doc.doc_type,
                vendor_name=doc.vendor_name,
                invoice_number=doc.invoice_number,
                po_number=doc.po_number,
                invoice_date=doc.invoice_date,
                pdf_subtotal=doc.subtotal,
                pdf_tax=doc.tax,
                pdf_total=doc.total_amount,
                erp_total=None,
                erp_vendor=None,
                variance=doc.total_amount,
                variance_pct=100.0,
                checksum_passed=checksum_passed,
                checksum_issues_count=checksum_issues_count,
                extraction_confidence=doc.extraction_confidence,
                status=status,
                requires_human_review=True,
                notes=notes,
            )

        erp_row = erp_match.iloc[0]
        erp_total = round(float(erp_row["erp_amount"]), 2)
        erp_vendor = str(erp_row["vendor_name"])
        variance = round(doc.total_amount - erp_total, 2)
        variance_pct = round((variance / erp_total) * 100, 2) if erp_total else 0.0

        # 3. Checksum Validation
        if not checksum_passed:
            status = ReconciliationStatus.CHECKSUM_ERROR
            reasons = []
            if line_checksum_failures:
                bad_lines = ", ".join(f"Line {i.line_no} (delta ${i.checksum_delta:+.2f})" for i in line_checksum_failures)
                reasons.append(f"Line arithmetic mismatch: {bad_lines}")
            if not header_math_ok:
                reasons.append(f"Items+Tax (${items_sum + doc.tax:,.2f}) != PDF Total (${doc.total_amount:,.2f})")
            notes = "; ".join(reasons) + ". Quarantined for manual audit."
            self._log("CHECKSUM_FAIL", doc, status.value, notes)
            requires_review = True
        # 4. Cross-System Amount Check
        elif abs(variance) > self.tolerance:
            status = ReconciliationStatus.AMOUNT_MISMATCH
            notes = f"PDF Total (${doc.total_amount:,.2f}) differs from ERP (${erp_total:,.2f}) by ${variance:+,.2f} ({variance_pct:+.2f}%)."
            self._log("ERP_VARIANCE_DETECTED", doc, status.value, notes)
            requires_review = True
        else:
            status = ReconciliationStatus.MATCHED
            notes = "All line-item checksums passed and total matches ERP ledger within tolerance."
            self._log("AUTO_RECONCILED", doc, status.value, notes)
            requires_review = False

        return ReconciliationRecord(
            filename=doc.filename,
            file_hash=doc.file_hash,
            doc_type=doc.doc_type,
            vendor_name=doc.vendor_name,
            invoice_number=doc.invoice_number,
            po_number=doc.po_number,
            invoice_date=doc.invoice_date,
            pdf_subtotal=doc.subtotal,
            pdf_tax=doc.tax,
            pdf_total=doc.total_amount,
            erp_total=erp_total,
            erp_vendor=erp_vendor,
            variance=variance,
            variance_pct=variance_pct,
            checksum_passed=checksum_passed,
            checksum_issues_count=checksum_issues_count,
            extraction_confidence=doc.extraction_confidence,
            status=status,
            requires_human_review=requires_review,
            notes=notes,
        )

    def _log(self, event_type: str, doc: ParsedDocument, status: str, details: str) -> None:
        self.audit_log.append(
            AuditEvent(
                event_type=event_type,
                filename=doc.filename,
                file_hash=doc.file_hash[:16] + "...",
                invoice_number=doc.invoice_number or "N/A",
                status=status,
                details=details,
            )
        )
