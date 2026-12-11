"""Price data with a local CSV cache (data/ is git-ignored)."""
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

CACHE_DIR = Path(__file__).resolve().parents[2] / "data"


def load_prices(symbol: str, start: str, end: str | None = None, refresh: bool = False) -> pd.Series:
    """Return dividend/split-adjusted daily close prices for `symbol`."""
    CACHE_DIR.mkdir(exist_ok=True)
    cache = CACHE_DIR / f"{symbol}.csv"
    if cache.exists() and not refresh:
        s = pd.read_csv(cache, index_col=0, parse_dates=True).iloc[:, 0]
    else:
        df = yf.download(symbol, start="1990-01-01", auto_adjust=True, progress=False)
        if df.empty:
            raise RuntimeError(f"no data returned for {symbol}")
        s = df["Close"].squeeze().rename(symbol)
        s.to_csv(cache)
    s.index = pd.to_datetime(s.index)
    return s.loc[start:end].dropna().rename(symbol)


def load_panel(symbols: list[str], start: str, end: str | None = None, refresh: bool = False) -> pd.DataFrame:
    """Daily closes for several symbols, aligned on common trading days."""
    return pd.concat([load_prices(s, start, end, refresh) for s in symbols], axis=1).dropna()


def synthetic_leveraged(base: pd.Series, cash: pd.Series, leverage: float = 3.0,
                        expense: float = 0.0095, name: str = "TQQQ") -> pd.Series:
    """Daily-rebalanced leveraged ETF built from its index ETF.

    r = L * r_base - (L - 1) * r_cash - expense / 252. Used for history before the real
    fund existed; the real fund is spliced in from its first trading day.
    """
    rb = base.pct_change()
    rc = cash.reindex(base.index).pct_change().fillna(0.0)
    r = (leverage * rb - (leverage - 1) * rc - expense / 252).fillna(0.0)
    return (100 * (1 + r).cumprod()).rename(name)


def splice(synthetic: pd.Series, real: pd.Series) -> pd.Series:
    """Use `synthetic` before `real` starts and `real` returns afterwards (one continuous price)."""
    first = real.index[0]
    head = synthetic.loc[:first]
    tail_ret = real.pct_change().dropna()
    tail = head.iloc[-1] * (1 + tail_ret).cumprod()
    return pd.concat([head, tail]).rename(real.name)


def load_intraday(symbol: str, interval: str = "60m", refresh: bool = False) -> pd.DataFrame:
    """Regular-hours intraday bars (yfinance keeps ~730 days of 60m bars)."""
    CACHE_DIR.mkdir(exist_ok=True)
    cache = CACHE_DIR / f"{symbol}_{interval}.csv"
    if cache.exists() and not refresh:
        df = pd.read_csv(cache, index_col=0)
        df.index = pd.to_datetime(df.index, utc=True).tz_convert("America/New_York")
        return df
    df = yf.download(symbol, period="730d", interval=interval, auto_adjust=True, progress=False, prepost=False)
    if df.empty:
        raise RuntimeError(f"no intraday data for {symbol}")
    df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]
    df = df[["Open", "High", "Low", "Close", "Volume"]]
    df.to_csv(cache)
    return df
