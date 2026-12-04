from __future__ import annotations

import os
from pathlib import Path
from typing import List, Tuple
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _build_pdf(
    filepath: Path,
    doc_title: str,
    vendor: str,
    inv_no: str,
    po_no: str,
    date_str: str,
    rows: List[Tuple[str, str, str, str, str]],
    subtotal: str,
    tax: str,
    total: str,
    split_multipage: bool = False,
) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(filepath), pagesize=letter, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph(f"<b>{doc_title}</b>", styles["Title"]))
    elements.append(Spacer(1, 8))
    elements.append(Paragraph(f"Vendor: {vendor}", styles["Normal"]))
    elements.append(Paragraph(f"Invoice #: {inv_no}", styles["Normal"]))
    elements.append(Paragraph(f"PO #: {po_no}", styles["Normal"]))
    elements.append(Paragraph(f"Date: {date_str}", styles["Normal"]))
    elements.append(Spacer(1, 14))

    header = ["SKU", "Description", "Qty", "Unit Price", "Line Total"]
    style = TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
        ("PADDING", (0, 0), (-1, -1), 6),
    ])

    if split_multipage and len(rows) > 3:
        t1 = Table([header] + [list(r) for r in rows[:3]], colWidths=[70, 220, 50, 85, 85])
        t1.setStyle(style)
        elements.append(t1)
        elements.append(PageBreak())
        elements.append(Paragraph(f"<b>{doc_title} (Continued - Page 2)</b>", styles["Heading2"]))
        elements.append(Spacer(1, 8))
        t2 = Table([header] + [list(r) for r in rows[3:]], colWidths=[70, 220, 50, 85, 85])
        t2.setStyle(style)
        elements.append(t2)
    else:
        t = Table([header] + [list(r) for r in rows], colWidths=[70, 220, 50, 85, 85])
        t.setStyle(style)
        elements.append(t)

    elements.append(Spacer(1, 16))
    elements.append(Paragraph(f"Subtotal: {subtotal}", styles["Normal"]))
    elements.append(Paragraph(f"Tax (8%): {tax}", styles["Normal"]))
    elements.append(Paragraph(f"<b>Total Due: {total}</b>", styles["Heading3"]))
    doc.build(elements)


