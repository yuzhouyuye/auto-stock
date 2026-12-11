"""Signals and indicators. A signal is the target exposure decided at a day's close."""
import pandas as pd


def sma_trend(prices: pd.Series, window: int = 200) -> pd.Series:
    """Hold the asset while its close is above its `window`-day moving average, else cash."""
    sma = prices.rolling(window).mean()
    signal = (prices > sma).astype(float)
    signal[sma.isna()] = 0.0
    return signal


def buy_and_hold(prices: pd.Series) -> pd.Series:
    return pd.Series(1.0, index=prices.index)


def rsi(prices: pd.Series, window: int = 2) -> pd.Series:
    """Wilder RSI."""
    d = prices.diff()
    up = d.clip(lower=0).ewm(alpha=1 / window, adjust=False).mean()
    down = (-d.clip(upper=0)).ewm(alpha=1 / window, adjust=False).mean()
    return 100 - 100 / (1 + up / down)
