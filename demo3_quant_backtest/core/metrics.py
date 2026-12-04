from __future__ import annotations

from typing import Dict
import numpy as np
import pandas as pd


def compute_drawdown_series(equity: pd.Series) -> pd.Series:
    rolling_max = equity.cummax()
    return (equity / rolling_max) - 1.0


def compute_max_drawdown_duration(dd: pd.Series) -> int:
    """Return longest drawdown duration in trading days."""
    is_in_dd = dd < 0
    max_dur = 0
    cur_dur = 0
    for val in is_in_dd:
        if val:
            cur_dur += 1
            if cur_dur > max_dur:
                max_dur = cur_dur
        else:
            cur_dur = 0
    return max_dur


def compute_institutional_metrics(
    equity: pd.Series,
    daily_returns: pd.Series,
    turnover: pd.Series,
    total_costs: float,
    risk_free_rate: float = 0.02,
) -> Dict[str, float]:
    n_days = max(len(daily_returns), 1)
    years = n_days / 252.0
    total_ret = float(equity.iloc[-1] / equity.iloc[0] - 1.0)
    cagr = float((equity.iloc[-1] / equity.iloc[0]) ** (1.0 / max(years, 1e-6)) - 1.0)
    ann_vol = float(daily_returns.std() * np.sqrt(252))

    rf_daily = risk_free_rate / 252.0
    excess = daily_returns - rf_daily
    sharpe = float((excess.mean() / (daily_returns.std() + 1e-12)) * np.sqrt(252))

    downside = excess[excess < 0]
    downside_std = float(np.sqrt((downside ** 2).mean())) if len(downside) > 0 else 1e-12
    sortino = float((excess.mean() / (downside_std + 1e-12)) * np.sqrt(252))

    dd = compute_drawdown_series(equity)
    max_dd = float(dd.min())
    max_dd_dur = compute_max_drawdown_duration(dd)
    calmar = float(cagr / abs(max_dd)) if abs(max_dd) > 1e-9 else 0.0

    active_days = daily_returns[daily_returns != 0]
    wins = active_days[active_days > 0]
    losses = active_days[active_days < 0]
    win_rate = float(len(wins) / len(active_days)) if len(active_days) > 0 else 0.0
    profit_factor = float(wins.sum() / abs(losses.sum())) if abs(losses.sum()) > 1e-12 else 0.0
    payoff_ratio = float(wins.mean() / abs(losses.mean())) if len(wins) > 0 and len(losses) > 0 else 0.0

    ann_turnover = float(turnover.mean() * 252.0)

    return {
        "total_return": total_ret,
        "cagr": cagr,
        "ann_vol": ann_vol,
        "sharpe": sharpe,
        "sortino": sortino,
        "calmar": calmar,
        "max_drawdown": max_dd,
        "max_dd_duration": float(max_dd_dur),
        "ann_turnover": ann_turnover,
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "payoff_ratio": payoff_ratio,
        "total_costs": total_costs,
    }


def compute_monthly_returns_matrix(daily_returns: pd.Series) -> pd.DataFrame:
    """Return Year x Month matrix of compounded monthly returns."""
    monthly = (1.0 + daily_returns).resample("ME").prod() - 1.0
    df = pd.DataFrame({
        "Year": monthly.index.year,
        "Month": monthly.index.month,
        "Return": monthly.values,
    })
    pivot = df.pivot(index="Year", columns="Month", values="Return")
    month_names = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
                   7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}
    pivot = pivot.rename(columns=month_names)
    return pivot
