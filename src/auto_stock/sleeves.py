"""The four strategy sleeves.

Every daily sleeve returns a DataFrame of target weights (rows: dates, columns: tickers,
each row sums to <= 1). Weights are decided at the close of the row's date; the engines
trade them one day later, so there is no look-ahead.
"""
import numpy as np
import pandas as pd

from .strategy import rsi


def leveraged_trend(px: pd.DataFrame, signal_sym="QQQ", lev_sym="TQQQ", cash_sym="BIL",
                    window=200, band=0.0) -> pd.DataFrame:
    """Hold the 3x ETF while the index ETF closes above its SMA (with an optional
    hysteresis band to cut whipsaws), otherwise T-bills."""
    p = px[signal_sym]
    sma = p.rolling(window).mean()
    state, on = [], False
    for price, m in zip(p, sma):
        if np.isnan(m):
            on = False
        elif not on and price > m * (1 + band):
            on = True
        elif on and price < m * (1 - band):
            on = False
        state.append(on)
    on = pd.Series(state, index=px.index, dtype=float)
    w = pd.DataFrame(0.0, index=px.index, columns=px.columns)
    w[lev_sym] = on
    w[cash_sym] = 1 - on
    return w


def mean_reversion(px: pd.DataFrame, symbols=("SPY", "QQQ"), cash_sym="BIL", rsi_entry=10.0,
                   trend_window=200, exit_window=5, max_hold=5,
                   trade_map: dict | None = None) -> pd.DataFrame:
    """Buy an uptrending ETF after a sharp short-term dip (RSI(2) below `rsi_entry`,
    close above its 200-day SMA). Exit when it closes above its 5-day SMA or after
    `max_hold` days. Each symbol gets an equal slice; idle slices sit in T-bills.
    `trade_map` trades a different (e.g. leveraged) ETF on a symbol's signal,
    such as {"SPY": "UPRO", "QQQ": "TQQQ"}."""
    trade_map = trade_map or {}
    w = pd.DataFrame(0.0, index=px.index, columns=px.columns)
    slice_ = 1.0 / len(symbols)
    for sym in symbols:
        p = px[sym]
        r = rsi(p, 2)
        trend = p.rolling(trend_window).mean()
        fast = p.rolling(exit_window).mean()
        held, days = False, 0
        pos = np.zeros(len(p))
        for t in range(len(p)):
            if held:
                days += 1
                if p.iloc[t] > fast.iloc[t] or days >= max_hold:
                    held = False
            elif r.iloc[t] < rsi_entry and p.iloc[t] > trend.iloc[t]:
                held, days = True, 0
            pos[t] = held
        w[trade_map.get(sym, sym)] += pos * slice_
    w[cash_sym] = 1 - w.drop(columns=cash_sym).sum(axis=1)
    return w


def defensive_rotation(px: pd.DataFrame, universe=("TLT", "GLD", "BIL"), lookback=126,
                       cash_sym="BIL") -> pd.DataFrame:
    """At each month end hold the asset in `universe` with the best `lookback`-day return;
    if nothing beats T-bills, hold T-bills."""
    mom = px[list(universe)].pct_change(lookback)
    month_end = px.index.to_series().groupby(px.index.to_period("M")).transform("max") == px.index
    w = pd.DataFrame(np.nan, index=px.index, columns=px.columns)
    for d in px.index[month_end]:
        m = mom.loc[d]
        row = pd.Series(0.0, index=px.columns)
        if m.isna().any():
            row[cash_sym] = 1.0
        else:
            best = m.idxmax()
            row[best if m[best] > m[cash_sym] else cash_sym] = 1.0
        w.loc[d] = row
    w = w.ffill().fillna(0.0)
    w.loc[w.sum(axis=1) == 0, cash_sym] = 1.0
    return w


# ---------------------------------------------------------------- intraday sleeve
def intraday_momentum(bars: pd.DataFrame, cost_bps=2.0, allow_short=False) -> pd.DataFrame:
    """Gao-Han-Li-Zhou style intraday momentum on hourly bars.

    Signal: return from the prior day's close to the close of the 10:30 bar (first hour).
    Trade: enter at the open of the last bar (15:30) in the signal's direction, exit at
    the 16:00 close. Flat overnight. Returns one row per day with the day's return.
    """
    df = bars.copy()
    df["date"] = df.index.date
    out = []
    prev_close = None
    for d, g in df.groupby("date"):
        g = g.sort_index()
        if len(g) < 7 or prev_close is None:
            prev_close = g["Close"].iloc[-1]
            continue
        first_hour = g["Close"].iloc[0] / prev_close - 1
        last = g.iloc[-1]
        last_ret = last["Close"] / last["Open"] - 1
        side = np.sign(first_hour) if allow_short else float(first_hour > 0)
        ret = side * last_ret - abs(side) * 2 * cost_bps / 10_000
        out.append({"date": pd.Timestamp(d), "signal": first_hour, "side": side, "ret": ret})
        prev_close = g["Close"].iloc[-1]
    return pd.DataFrame(out).set_index("date")
