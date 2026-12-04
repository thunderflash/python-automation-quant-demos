from __future__ import annotations

import sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from demo3_quant_backtest.core.backtester import run_rigorous_backtest
from demo3_quant_backtest.core.data_engine import generate_market_universe
from demo3_quant_backtest.core.metrics import compute_institutional_metrics, compute_monthly_returns_matrix
from demo3_quant_backtest.core.strategies import generate_earnings_car_weights, generate_multifactor_weights
from demo3_quant_backtest.core.validation import run_monte_carlo_stress_test, run_walk_forward_analysis


def test_demo3_zero_lookahead_and_slippage() -> None:
    universe = generate_market_universe(seed=42, n_days=504)
    weights = generate_multifactor_weights(universe, mom_window=40, vol_window=20, top_k=3, rebalance_freq=21)

    res_low_cost = run_rigorous_backtest(universe, weights, initial_capital=100_000.0, slippage_bps=1.0, commission_bps=1.0, impact_coeff=0.0)
    res_high_cost = run_rigorous_backtest(universe, weights, initial_capital=100_000.0, slippage_bps=25.0, commission_bps=5.0, impact_coeff=15.0)

    assert res_high_cost.total_cost_dollars > res_low_cost.total_cost_dollars
    assert res_high_cost.equity_curve.iloc[-1] < res_low_cost.equity_curve.iloc[-1]

    # Delisted assets must have 0 weight after delisting
    assert (weights["DELIST_BIO"] * (~universe.active_mask["DELIST_BIO"])).sum() == 0.0

    metrics = compute_institutional_metrics(res_low_cost.equity_curve, res_low_cost.daily_returns, res_low_cost.turnover, res_low_cost.total_cost_dollars)
    assert "sharpe" in metrics and "sortino" in metrics and "calmar" in metrics
    assert metrics["max_drawdown"] <= 0.0

    hm = compute_monthly_returns_matrix(res_low_cost.daily_returns)
    assert not hm.empty

    wfa = run_walk_forward_analysis(res_low_cost.daily_returns, n_splits=3)
    assert len(wfa) == 3

    mc = run_monte_carlo_stress_test(res_low_cost.daily_returns, n_sims=50, horizon_days=126)
    assert len(mc["p50"]) == 127


def test_demo3_earnings_car_strategy() -> None:
    universe = generate_market_universe(seed=42, n_days=504)
    weights = generate_earnings_car_weights(universe, surprise_threshold_pct=5.0, hold_days=10)
    res = run_rigorous_backtest(universe, weights)
    assert res.trade_count > 0
