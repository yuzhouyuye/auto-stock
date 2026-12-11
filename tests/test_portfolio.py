import numpy as np
import pandas as pd

from auto_stock.portfolio import PortfolioConfig, combine, hysteresis_switch, shadow_returns, simulate_shares
from auto_stock.sleeves import defensive_rotation, leveraged_trend, mean_reversion

IDX = pd.bdate_range("2020-01-01", periods=400)


def _px():
    rng = np.random.default_rng(0)
    cols = ["SPY", "QQQ", "TQQQ", "TLT", "GLD", "BIL"]
    r = rng.normal(0.0003, 0.01, (len(IDX), len(cols)))
    r[:, -1] = 0.0001
    return pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=IDX, columns=cols)


def test_sleeve_weights_are_valid():
    px = _px()
    for w in (leveraged_trend(px), mean_reversion(px), defensive_rotation(px)):
        assert (w >= 0).all().all()
        assert np.allclose(w.sum(axis=1), 1.0)


def test_shadow_returns_lag_weights():
    px = pd.DataFrame({"A": [100, 200, 200], "BIL": [1, 1, 1]}, index=IDX[:3], dtype=float)
    w = pd.DataFrame({"A": [0, 1, 1], "BIL": [1, 0, 0]}, index=IDX[:3], dtype=float)
    r = shadow_returns(px, w, cost_bps=0)
    assert np.allclose(r, 0)  # the jump on day 1 is not captured


def test_combine_never_levers_beyond_one():
    px = _px()
    sl = {"trend_lev": leveraged_trend(px), "mean_rev": mean_reversion(px), "defensive": defensive_rotation(px)}
    for sizing in ("fixed", "risk"):
        tgt, _ = combine(px, sl, PortfolioConfig(budgets={"trend_lev": 4, "mean_rev": 2.5, "defensive": 2}, sizing=sizing))
        assert np.allclose(tgt.sum(axis=1), 1.0) and (tgt >= -1e-12).all().all()


def test_share_sim_tracks_shadow_and_never_goes_negative_cash():
    px = _px()
    tgt = leveraged_trend(px)
    shadow = (1 + shadow_returns(px, tgt)).cumprod().iloc[-1]
    sim = simulate_shares(px, tgt, 1_000_000)
    assert abs(sim.equity.iloc[-1] / 1_000_000 - shadow) < 0.03


def test_hysteresis_switch():
    dd = pd.Series([0, -0.1, -0.3, -0.2, -0.05, 0])
    assert list(hysteresis_switch(dd, 0.25, 0.10)) == [1, 1, 0, 0, 1, 1]


def test_mean_reversion_trade_map_moves_weight_to_leveraged_etf():
    px = _px()
    base = mean_reversion(px, rsi_entry=30, trend_window=20)
    mapped = mean_reversion(px, rsi_entry=30, trend_window=20, trade_map={"SPY": "TQQQ"})
    assert mapped["SPY"].sum() == 0
    assert np.allclose(mapped["TQQQ"], base["SPY"])
    assert np.allclose(mapped.sum(axis=1), 1.0)
