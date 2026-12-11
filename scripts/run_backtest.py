"""Run the SPY 200-day trend backtest against buy-and-hold and save a chart.

Usage:  uv run python scripts/run_backtest.py [--symbol SPY] [--start 2005-01-01] [--capital 1000]
"""
import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from auto_stock.backtest import run_backtest
from auto_stock.config import BacktestConfig
from auto_stock.data import load_prices
from auto_stock.strategy import buy_and_hold, sma_trend

REPORTS = Path(__file__).resolve().parents[1] / "reports"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--symbol", default="SPY")
    p.add_argument("--cash-symbol", default=None, help="e.g. BIL to earn T-bill yield when out of market")
    p.add_argument("--start", default="2005-01-01")
    p.add_argument("--capital", type=float, default=1_000.0)
    p.add_argument("--sma", type=int, default=200)
    p.add_argument("--refresh", action="store_true", help="re-download prices")
    a = p.parse_args()
    cfg = BacktestConfig(symbol=a.symbol, cash_symbol=a.cash_symbol, start=a.start,
                         initial_capital=a.capital, sma_window=a.sma)

    # load extra history so the SMA is warm on the first backtest day
    warm = (pd.Timestamp(cfg.start) - pd.Timedelta(days=int(cfg.sma_window * 1.6))).strftime("%Y-%m-%d")
    full = load_prices(cfg.symbol, warm, cfg.end, refresh=a.refresh)
    signal = sma_trend(full, cfg.sma_window).loc[cfg.start:]
    prices = full.loc[cfg.start:]
    cash_ret = None
    if cfg.cash_symbol:
        cash_ret = load_prices(cfg.cash_symbol, cfg.start, cfg.end, refresh=a.refresh).pct_change()

    runs = {
        f"{cfg.symbol} buy & hold": run_backtest(prices, buy_and_hold(prices), cfg.initial_capital,
                                                 cfg.cost_bps, max_drawdown=None),
        f"SMA{cfg.sma_window} trend": run_backtest(prices, signal, cfg.initial_capital, cfg.cost_bps,
                                                   max_drawdown=None, cash_returns=cash_ret),
        f"SMA{cfg.sma_window} trend + {cfg.max_drawdown:.0%} kill switch": run_backtest(
            prices, signal, cfg.initial_capital, cfg.cost_bps, cfg.max_drawdown, cash_ret),
    }

    table = pd.DataFrame({name: r.stats() for name, r in runs.items()})
    print(f"\n{cfg.symbol}  {prices.index[0].date()} -> {prices.index[-1].date()}  capital ${cfg.initial_capital:,.0f}\n")
    print(table.to_string())

    REPORTS.mkdir(exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True, height_ratios=[3, 1])
    for name, r in runs.items():
        ax1.plot(r.equity, label=name, lw=1.2)
        ax2.plot(r.equity / r.equity.cummax() - 1, lw=1)
    ax1.set_yscale("log"); ax1.set_ylabel("equity ($, log)"); ax1.legend(); ax1.grid(alpha=.3)
    ax2.axhline(-cfg.max_drawdown, color="red", ls="--", lw=.8); ax2.set_ylabel("drawdown"); ax2.grid(alpha=.3)
    fig.tight_layout()
    out = REPORTS / f"backtest_{cfg.symbol}.png"
    fig.savefig(out, dpi=120)
    table.to_csv(REPORTS / f"backtest_{cfg.symbol}.csv")
    print(f"\nchart: {out}")


if __name__ == "__main__":
    main()
