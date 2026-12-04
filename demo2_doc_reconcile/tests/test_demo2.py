from __future__ import annotations

import sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from demo2_doc_reconcile.core.excel_exporter import build_audit_workbook
from demo2_doc_reconcile.core.pdf_parser import parse_pdf_bytes
from demo2_doc_reconcile.core.reconciler import ReconciliationEngine
from demo2_doc_reconcile.core.sample_generator import ensure_sample_data
from demo2_doc_reconcile.core.schemas import ReconciliationStatus


def test_demo2_end_to_end_reconciliation(tmp_path: Path) -> None:
    erp_path = ensure_sample_data(tmp_path)
    erp_df = pd.read_csv(erp_path)
    pdf_files = sorted(tmp_path.glob("*.pdf"))
    assert len(pdf_files) == 5

    parsed = [parse_pdf_bytes(p.read_bytes(), p.name) for p in pdf_files]
    engine = ReconciliationEngine(erp_df=erp_df, tolerance=0.05)
    records, events = engine.reconcile_batch(parsed)

    statuses = {r.filename: r.status for r in records}
    assert statuses["INV-2026-1001_AcmeLogistics_Clean.pdf"] == ReconciliationStatus.MATCHED
    assert statuses["INV-2026-1001_AcmeLogistics_DUPLICATE.pdf"] == ReconciliationStatus.DUPLICATE_SUBMISSION
    assert statuses["INV-2026-1002_GlobalFreight_Mismatch.pdf"] == ReconciliationStatus.AMOUNT_MISMATCH
    assert statuses["BOL-2026-3041_PacificMarine_ChecksumErr.pdf"] == ReconciliationStatus.CHECKSUM_ERROR
    assert statuses["INV-2026-1004_VertexCloud_NoPO.pdf"] == ReconciliationStatus.MISSING_IN_ERP

    xlsx_bytes = build_audit_workbook(records, parsed, events)
    assert len(xlsx_bytes) > 5000
    assert xlsx_bytes[:2] == b"PK"  # valid ZIP/XLSX container


def test_demo2_custom_erp_csv_aliases() -> None:
    import pytest
    custom_df = pd.DataFrame([
        {"Invoice #": "INV-2026-1001", "Amount": "$9,720.00", "Vendor": "Acme"},
    ])
    engine = ReconciliationEngine(erp_df=custom_df, tolerance=0.05)
    assert "invoice_number" in engine.erp_df.columns
    assert engine.erp_df.iloc[0]["erp_amount"] == 9720.0

    bad_df = pd.DataFrame([{"foo": 1, "bar": 2}])
    with pytest.raises(ValueError, match="missing required column"):
        ReconciliationEngine(erp_df=bad_df)
