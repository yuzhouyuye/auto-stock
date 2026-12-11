"""Backtest the four-sleeve portfolio.

1. each daily sleeve alone (return space) + correlation matrix
2. intraday momentum sleeve on the ~2 years of hourly data yfinance offers
3. combined daily portfolio, share-level, at $10k and $1M

Usage: uv run python scripts/run_portfolio.py [--start 2008-01-01] [--sizing fixed|risk]
"""
import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from auto_stock.data import load_intraday, load_panel, load_prices, splice, synthetic_leveraged
from auto_stock.portfolio import PortfolioConfig, combine, drawdown, shadow_returns, simulate_shares, stats
from auto_stock.sleeves import defensive_rotation, intraday_momentum, leveraged_trend, mean_reversion

REPORTS = Path(__file__).resolve().parents[1] / "reports"
pd.set_option("display.width", 160)

# coordinator / user framework: 40 trend-leverage, 25 mean reversion, 15 intraday, 20 defensive.
# The intraday sleeve has only ~2y of data, so the long daily backtest renormalises the other three.
BUDGETS = {"trend_lev": 40, "mean_rev": 25, "defensive": 20}
# Per-sleeve drawdown kill switches tested badly (they sell trend sleeves near the bottom and
# sit out the rebound), so they are off by default; see the variants table.
KILL_TESTED = {"trend_lev": (0.50, 0.25), "mean_rev": (0.20, 0.10), "defensive": (0.20, 0.10)}
VARIANTS = {
    "40/25/20, no brake": dict(budgets=BUDGETS, brake_dd=9.0),
    "40/25/20, brake 25% (default)": dict(budgets=BUDGETS),
    "40/25/20, brake + kill switches": dict(budgets=BUDGETS, kill_switch=KILL_TESTED),
    "40/25/20, risk-budget sizing": dict(budgets=BUDGETS, sizing="risk", brake_dd=9.0),
    "60/20/20, no brake": dict(budgets={"trend_lev": 60, "mean_rev": 20, "defensive": 20}, brake_dd=9.0),
}