def ensure_sample_data(data_dir: Path) -> Path:
    """Generate realistic sample PDFs and ERP ledger CSV if missing."""
    data_dir.mkdir(parents=True, exist_ok=True)
    erp_path = data_dir / "erp_ledger.csv"

    erp_rows = [
        {"invoice_number": "INV-2026-1001", "po_number": "PO-8801", "vendor_name": "Acme Logistics Corp", "erp_amount": 9720.00, "erp_status": "APPROVED"},
        {"invoice_number": "INV-2026-1002", "po_number": "PO-8802", "vendor_name": "Global Freight Partners", "erp_amount": 14200.00, "erp_status": "APPROVED"},
        {"invoice_number": "BOL-2026-3041", "po_number": "PO-8803", "vendor_name": "Pacific Marine Shipping", "erp_amount": 11664.00, "erp_status": "APPROVED"},
        {"invoice_number": "INV-2026-1005", "po_number": "PO-8805", "vendor_name": "Nordic Supply Chain Ltd", "erp_amount": 5400.00, "erp_status": "APPROVED"},
    ]
    pd.DataFrame(erp_rows).to_csv(erp_path, index=False)

    # 1. Clean multi-page invoice (MATCHED)
    _build_pdf(
        data_dir / "INV-2026-1001_AcmeLogistics_Clean.pdf",
        doc_title="COMMERCIAL INVOICE",
        vendor="Acme Logistics Corp",
        inv_no="INV-2026-1001",
        po_no="PO-8801",
        date_str="2026-11-18",
        rows=[
            ("FRT-101", "Ocean Container 40ft (SHA -> LAX)", "2", "$2,500.00", "$5,000.00"),
            ("CUS-204", "Customs Clearance & Brokerage", "4", "$250.00", "$1,000.00"),
            ("TRK-309", "Port Drayage & Last-Mile Delivery", "3", "$600.00", "$1,800.00"),
            ("INS-401", "Marine Cargo Insurance Premium", "1", "$1,200.00", "$1,200.00"),
        ],
        subtotal="$9,000.00",
        tax="$720.00",
        total="$9,720.00",
        split_multipage=True,
    )

    # 2. Amount mismatch vs ERP (AMOUNT_MISMATCH: PDF $14,850 vs ERP $14,200)
    _build_pdf(
        data_dir / "INV-2026-1002_GlobalFreight_Mismatch.pdf",
        doc_title="FREIGHT SERVICE INVOICE",
        vendor="Global Freight Partners",
        inv_no="INV-2026-1002",
        po_no="PO-8802",
        date_str="2026-11-20",
        rows=[
            ("AIR-901", "Priority Air Cargo (FRA -> JFK)", "10", "$1,100.00", "$11,000.00"),
            ("FSC-102", "Unapproved Peak Fuel Surcharge", "1", "$2,750.00", "$2,750.00"),
        ],
        subtotal="$13,750.00",
        tax="$1,100.00",
        total="$14,850.00",
    )

    # 3. Bill of Lading with line-item checksum error (12 * $450 = $5,400, but PDF says $5,900)
    _build_pdf(
        data_dir / "BOL-2026-3041_PacificMarine_ChecksumErr.pdf",
        doc_title="BILL OF LADING & FREIGHT BILL",
        vendor="Pacific Marine Shipping",
        inv_no="BOL-2026-3041",
        po_no="PO-8803",
        date_str="2026-11-22",
        rows=[
            ("PAL-01", "Palletized Electronics (40x48)", "12", "$450.00", "$5,900.00"),
            ("THC-02", "Terminal Handling Charge", "6", "$900.00", "$5,400.00"),
        ],
        subtotal="$11,300.00",
        tax="$864.00",
        total="$12,164.00",
    )

    # 4. Missing in ERP (MISSING_IN_ERP)
    _build_pdf(
        data_dir / "INV-2026-1004_VertexCloud_NoPO.pdf",
        doc_title="SAAS & CLOUD INFRASTRUCTURE INVOICE",
        vendor="Vertex Cloud Systems Inc",
        inv_no="INV-2026-1004",
        po_no="PO-UNREGISTERED",
        date_str="2026-11-25",
        rows=[
            ("CLD-GPU", "Dedicated GPU Cluster (Monthly)", "2", "$1,850.00", "$3,700.00"),
            ("CLD-STO", "Enterprise Object Storage 50TB", "1", "$600.00", "$600.00"),
        ],
        subtotal="$4,300.00",
        tax="$344.00",
        total="$4,644.00",
    )

    # 5. Exact duplicate submission for Idempotency Guard demo
    _build_pdf(
        data_dir / "INV-2026-1001_AcmeLogistics_DUPLICATE.pdf",
        doc_title="COMMERCIAL INVOICE",
        vendor="Acme Logistics Corp",
        inv_no="INV-2026-1001",
        po_no="PO-8801",
        date_str="2026-11-18",
        rows=[
            ("FRT-101", "Ocean Container 40ft (SHA -> LAX)", "2", "$2,500.00", "$5,000.00"),
            ("CUS-204", "Customs Clearance & Brokerage", "4", "$250.00", "$1,000.00"),
            ("TRK-309", "Port Drayage & Last-Mile Delivery", "3", "$600.00", "$1,800.00"),
            ("INS-401", "Marine Cargo Insurance Premium", "1", "$1,200.00", "$1,200.00"),
        ],
        subtotal="$9,000.00",
        tax="$720.00",
        total="$9,720.00",
        split_multipage=True,
    )

    return erp_path


if __name__ == "__main__":
    p = ensure_sample_data(Path(__file__).resolve().parent.parent / "data")
    print("Sample data generated:", p)
