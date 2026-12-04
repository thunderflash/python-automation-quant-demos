from __future__ import annotations

import io
from typing import List
import xlsxwriter

from .schemas import AuditEvent, ParsedDocument, ReconciliationRecord, ReconciliationStatus


def build_audit_workbook(
    records: List[ReconciliationRecord],
    parsed_docs: List[ParsedDocument],
    audit_events: List[AuditEvent],
) -> bytes:
    """Generate a formatted multi-sheet Excel Audit Report using XlsxWriter."""
    output = io.BytesIO()
    wb = xlsxwriter.Workbook(output, {"in_memory": True})

    # Formats
    title_fmt = wb.add_format({"bold": True, "font_size": 16, "font_color": "#FFFFFF", "bg_color": "#0F172A", "valign": "vcenter"})
    subtitle_fmt = wb.add_format({"italic": True, "font_size": 10, "font_color": "#94A3B8", "bg_color": "#0F172A"})
    hdr_fmt = wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": "#1E293B", "border": 1, "align": "center", "valign": "vcenter", "text_wrap": True})
    kpi_label_fmt = wb.add_format({"bold": True, "font_color": "#475569", "bg_color": "#F1F5F9", "border": 1, "align": "left"})
    kpi_val_fmt = wb.add_format({"bold": True, "font_size": 12, "font_color": "#0F172A", "bg_color": "#FFFFFF", "border": 1, "align": "right"})
    kpi_money_fmt = wb.add_format({"bold": True, "font_size": 12, "font_color": "#0F172A", "bg_color": "#FFFFFF", "border": 1, "num_format": "$#,##0.00", "align": "right"})
    kpi_pct_fmt = wb.add_format({"bold": True, "font_size": 12, "font_color": "#059669", "bg_color": "#FFFFFF", "border": 1, "num_format": "0.0%", "align": "right"})

    text_fmt = wb.add_format({"border": 1, "valign": "vcenter"})
    money_fmt = wb.add_format({"border": 1, "num_format": "$#,##0.00", "valign": "vcenter"})
    pct_fmt = wb.add_format({"border": 1, "num_format": "0.00%", "valign": "vcenter"})
    num_fmt = wb.add_format({"border": 1, "num_format": "#,##0.00", "valign": "vcenter"})

    ok_fmt = wb.add_format({"bold": True, "font_color": "#065F46", "bg_color": "#D1FAE5", "border": 1, "align": "center"})
    err_fmt = wb.add_format({"bold": True, "font_color": "#991B1B", "bg_color": "#FEE2E2", "border": 1, "align": "center"})
    warn_fmt = wb.add_format({"bold": True, "font_color": "#92400E", "bg_color": "#FEF3C7", "border": 1, "align": "center"})

    # ── Sheet 1: Executive Summary ───────────────────────────────────────────
    ws_sum = wb.add_worksheet("Executive Summary")
    ws_sum.hide_gridlines(2)
    ws_sum.set_column("A:A", 30)
    ws_sum.set_column("B:B", 20)
    ws_sum.set_column("C:C", 6)
    ws_sum.set_column("D:F", 22)

    ws_sum.merge_range("A1:F1", "DOCUMENT ETL & ERP RECONCILIATION AUDIT REPORT", title_fmt)
    ws_sum.set_row(0, 32)
    ws_sum.merge_range("A2:F2", "Automated PDF Extraction • Checksum Validation • Idempotency Guard • ERP Cross-Check", subtitle_fmt)
    ws_sum.set_row(1, 20)

    total_docs = len(records)
    matched_cnt = sum(1 for r in records if r.status == ReconciliationStatus.MATCHED)
    review_cnt = sum(1 for r in records if r.requires_human_review)
    total_pdf_val = sum(r.pdf_total for r in records if r.status != ReconciliationStatus.DUPLICATE_SUBMISSION)
    total_abs_var = sum(abs(r.variance) for r in records if r.status != ReconciliationStatus.DUPLICATE_SUBMISSION)
    auto_rate = (matched_cnt / total_docs) if total_docs else 0.0

    kpis = [
        ("Total Documents Processed", total_docs, kpi_val_fmt),
        ("Auto-Matched (Zero Touch)", matched_cnt, kpi_val_fmt),
        ("Flagged for Human Review", review_cnt, kpi_val_fmt),
        ("Straight-Through Processing %", auto_rate, kpi_pct_fmt),
        ("Unique Invoice Volume ($)", total_pdf_val, kpi_money_fmt),
        ("Total Discrepancy Exposure ($)", total_abs_var, kpi_money_fmt),
    ]
    ws_sum.write("A4", "Key Audit Metric", hdr_fmt)
    ws_sum.write("B4", "Value", hdr_fmt)
    for idx, (label, val, fmt) in enumerate(kpis, start=5):
        ws_sum.write(f"A{idx}", label, kpi_label_fmt)
        ws_sum.write(f"B{idx}", val, fmt)

    # Status Breakdown Table for Chart
    ws_sum.write("D4", "Reconciliation Status", hdr_fmt)
    ws_sum.write("E4", "Document Count", hdr_fmt)
    status_counts = {}
    for st in ReconciliationStatus:
        status_counts[st.value] = sum(1 for r in records if r.status == st)
    for idx, (st_name, cnt) in enumerate(status_counts.items(), start=5):
        ws_sum.write(f"D{idx}", st_name, text_fmt)
        ws_sum.write(f"E{idx}", cnt, kpi_val_fmt)

    chart = wb.add_chart({"type": "column"})
    chart.add_series({
        "name": "Documents",
        "categories": ["Executive Summary", 4, 3, 8, 3],
        "values": ["Executive Summary", 4, 4, 8, 4],
        "fill": {"color": "#0EA5E9"},
    })
    chart.set_title({"name": "Reconciliation Outcome Breakdown"})
    chart.set_legend({"none": True})
    chart.set_size({"width": 480, "height": 280})
    ws_sum.insert_chart("A13", chart)

    # ── Sheet 2: Reconciliation Ledger ───────────────────────────────────────
    ws_rec = wb.add_worksheet("Reconciliation Ledger")
    ws_rec.freeze_panes(1, 0)
    headers = [
        "Filename", "Doc Type", "Invoice #", "PO #", "Vendor", "Date",
        "PDF Total", "ERP Total", "Variance ($)", "Variance (%)",
        "Checksum OK", "Confidence", "Status", "Human Review", "Audit Notes"
    ]
    for col, h in enumerate(headers):
        ws_rec.write(0, col, h, hdr_fmt)
    ws_rec.set_row(0, 26)

    widths = [28, 16, 16, 14, 24, 13, 14, 14, 14, 12, 12, 12, 22, 14, 48]
    for col, w in enumerate(widths):
        ws_rec.set_column(col, col, w)

    for row_idx, r in enumerate(records, start=1):
        ws_rec.write(row_idx, 0, r.filename, text_fmt)
        ws_rec.write(row_idx, 1, r.doc_type.value, text_fmt)
        ws_rec.write(row_idx, 2, r.invoice_number, text_fmt)
        ws_rec.write(row_idx, 3, r.po_number, text_fmt)
        ws_rec.write(row_idx, 4, r.vendor_name, text_fmt)
        ws_rec.write(row_idx, 5, r.invoice_date, text_fmt)
        ws_rec.write(row_idx, 6, r.pdf_total, money_fmt)
        if r.erp_total is not None:
            ws_rec.write(row_idx, 7, r.erp_total, money_fmt)
        else:
            ws_rec.write(row_idx, 7, "N/A", text_fmt)
        ws_rec.write(row_idx, 8, r.variance, money_fmt)
        ws_rec.write(row_idx, 9, r.variance_pct / 100.0, pct_fmt)
        ws_rec.write(row_idx, 10, "PASS" if r.checksum_passed else "FAIL", ok_fmt if r.checksum_passed else err_fmt)
        ws_rec.write(row_idx, 11, r.extraction_confidence, pct_fmt)
        st_fmt = ok_fmt if r.status == ReconciliationStatus.MATCHED else (warn_fmt if r.status == ReconciliationStatus.MISSING_IN_ERP else err_fmt)
        ws_rec.write(row_idx, 12, r.status.value, st_fmt)
        ws_rec.write(row_idx, 13, "YES" if r.requires_human_review else "NO", err_fmt if r.requires_human_review else ok_fmt)
        ws_rec.write(row_idx, 14, r.notes, text_fmt)

    ws_rec.autofilter(0, 0, max(1, len(records)), len(headers) - 1)

    # ── Sheet 3: Line-Item Checksums ─────────────────────────────────────────
    ws_lines = wb.add_worksheet("Line-Item Checksums")
    ws_lines.freeze_panes(1, 0)
    line_headers = [
        "Invoice #", "Filename", "Line #", "SKU", "Description",
        "Qty", "Unit Price", "Expected (Qty*Price)", "PDF Line Total", "Delta", "Checksum"
    ]
    for col, h in enumerate(line_headers):
        ws_lines.write(0, col, h, hdr_fmt)
    line_widths = [16, 26, 8, 14, 34, 10, 14, 18, 16, 12, 12]
    for col, w in enumerate(line_widths):
        ws_lines.set_column(col, col, w)

    r_idx = 1
    for doc in parsed_docs:
        for item in doc.line_items:
            ws_lines.write(r_idx, 0, doc.invoice_number, text_fmt)
            ws_lines.write(r_idx, 1, doc.filename, text_fmt)
            ws_lines.write(r_idx, 2, item.line_no, text_fmt)
            ws_lines.write(r_idx, 3, item.sku, text_fmt)
            ws_lines.write(r_idx, 4, item.description, text_fmt)
            ws_lines.write(r_idx, 5, item.quantity, num_fmt)
            ws_lines.write(r_idx, 6, item.unit_price, money_fmt)
            ws_lines.write(r_idx, 7, item.expected_total, money_fmt)
            ws_lines.write(r_idx, 8, item.line_total, money_fmt)
            ws_lines.write(r_idx, 9, item.checksum_delta, money_fmt)
            ws_lines.write(r_idx, 10, "PASS" if item.checksum_valid else "FAIL", ok_fmt if item.checksum_valid else err_fmt)
            r_idx += 1

    # ── Sheet 4: Audit Trail ─────────────────────────────────────────────────
    ws_aud = wb.add_worksheet("Audit Trail")
    ws_aud.freeze_panes(1, 0)
    aud_headers = ["Timestamp", "Event Type", "Filename", "SHA-256 Prefix", "Invoice #", "Status", "Details"]
    for col, h in enumerate(aud_headers):
        ws_aud.write(0, col, h, hdr_fmt)
    for col, w in enumerate([22, 22, 28, 20, 16, 22, 60]):
        ws_aud.set_column(col, col, w)
    for row_idx, ev in enumerate(audit_events, start=1):
        ws_aud.write(row_idx, 0, ev.timestamp, text_fmt)
        ws_aud.write(row_idx, 1, ev.event_type, text_fmt)
        ws_aud.write(row_idx, 2, ev.filename, text_fmt)
        ws_aud.write(row_idx, 3, ev.file_hash, text_fmt)
        ws_aud.write(row_idx, 4, ev.invoice_number, text_fmt)
        ws_aud.write(row_idx, 5, ev.status, text_fmt)
        ws_aud.write(row_idx, 6, ev.details, text_fmt)

    wb.close()
    return output.getvalue()
