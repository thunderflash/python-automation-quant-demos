from __future__ import annotations

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.backtester import run_rigorous_backtest
from core.data_engine import generate_market_universe
from core.metrics import (
    compute_drawdown_series,
    compute_institutional_metrics,
    compute_monthly_returns_matrix,
)
from core.strategies import generate_earnings_car_weights, generate_multifactor_weights
from core.validation import run_monte_carlo_stress_test, run_walk_forward_analysis

st.set_page_config(
    page_title="Zero-Leakage Quant Backtest & Attribution Workbench",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .kpi-card {
        background: #131A2A;
        border: 1px solid #243047;
        border-radius: 10px;
        padding: 14px 16px;
    }
    .kpi-label { color: #94A3B8; font-size: 0.78rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; }
    .kpi-value { color: #F8FAFC; font-size: 1.5rem; font-weight: 700; margin-top: 4px; }
    .kpi-sub { color: #00D4AA; font-size: 0.78rem; margin-top: 2px; }
    .contract-banner {
        background: linear-gradient(90deg, rgba(14,165,233,0.12) 0%, rgba(0,212,170,0.12) 100%);
        border: 1px solid rgba(56,189,248,0.35);
        border-radius: 10px;
        padding: 12px 18px;
        margin-bottom: 16px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(show_spinner=False)
def load_universe(seed: int = 42):
    return generate_market_universe(seed=seed, n_days=1260)


@st.cache_data(show_spinner=False)
def cached_backtest(
    strategy_name: str,
    params: tuple,
    initial_cap: float,
    slippage_bps: float,
    commission_bps: float,
    impact_coeff: float,
):
    uni = load_universe(42)
    if strategy_name.startswith("Multi-Factor"):
        mom_win, vol_win, top_k, rebal_freq = params
        weights = generate_multifactor_weights(
            uni,
            mom_window=mom_win,
            vol_window=vol_win,
            top_k=top_k,
            rebalance_freq=rebal_freq,
        )
    else:
        surprise_thresh, hold_days = params
        weights = generate_earnings_car_weights(
            uni,
            surprise_threshold_pct=surprise_thresh,
            hold_days=hold_days,
        )
    res = run_rigorous_backtest(
        universe=uni,
        target_weights=weights,
        initial_capital=initial_cap,
        slippage_bps=slippage_bps,
        commission_bps=commission_bps,
        impact_coeff=impact_coeff,
    )
    strat_m = compute_institutional_metrics(res.equity_curve, res.daily_returns, res.turnover, res.total_cost_dollars)
    bench_m = compute_institutional_metrics(res.benchmark_curve, res.benchmark_returns, pd.Series(0.0, index=res.turnover.index), 0.0)
    wfa_df = run_walk_forward_analysis(res.daily_returns, n_splits=4, is_ratio=0.7)
    mc = run_monte_carlo_stress_test(res.daily_returns, initial_capital=initial_cap, n_sims=300)
    return res, strat_m, bench_m, wfa_df, mc


universe = load_universe(42)

st.title("📈 Event-Driven & Multi-Factor Quant Backtest Workbench")
st.caption("Zero-Look-Ahead Execution (Signal close[t] → Fill open[t+1]) • Survivorship-Bias-Free Universe • Walk-Forward & Monte Carlo Stress Testing")

st.markdown(
    """
    <div class="contract-banner">
        <b>Zero-Leakage Execution Contract:</b> Signals are strictly computed at <code>close[t]</code> and executed at <code>open[t+1]</code>.
        Includes delisted assets (<code>DELIST_BIO</code>, <code>DELIST_RET</code>) to eliminate survivorship bias, plus fixed slippage, commissions, and √(Notional/ADV) market impact.
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.header("🎛️ Strategy & Execution")
    strategy_name = st.selectbox(
        "Select Strategy",
        ["Multi-Factor Rotation (Mom + Low-Vol)", "Event-Driven Earnings Drift (PEAD / CAR)"],
    )

    if strategy_name.startswith("Multi-Factor"):
        mom_win = st.slider("Momentum Lookback (Days)", 20, 180, 60, step=10)
        vol_win = st.slider("Volatility Window (Days)", 10, 90, 20, step=5)
        top_k = st.slider("Portfolio Concentration (Top-K)", 2, 8, 4)
        rebal_freq = st.slider("Rebalance Frequency (Days)", 5, 63, 21, step=5)
    else:
        surprise_thresh = st.slider("Min EPS Surprise (%)", 0.0, 20.0, 5.0, step=1.0)
        hold_days = st.slider("Post-Earnings Hold Window (Days)", 3, 25, 10)

    st.divider()
    st.subheader("💸 Cost & Friction Model")
    initial_cap = st.number_input("Initial Capital ($)", min_value=10_000, max_value=10_000_000, value=100_000, step=25_000)
    slippage_bps = st.slider("Slippage (bps)", 0.0, 30.0, 5.0, step=1.0)
    commission_bps = st.slider("Commission (bps)", 0.0, 15.0, 2.0, step=0.5)
    impact_coeff = st.slider("Market Impact Coeff", 0.0, 30.0, 10.0, step=1.0)
    show_naive = st.checkbox("Overlay Naive Look-Ahead Baseline (close[t] fill)", value=False)

if strategy_name.startswith("Multi-Factor"):
    strat_params = (mom_win, vol_win, top_k, rebal_freq)
else:
    strat_params = (surprise_thresh, hold_days)

res, strat_m, bench_m, wfa_df, mc = cached_backtest(
    strategy_name=strategy_name,
    params=strat_params,
    initial_cap=float(initial_cap),
    slippage_bps=slippage_bps,
    commission_bps=commission_bps,
    impact_coeff=impact_coeff,
)

c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.markdown(f'<div class="kpi-card"><div class="kpi-label">CAGR</div><div class="kpi-value">{strat_m["cagr"]*100:.2f}%</div><div class="kpi-sub">Bench: {bench_m["cagr"]*100:.2f}%</div></div>', unsafe_allow_html=True)
c2.markdown(f'<div class="kpi-card"><div class="kpi-label">Sharpe Ratio</div><div class="kpi-value">{strat_m["sharpe"]:.2f}</div><div class="kpi-sub">Bench: {bench_m["sharpe"]:.2f}</div></div>', unsafe_allow_html=True)
c3.markdown(f'<div class="kpi-card"><div class="kpi-label">Sortino / Calmar</div><div class="kpi-value">{strat_m["sortino"]:.2f} / {strat_m["calmar"]:.2f}</div><div class="kpi-sub">Downside-adjusted</div></div>', unsafe_allow_html=True)
c4.markdown(f'<div class="kpi-card"><div class="kpi-label">Max Drawdown</div><div class="kpi-value" style="color:#EF4444;">{strat_m["max_drawdown"]*100:.2f}%</div><div class="kpi-sub">Duration: {int(strat_m["max_dd_duration"])}d</div></div>', unsafe_allow_html=True)
c5.markdown(f'<div class="kpi-card"><div class="kpi-label">Win Rate / PF</div><div class="kpi-value">{strat_m["win_rate"]*100:.1f}% / {strat_m["profit_factor"]:.2f}</div><div class="kpi-sub">Payoff: {strat_m["payoff_ratio"]:.2f}x</div></div>', unsafe_allow_html=True)
c6.markdown(f'<div class="kpi-card"><div class="kpi-label">Ann. Turnover</div><div class="kpi-value">{strat_m["ann_turnover"]*100:.0f}%</div><div class="kpi-sub">Costs: ${strat_m["total_costs"]:,.0f}</div></div>', unsafe_allow_html=True)

st.write("")

tab1, tab2, tab3, tab4 = st.tabs([
    "📉 Equity & Drawdown",
    "🗓️ Monthly Heatmap & Attribution",
    "🧪 Walk-Forward & Monte Carlo",
    "🧬 Universe & Data Hygiene",
])

with tab1:
    fig_eq = go.Figure()
    fig_eq.add_trace(go.Scatter(x=res.equity_curve.index, y=res.equity_curve.values, name="Strategy (Zero-Leakage)", line=dict(color="#00D4AA", width=2.4)))
    fig_eq.add_trace(go.Scatter(x=res.benchmark_curve.index, y=res.benchmark_curve.values, name="Benchmark (SPY_SIM)", line=dict(color="#64748B", width=1.8, dash="dot")))
    if show_naive:
        fig_eq.add_trace(go.Scatter(x=res.naive_biased_curve.index, y=res.naive_biased_curve.values, name="Naive Look-Ahead (Biased)", line=dict(color="#F59E0B", width=1.6, dash="dash")))

    fig_eq.update_layout(
        title="Cumulative Portfolio Equity ($)",
        template="plotly_dark",
        paper_bgcolor="#0B0F19",
        plot_bgcolor="#131A2A",
        height=390,
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    st.plotly_chart(fig_eq, use_container_width=True)

    dd_strat = compute_drawdown_series(res.equity_curve) * 100
    dd_bench = compute_drawdown_series(res.benchmark_curve) * 100
    fig_dd = go.Figure()
    fig_dd.add_trace(go.Scatter(x=dd_strat.index, y=dd_strat.values, name="Strategy DD (%)", fill="tozeroy", line=dict(color="#EF4444", width=1.5), fillcolor="rgba(239,68,68,0.22)"))
    fig_dd.add_trace(go.Scatter(x=dd_bench.index, y=dd_bench.values, name="Benchmark DD (%)", line=dict(color="#94A3B8", width=1.2, dash="dot")))
    fig_dd.update_layout(
        title="Underwater Drawdown Curve (%)",
        template="plotly_dark",
        paper_bgcolor="#0B0F19",
        plot_bgcolor="#131A2A",
        height=270,
        hovermode="x unified",
    )
    st.plotly_chart(fig_dd, use_container_width=True)

with tab2:
    monthly_mat = compute_monthly_returns_matrix(res.daily_returns) * 100
    fig_hm = px.imshow(
        monthly_mat,
        text_auto=".1f",
        color_continuous_scale="RdYlGn",
        color_continuous_midpoint=0.0,
        title="Monthly Returns Heatmap (%)",
        template="plotly_dark",
        aspect="auto",
    )
    fig_hm.update_layout(paper_bgcolor="#0B0F19", plot_bgcolor="#131A2A", height=350)
    st.plotly_chart(fig_hm, use_container_width=True)

    col_a, col_b = st.columns(2)
    with col_a:
        fig_hist = px.histogram(
            res.daily_returns[res.daily_returns != 0] * 100,
            nbins=50,
            title="Active Daily Return Distribution (%)",
            template="plotly_dark",
            color_discrete_sequence=["#38BDF8"],
        )
        fig_hist.update_layout(paper_bgcolor="#0B0F19", plot_bgcolor="#131A2A", showlegend=False, height=300)
        st.plotly_chart(fig_hist, use_container_width=True)
    with col_b:
        cum_costs = res.tx_costs.cumsum()
        fig_cost = px.area(
            x=cum_costs.index,
            y=cum_costs.values,
            title="Cumulative Execution Friction (Slippage + Commission + Impact $)",
            template="plotly_dark",
            color_discrete_sequence=["#F59E0B"],
        )
        fig_cost.update_layout(paper_bgcolor="#0B0F19", plot_bgcolor="#131A2A", xaxis_title="Date", yaxis_title="Cumulative Cost ($)", height=300)
        st.plotly_chart(fig_cost, use_container_width=True)

with tab3:
    st.subheader("1. Out-of-Sample Walk-Forward Analysis (4 Rolling Folds)")
    col_w1, col_w2 = st.columns([1.2, 1])
    with col_w1:
        st.dataframe(wfa_df, use_container_width=True, hide_index=True)
    with col_w2:
        fig_wfa = go.Figure()
        fig_wfa.add_trace(go.Bar(name="In-Sample Sharpe", x=wfa_df["Fold"], y=wfa_df["IS Sharpe"], marker_color="#38BDF8"))
        fig_wfa.add_trace(go.Bar(name="Out-of-Sample Sharpe", x=wfa_df["Fold"], y=wfa_df["OOS Sharpe"], marker_color="#00D4AA"))
        fig_wfa.update_layout(barmode="group", title="IS vs. OOS Sharpe Stability", template="plotly_dark", paper_bgcolor="#0B0F19", plot_bgcolor="#131A2A", height=280)
        st.plotly_chart(fig_wfa, use_container_width=True)

    st.subheader("2. Block-Bootstrap Monte Carlo Stress Test (300 Paths, 1-Year Forward)")
    mc1, mc2, mc3, mc4 = st.columns(4)
    mc1.metric("Median 1Y Return", f"{mc['median_return']*100:.2f}%")
    mc2.metric("95% 1Y VaR", f"{mc['var_95']*100:.2f}%")
    mc3.metric("95% 1Y CVaR (Expected Shortfall)", f"{mc['cvar_95']*100:.2f}%")
    mc4.metric("Prob(Max DD > 20%)", f"{mc['prob_dd_20']*100:.1f}%")

    x_days = np.arange(len(mc["p50"]))
    fig_mc = go.Figure()
    fig_mc.add_trace(go.Scatter(x=x_days, y=mc["p95"], name="95th Percentile", line=dict(color="#00D4AA", dash="dot")))
    fig_mc.add_trace(go.Scatter(x=x_days, y=mc["p50"], name="Median (50th)", line=dict(color="#38BDF8", width=2.5)))
    fig_mc.add_trace(go.Scatter(x=x_days, y=mc["p05"], name="5th Percentile (Tail Risk)", line=dict(color="#EF4444", dash="dot"), fill="tonexty", fillcolor="rgba(56,189,248,0.10)"))
    fig_mc.update_layout(title="Monte Carlo Forward Equity Fan Chart (252 Trading Days)", template="plotly_dark", paper_bgcolor="#0B0F19", plot_bgcolor="#131A2A", height=320)
    st.plotly_chart(fig_mc, use_container_width=True)

with tab4:
    col_u1, col_u2 = st.columns(2)
    with col_u1:
        st.subheader("Survivorship-Bias-Free Universe")
        st.dataframe(universe.metadata, use_container_width=True, hide_index=True)
    with col_u2:
        st.subheader("Corporate Earnings Event Feed (Sample)")
        st.dataframe(universe.earnings_events.tail(20), use_container_width=True, hide_index=True)
