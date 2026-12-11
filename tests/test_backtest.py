import numpy as np
import pandas as pd

from auto_stock.backtest import run_backtest
from auto_stock.strategy import sma_trend


def _prices(values):
    return pd.Series(values, index=pd.bdate_range("2020-01-01", periods=len(values)), dtype=float)


def test_buy_and_hold_no_cost_matches_price():
    p = _prices([100, 110, 121, 133.1])
    sig = pd.Series(1.0, index=p.index)
    r = run_backtest(p, sig, initial_capital=100, cost_bps=0, max_drawdown=None)
    # enters at close of day 1 (one-day lag), so captures 110 -> 133.1
    assert np.isclose(r.equity.iloc[-1], 100 * 133.1 / 110)


def test_signal_is_lagged_no_lookahead():
    p = _prices([100, 200, 200])  # the jump happens on day 1
    sig = pd.Series([0.0, 1.0, 1.0], index=p.index)  # signal "knows" on day 1
    r = run_backtest(p, sig, initial_capital=100, cost_bps=0, max_drawdown=None)
    assert np.isclose(r.equity.iloc[-1], 100)  # must not capture the jump


def test_kill_switch_goes_to_cash():
    p = _prices([100, 100, 90, 80, 70, 60])
    sig = pd.Series(1.0, index=p.index)
    r = run_backtest(p, sig, initial_capital=100, cost_bps=0, max_drawdown=0.15)
    assert r.kill_switch_trips == 1
    assert r.exposure.iloc[-1] == 0.0
    assert r.equity.iloc[-1] == r.equity.iloc[3]  # flat after tripping at day 3 (-20%)


def test_sma_trend_zero_during_warmup():
    p = _prices(range(1, 11))
    s = sma_trend(p, window=5)
    assert (s.iloc[:4] == 0).all() and (s.iloc[4:] == 1).all()
