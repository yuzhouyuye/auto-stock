"""Signal generation. A signal is the target exposure (0..1) decided at a day's close."""
import pandas as pd


def sma_trend(prices: pd.Series, window: int = 200) -> pd.Series:
    """Hold the asset while its close is above its `window`-day moving average, else cash."""
    sma = prices.rolling(window).mean()
    signal = (prices > sma).astype(float)
    signal[sma.isna()] = 0.0
    return signal


def buy_and_hold(prices: pd.Series) -> pd.Series:
    return pd.Series(1.0, index=prices.index)
