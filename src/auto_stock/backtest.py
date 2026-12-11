"""Daily close-to-close backtest.

Timing: the signal is computed at the close of day t and traded at the close of day t+1
(one day of lag), so no future information leaks in. Costs are charged on every change
in exposure. A drawdown kill switch moves the portfolio to cash when equity falls more
than `max_drawdown` below its peak; it re-arms only on a fresh entry signal (signal
going 0 -> 1), with the peak reset to the equity at that point.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class BacktestResult:
    equity: pd.Series
    exposure: pd.Series
    trades: int
    kill_switch_trips: int

    def stats(self) -> dict:
        return performance_stats(self.equity, self.exposure, self.trades, self.kill_switch_trips)


def run_backtest(
    prices: pd.Series,
    signal: pd.Series,
    initial_capital: float = 1_000.0,
    cost_bps: float = 5.0,
    max_drawdown: float | None = 0.15,
    cash_returns: pd.Series | None = None,
) -> BacktestResult:
    prices = prices.dropna()
    signal = signal.reindex(prices.index).fillna(0.0)
    asset_ret = prices.pct_change().fillna(0.0).to_numpy()
    cash_ret = (
        cash_returns.reindex(prices.index).fillna(0.0).to_numpy()
        if cash_returns is not None
        else np.zeros(len(prices))
    )
    sig = signal.to_numpy()
    cost = cost_bps / 10_000

    equity = np.empty(len(prices))
    exposure = np.zeros(len(prices))
    eq, peak, pos = initial_capital, initial_capital, 0.0
    halted, trips, trades = False, 0, 0

    for t in range(len(prices)):
        # 1) P&L for today with the position held since yesterday's close
        eq *= 1 + pos * asset_ret[t] + (1 - pos) * cash_ret[t]
        peak = max(peak, eq)

        # 2) risk check at today's close
        if not halted and max_drawdown is not None and eq < peak * (1 - max_drawdown):
            halted, trips = True, trips + 1
        if halted and t > 0 and sig[t - 1] == 1.0 and (t < 2 or sig[t - 2] == 0.0):
            halted, peak = False, eq  # fresh entry signal re-arms the strategy

        # 3) trade at today's close toward yesterday's signal (one-day lag)
        target = 0.0 if (halted or t == 0) else sig[t - 1]
        if target != pos:
            eq -= eq * abs(target - pos) * cost
            trades += 1
            pos = target
        equity[t] = eq
        exposure[t] = pos

    idx = prices.index
    return BacktestResult(pd.Series(equity, idx), pd.Series(exposure, idx), trades, trips)


def performance_stats(equity: pd.Series, exposure: pd.Series, trades: int = 0, trips: int = 0) -> dict:
    rets = equity.pct_change().dropna()
    years = (equity.index[-1] - equity.index[0]).days / 365.25
    cagr = (equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1
    vol = rets.std() * np.sqrt(252)
    drawdown = equity / equity.cummax() - 1
    return {
        "final_equity": round(float(equity.iloc[-1]), 2),
        "cagr": round(float(cagr), 4),
        "volatility": round(float(vol), 4),
        "sharpe": round(float(rets.mean() / rets.std() * np.sqrt(252)), 2) if rets.std() > 0 else 0.0,
        "max_drawdown": round(float(drawdown.min()), 4),
        "time_in_market": round(float(exposure.mean()), 3),
        "trades": trades,
        "kill_switch_trips": trips,
    }
