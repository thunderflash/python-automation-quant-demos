from __future__ import annotations

from typing import Dict, List
import numpy as np
import pandas as pd


def run_walk_forward_analysis(
    daily_returns: pd.Series,
    n_splits: int = 4,
    is_ratio: float = 0.7,
) -> pd.DataFrame:
    """
    Split strategy returns into rolling In-Sample (IS) and Out-of-Sample (OOS) folds
    to validate performance stability and detect overfitting.
    """
    n = len(daily_returns)
    fold_size = n // n_splits
    rows: List[Dict[str, object]] = []

    for fold in range(n_splits):
        start = fold * fold_size
        end = min((fold + 1) * fold_size, n)
        chunk = daily_returns.iloc[start:end]
        split_pt = int(len(chunk) * is_ratio)
        is_ret = chunk.iloc[:split_pt]
        oos_ret = chunk.iloc[split_pt:]

        is_sharpe = float((is_ret.mean() / (is_ret.std() + 1e-12)) * np.sqrt(252))
        oos_sharpe = float((oos_ret.mean() / (oos_ret.std() + 1e-12)) * np.sqrt(252))
        is_cagr = float((1.0 + is_ret).prod() ** (252.0 / max(len(is_ret), 1)) - 1.0)
        oos_cagr = float((1.0 + oos_ret).prod() ** (252.0 / max(len(oos_ret), 1)) - 1.0)

        rows.append({
            "Fold": f"Fold {fold + 1}",
            "Period": f"{chunk.index[0].strftime('%Y-%m')} → {chunk.index[-1].strftime('%Y-%m')}",
            "IS Sharpe": round(is_sharpe, 2),
            "OOS Sharpe": round(oos_sharpe, 2),
            "IS CAGR (%)": round(is_cagr * 100, 2),
            "OOS CAGR (%)": round(oos_cagr * 100, 2),
            "OOS / IS Ratio": round(oos_sharpe / is_sharpe, 2) if abs(is_sharpe) > 0.05 else 0.0,
        })

    return pd.DataFrame(rows)


def run_monte_carlo_stress_test(
    daily_returns: pd.Series,
    initial_capital: float = 100_000.0,
    n_sims: int = 300,
    horizon_days: int = 252,
    block_size: int = 5,
    seed: int = 123,
) -> Dict[str, object]:
    """
    Circular block-bootstrap Monte Carlo simulation to preserve volatility clustering
    and estimate forward 1-year tail risk (95% VaR, CVaR, P(DD > 20%)).
    """
    rng = np.random.default_rng(seed)
    rets = daily_returns.values
    n = len(rets)
    n_blocks = int(np.ceil(horizon_days / block_size))

    paths = np.zeros((n_sims, horizon_days + 1))
    paths[:, 0] = initial_capital
    max_dds = np.zeros(n_sims)

    for s in range(n_sims):
        sampled = []
        for _ in range(n_blocks):
            idx = rng.integers(0, max(1, n - block_size))
            sampled.append(rets[idx : idx + block_size])
        sim_ret = np.concatenate(sampled)[:horizon_days]
        eq = initial_capital * np.cumprod(1.0 + sim_ret)
        paths[s, 1:] = eq
        peak = np.maximum.accumulate(paths[s])
        max_dds[s] = float((paths[s] / peak - 1.0).min())

    terminal_vals = paths[:, -1]
    terminal_rets = (terminal_vals / initial_capital) - 1.0
    var_95 = float(np.percentile(terminal_rets, 5))
    cvar_95 = float(terminal_rets[terminal_rets <= var_95].mean()) if (terminal_rets <= var_95).any() else var_95

    return {
        "paths": paths,
        "p05": np.percentile(paths, 5, axis=0),
        "p50": np.percentile(paths, 50, axis=0),
        "p95": np.percentile(paths, 95, axis=0),
        "median_return": float(np.median(terminal_rets)),
        "var_95": var_95,
        "cvar_95": cvar_95,
        "prob_dd_20": float((max_dds <= -0.20).mean()),
    }
