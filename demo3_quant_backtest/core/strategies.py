from __future__ import annotations

import numpy as np
import pandas as pd

from .data_engine import MarketUniverse


def generate_multifactor_weights(
    universe: MarketUniverse,
    mom_window: int = 60,
    vol_window: int = 20,
    top_k: int = 4,
    rebalance_freq: int = 21,
) -> pd.DataFrame:
    """
    Generate target portfolio weights strictly at close[t] using only info <= t.
    Combines Momentum (trailing return) and Low-Volatility z-scores.
    """
    close = universe.close_px
    mask = universe.active_mask

    mom = close.pct_change(mom_window)
    daily_ret = close.pct_change()
    vol = daily_ret.rolling(vol_window).std() * np.sqrt(252)

    weights = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    current_w = pd.Series(0.0, index=close.columns)

    start_idx = max(mom_window, vol_window) + 1
    for i in range(start_idx, len(close)):
        if (i - start_idx) % rebalance_freq == 0:
            active_cols = mask.iloc[i]
            m_row = mom.iloc[i][active_cols].dropna()
            v_row = vol.iloc[i][active_cols].dropna()
            common = m_row.index.intersection(v_row.index)
            if len(common) >= top_k:
                m_z = (m_row[common] - m_row[common].mean()) / (m_row[common].std() + 1e-9)
                v_z = (v_row[common] - v_row[common].mean()) / (v_row[common].std() + 1e-9)
                score = 0.65 * m_z - 0.35 * v_z
                winners = score.nlargest(top_k).index
                new_w = pd.Series(0.0, index=close.columns)
                new_w[winners] = 1.0 / top_k
                current_w = new_w
        # Zero out delisted assets immediately
        current_w = current_w.where(mask.iloc[i], 0.0)
        if current_w.sum() > 0:
            current_w = current_w / current_w.sum()
        weights.iloc[i] = current_w

    return weights


def generate_earnings_car_weights(
    universe: MarketUniverse,
    surprise_threshold_pct: float = 5.0,
    hold_days: int = 10,
) -> pd.DataFrame:
    """
    Event-Driven Post-Earnings Drift (PEAD) Strategy:
    On earnings announcement at close[t], if EPS surprise >= threshold,
    allocate equal weight for `hold_days` (executed at open[t+1] by backtester).
    """
    close = universe.close_px
    mask = universe.active_mask
    events = universe.earnings_events

    active_positions = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    date_to_idx = {d: idx for idx, d in enumerate(close.index)}

    for _, ev in events.iterrows():
        if ev["eps_surprise_pct"] >= surprise_threshold_pct:
            d = ev["date"]
            tkr = ev["ticker"]
            if d in date_to_idx and tkr in active_positions.columns:
                idx = date_to_idx[d]
                end_idx = min(idx + hold_days, len(close))
                active_positions.iloc[idx:end_idx, active_positions.columns.get_loc(tkr)] = 1.0

    active_positions = active_positions.where(mask, 0.0)
    row_sums = active_positions.sum(axis=1)
    weights = active_positions.div(row_sums.replace(0.0, np.nan), axis=0).fillna(0.0)
    return weights
