"""Daily price data with a local CSV cache (data/ is git-ignored)."""
from pathlib import Path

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
    return s.loc[start:end].dropna()
