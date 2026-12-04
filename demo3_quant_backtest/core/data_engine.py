from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple
import numpy as np
import pandas as pd


@dataclass
class MarketUniverse:
    open_px: pd.DataFrame
    close_px: pd.DataFrame
    volume: pd.DataFrame
    benchmark: pd.Series
    earnings_events: pd.DataFrame
    active_mask: pd.DataFrame  # False after delisting (survivorship-bias-free)
    metadata: pd.DataFrame


def generate_market_universe(seed: int = 42, n_days: int = 1260) -> MarketUniverse:
    """
    Generate a survivorship-bias-free multi-asset OHLCV + Earnings Event dataset
    with strict business-day calendar alignment.
    """
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end="2026-11-30", periods=n_days)

    specs = [
        ("NVDA_SIM", "Semiconductors", 0.24, 0.36, None),
        ("MSFT_SIM", "Software", 0.16, 0.22, None),
        ("AAPL_SIM", "Consumer Tech", 0.14, 0.21, None),
        ("JPM_SIM", "Financials", 0.11, 0.20, None),
        ("XOM_SIM", "Energy", 0.09, 0.24, None),
        ("LLY_SIM", "Healthcare", 0.17, 0.23, None),
        ("COST_SIM", "Consumer Staples", 0.13, 0.17, None),
        ("CAT_SIM", "Industrials", 0.11, 0.23, None),
        ("AMZN_SIM", "E-Commerce", 0.16, 0.28, None),
        ("GLD_SIM", "Commodities", 0.07, 0.14, None),
        ("DELIST_BIO", "Biotech (Delisted)", -0.18, 0.48, int(n_days * 0.62)),
        ("DELIST_RET", "Retail (Delisted)", -0.14, 0.38, int(n_days * 0.78)),
    ]

    # Market factor + benchmark SPY_SIM
    mkt_ret = rng.normal(0.10 / 252, 0.16 / np.sqrt(252), size=n_days)
    spy_close = 400.0 * np.cumprod(1.0 + mkt_ret)
    benchmark = pd.Series(spy_close, index=dates, name="SPY_SIM")

    open_dict: Dict[str, np.ndarray] = {}
    close_dict: Dict[str, np.ndarray] = {}
    vol_dict: Dict[str, np.ndarray] = {}
    mask_dict: Dict[str, np.ndarray] = {}
    event_rows = []

    for idx, (ticker, sector, drift, vol, delist_idx) in enumerate(specs):
        beta = 0.7 + 0.5 * (idx % 3) * 0.25
        idio = rng.normal((drift - beta * 0.10) / 252, vol / np.sqrt(252), size=n_days)
        ret = beta * mkt_ret + idio

        # Inject quarterly earnings shocks every ~63 trading days
        for q_day in range(60, n_days - 20, 63):
            if delist_idx is not None and q_day >= delist_idx - 5:
                continue
            surprise = rng.normal(0.02, 0.14)
            # Post-earnings drift over next 10 days (realistic PEAD alpha)
            drift_boost = np.clip(surprise * 0.035, -0.008, 0.008)
            ret[q_day + 1 : q_day + 11] += drift_boost
            event_rows.append({
                "date": dates[q_day],
                "ticker": ticker,
                "eps_surprise_pct": round(surprise * 100, 2),
            })

        close = 100.0 * np.cumprod(1.0 + ret)
        overnight_gap = rng.normal(0.0, 0.0025, size=n_days)
        open_px = np.roll(close, 1) * (1.0 + overnight_gap)
        open_px[0] = 100.0
        vol_arr = rng.integers(800_000, 6_000_000, size=n_days).astype(float)
        active = np.ones(n_days, dtype=bool)

        if delist_idx is not None:
            close[delist_idx:] = np.nan
            open_px[delist_idx:] = np.nan
            vol_arr[delist_idx:] = 0.0
            active[delist_idx:] = False

        open_dict[ticker] = open_px
        close_dict[ticker] = close
        vol_dict[ticker] = vol_arr
        mask_dict[ticker] = active

    meta_df = pd.DataFrame([
        {
            "Ticker": t,
            "Sector": s,
            "Status": "DELISTED" if d is not None else "ACTIVE",
            "Delist Date": dates[d].strftime("%Y-%m-%d") if d is not None else "—",
        }
        for t, s, _, _, d in specs
    ])

    return MarketUniverse(
        open_px=pd.DataFrame(open_dict, index=dates),
        close_px=pd.DataFrame(close_dict, index=dates),
        volume=pd.DataFrame(vol_dict, index=dates),
        benchmark=benchmark,
        earnings_events=pd.DataFrame(event_rows).sort_values("date").reset_index(drop=True),
        active_mask=pd.DataFrame(mask_dict, index=dates),
        metadata=meta_df,
    )
