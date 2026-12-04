# Upwork & Freelancer High-Ticket Portfolio Demos (Python Automation & Quant)

## Included Demos

### 1. Demo 2: Unstructured PDF Parser & Multi-System ERP Reconciliation Bot (`demo2_doc_reconcile/`)
- **Target Niche:** Business Process Automation & Document ETL ($600 – $2,000+)
- **Key Features:**
  - Multi-page `pdfplumber` extraction + `Pydantic` strict schema enforcement
  - Per-line arithmetic checksum validation (`Qty × Unit Price == Line Total`)
  - SHA-256 & Invoice # Idempotency Guard (blocks duplicate postings)
  - Automated cross-check against ERP CSV ledger with exception triage queue
  - One-click 4-sheet formatted `.xlsx` Audit Report via `XlsxWriter` (with Executive Summary chart & conditional formatting)

### 2. Demo 3: Event-Driven & Multi-Factor Rigorous Quant Backtest Workbench (`demo3_quant_backtest/`)
- **Target Niche:** Quantitative Research, Backtesting & Statistical Validation ($1,500 – $5,000+)
- **Key Features:**
  - **Zero-Look-Ahead Execution Contract:** Signals at `close[t]` strictly execute at `open[t+1]` (with Naive Look-Ahead comparison overlay)
  - **Survivorship-Bias-Free Universe:** Includes delisted tickers (`DELIST_BIO`, `DELIST_RET`)
  - **Realistic Friction Model:** Fixed slippage (bps) + Commission (bps) + $\sqrt{\text{Notional}/\text{ADV}}$ market impact
  - **Institutional Metrics:** CAGR, Sharpe, Sortino, Calmar, Max Drawdown & Duration, Turnover, Profit Factor, Monthly Returns Heatmap
  - **Validation:** 4-Fold Out-of-Sample Walk-Forward Analysis + Block-Bootstrap Monte Carlo Stress Test (95% VaR / CVaR)

## Quick Start (Local)

```powershell
# Run Demo 2 (PDF Reconciliation Dashboard)
.\.venv\Scripts\streamlit.exe run demo2_doc_reconcile/app.py

# Run Demo 3 (Quant Backtest Workbench)
.\.venv\Scripts\streamlit.exe run demo3_quant_backtest/app.py
```

## Run Tests

```powershell
.\.venv\Scripts\python.exe -m pytest demo2_doc_reconcile/tests demo3_quant_backtest/tests -v
```
