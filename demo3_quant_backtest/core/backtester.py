from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd

from .data_engine import MarketUniverse


@dataclass
class BacktestResult:
    equity_curve: pd.Series
    benchmark_curve: pd.Series
    daily_returns: pd.Series
    benchmark_returns: pd.Series
    turnover: pd.Series
    tx_costs: pd.Series
    naive_biased_curve: pd.Series  # Demonstrates look-ahead bias if filled at close[t]
    trade_count: int
    total_cost_dollars: float


def run_rigorous_backtest(
    universe: MarketUniverse,
    target_weights: pd.DataFrame,
    initial_capital: float = 100_000.0,
    slippage_bps: float = 5.0,
    commission_bps: float = 2.0,
    impact_coeff: float = 10.0,
) -> BacktestResult:
    """
    Strict Zero-Look-Ahead Execution Engine:
    - Signal/target_weights[t] are generated at close[t].
    - Execution occurs at open[t+1] (weights shifted by 1 bar).
    - Transaction costs = commission + fixed slippage + square-root market impact.
    """
    open_px = universe.open_px
    close_px = universe.close_px
    volume = universe.volume
    dates = close_px.index

    # Shift weights by 1 day: signal at close[t] -> held starting open[t+1]
    exec_weights = target_weights.shift(1).fillna(0.0)

    # Return from open[t] to close[t] + overnight close[t-1] to open[t]
    # When rebalancing at open[t], new weights earn (close[t] / open[t] - 1) on day t,
    # and existing weights earn full close[t] / close[t-1] - 1.
    close_to_close = close_px.pct_change().fillna(0.0)
    open_to_close = (close_px / open_px - 1.0).fillna(0.0)
    prev_weights = exec_weights.shift(1).fillna(0.0)

    delta_w = (exec_weights - prev_weights).abs()
    daily_turnover = delta_w.sum(axis=1) / 2.0  # one-way turnover

    equity = np.zeros(len(dates))
    equity[0] = initial_capital
    daily_ret = np.zeros(len(dates))
    tx_costs = np.zeros(len(dates))
    trade_count = 0

    for t in range(1, len(dates)):
        port_cap = equity[t - 1]
        w_prev = prev_weights.iloc[t]
        w_exec = exec_weights.iloc[t]
        dw = delta_w.iloc[t]

        # Blended return: existing weight earns close-to-close; newly added weight earns open-to-close
        # Approximate cleanly: w_exec * close_to_close + (w_exec - w_prev) * (open_to_close - close_to_close)
        gross_ret = float((w_prev * close_to_close.iloc[t] + (w_exec - w_prev) * open_to_close.iloc[t]).sum())

        # Transaction costs (Commission + Slippage + Sqrt Market Impact)
        day_cost = 0.0
        traded_mask = dw > 1e-5
        if traded_mask.any():
            trade_count += int(traded_mask.sum())
            order_notional = dw[traded_mask] * port_cap
            adv_notional = (volume.iloc[t][traded_mask] * open_px.iloc[t][traded_mask]).clip(lower=1e6)
            impact_bps = impact_coeff * np.sqrt(order_notional / adv_notional)
            total_bps = slippage_bps + commission_bps + impact_bps
            day_cost = float((order_notional * (total_bps / 10_000.0)).sum())

        tx_costs[t] = day_cost
        cost_drag = day_cost / port_cap if port_cap > 0 else 0.0
        net_ret = gross_ret - cost_drag
        daily_ret[t] = net_ret
        equity[t] = max(0.0, port_cap * (1.0 + net_ret))

    # Naive Look-Ahead Biased Baseline (same-bar close[t] fill, zero slippage) for comparison
    naive_ret = (target_weights * close_to_close).sum(axis=1).fillna(0.0)
    naive_curve = initial_capital * (1.0 + naive_ret).cumprod()

    bench_ret = universe.benchmark.pct_change().fillna(0.0)
    bench_curve = initial_capital * (1.0 + bench_ret).cumprod()

    return BacktestResult(
        equity_curve=pd.Series(equity, index=dates, name="Strategy (Zero-Leakage)"),
        benchmark_curve=bench_curve.rename("Benchmark (SPY_SIM)"),
        daily_returns=pd.Series(daily_ret, index=dates),
        benchmark_returns=bench_ret,
        turnover=daily_turnover,
        tx_costs=pd.Series(tx_costs, index=dates),
        naive_biased_curve=naive_curve.rename("Naive Look-Ahead (Biased)"),
        trade_count=trade_count,
        total_cost_dollars=float(tx_costs.sum()),
    )