def build_prices(warm_start: str, refresh: bool) -> pd.DataFrame:
    px = load_panel(["SPY", "QQQ", "TLT", "GLD", "BIL"], warm_start, refresh=refresh)
    real = load_prices("TQQQ", warm_start, refresh=refresh)
    synth = synthetic_leveraged(px["QQQ"], px["BIL"])
    px["TQQQ"] = splice(synth, real).reindex(px.index)
    # sanity check of the synthetic series against the real fund
    both = pd.concat([synth.pct_change(), real.pct_change()], axis=1).dropna()
    print(f"synthetic vs real TQQQ daily-return correlation: {both.corr().iloc[0, 1]:.4f} "
          f"(real fund from {real.index[0].date()})")
    return px


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2008-01-01")
    ap.add_argument("--sizing", default="fixed", choices=["fixed", "risk"])
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    REPORTS.mkdir(exist_ok=True)

    px_all = build_prices("2007-05-30", a.refresh)
    sleeves_all = {
        "trend_lev": leveraged_trend(px_all),
        "mean_rev": mean_reversion(px_all),
        "defensive": defensive_rotation(px_all),
    }
    px = px_all.loc[a.start:]
    sleeves = {n: w.loc[a.start:] for n, w in sleeves_all.items()}

    # ---------------------------------------------------------------- 1. sleeves alone
    rets = pd.DataFrame({n: shadow_returns(px, w) for n, w in sleeves.items()})
    rets["SPY hold"] = px["SPY"].pct_change().fillna(0)
    rets["TQQQ hold"] = px["TQQQ"].pct_change().fillna(0)
    eq = (1 + rets).cumprod()
    t1 = pd.DataFrame({n: stats(eq[n]) for n in eq})
    t1.loc["time_in_mkt"] = [round(float((1 - w["BIL"]).mean()), 3) for w in sleeves.values()] + [1.0, 1.0]
    print(f"\n=== 1. sleeves alone, {px.index[0].date()} -> {px.index[-1].date()} ===")
    print(t1.to_string())
    print("\ndaily-return correlation")
    print(rets.corr().round(2).to_string())
    print("\nmonthly-return correlation")
    print(((1 + rets).resample("ME").prod() - 1).corr().round(2).to_string())

    # ---------------------------------------------------------------- 2. intraday
    bars = load_intraday("SPY", refresh=a.refresh)
    im = intraday_momentum(bars)
    im_ls = intraday_momentum(bars, allow_short=True)
    im_eq = pd.DataFrame({"long only": (1 + im["ret"]).cumprod(), "long/short": (1 + im_ls["ret"]).cumprod()})
    print(f"\n=== 2. intraday momentum (SPY hourly, {im.index[0].date()} -> {im.index[-1].date()}, 2bps/side) ===")
    print(pd.DataFrame({c: stats(im_eq[c]) for c in im_eq}).to_string())
    print(f"days traded (long only): {int((im['side'] != 0).sum())} / {len(im)}, "
          f"hit rate {((im['ret'] > 0) & (im['side'] != 0)).sum() / max((im['side'] != 0).sum(), 1):.1%}")

    # ---------------------------------------------------------------- 3. combined
    cfg = PortfolioConfig(budgets=BUDGETS, sizing=a.sizing)
    target, diag = combine(px, sleeves, cfg)
    print(f"\n=== 3. combined portfolio ({a.sizing} sizing), share-level with IBKR commissions ===")
    print("average sleeve allocation:", diag["alloc"].mean().round(3).to_dict())
    print(f"portfolio brake active {1 - diag['brake'].mean():.1%} of days; "
          f"sleeve kill switch off-days: {(1 - diag['switches']).sum().astype(int).to_dict()}")
    rows, curves = {}, {}
    for cap in (10_000, 1_000_000):
        r = simulate_shares(px, target, cap)
        s = stats(r.equity)
        s.update(final=round(float(r.equity.iloc[-1]), 0), orders=r.orders,
                 commissions=round(r.commissions, 0), comm_pct_of_start=round(r.commissions / cap, 4))
        rows[f"${cap:,.0f}"] = s
        curves[f"portfolio ${cap:,.0f}"] = r.equity / cap
    spy = px["SPY"] / px["SPY"].iloc[0]
    rows["SPY hold"] = stats(spy)
    print(pd.DataFrame(rows).to_string())

    yearly = pd.DataFrame({"portfolio $10k": curves["portfolio $10,000"], "SPY": spy}).resample("YE").last()
    yearly = yearly.pct_change().dropna()
    yearly.index = yearly.index.year
    print("\ncalendar-year returns\n", (yearly * 100).round(1).to_string())

    # ---------------------------------------------------------------- 4. variants
    var = {}
    for name, kw in VARIANTS.items():
        tgt, d = combine(px, sleeves, PortfolioConfig(**kw))
        st = stats(simulate_shares(px, tgt, 10_000).equity)
        st["brake_days"] = round(float(1 - d["brake"].mean()), 3)
        var[name] = st
    print("\n=== 4. variants ($10k, share-level) ===")
    print(pd.DataFrame(var).T.to_string())

    # ---------------------------------------------------------------- chart
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True, height_ratios=[3, 1])
    for n in ["trend_lev", "mean_rev", "defensive"]:
        a1.plot(eq[n], lw=0.9, alpha=0.7, label=f"sleeve: {n}")
    a1.plot(curves["portfolio $10,000"], lw=1.8, color="black", label="portfolio ($10k, share-level)")
    a1.plot(spy, lw=1.2, color="grey", ls="--", label="SPY buy & hold")
    a1.set_yscale("log"); a1.legend(fontsize=8); a1.grid(alpha=.3); a1.set_ylabel("growth of $1 (log)")
    a2.plot(drawdown(curves["portfolio $10,000"]), color="black", lw=1, label="portfolio")
    a2.plot(drawdown(spy), color="grey", lw=0.8, ls="--", label="SPY")
    a2.set_ylabel("drawdown"); a2.grid(alpha=.3); a2.legend(fontsize=8)
    fig.tight_layout()
    out = REPORTS / f"portfolio_{a.sizing}.png"
    fig.savefig(out, dpi=120)
    print(f"\nchart: {out}")


if __name__ == "__main__":
    main()
