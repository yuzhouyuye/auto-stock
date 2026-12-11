"""Combine sleeves into one portfolio and simulate it share by share.

Two layers:
1. `shadow_returns`: fast return-space backtest of a weight frame (bps costs). Used to
   size sleeves and drive the risk brakes, so those decisions never depend on the
   share-level simulation they feed.
2. `simulate_shares`: whole-share simulation at a given starting capital with an
   IBKR-style commission (USD 0.0035/share, min 0.35, max 1% of trade value) plus
   slippage, so $10k and $1M accounts can be compared.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd


def shadow_returns(px: pd.DataFrame, w: pd.DataFrame, cost_bps: float = 2.0) -> pd.Series:
    """Daily returns of holding yesterday's target weights, net of turnover costs."""
    w = w.reindex(px.index).fillna(0.0)
    held = w.shift(1).fillna(0.0)
    gross = (held * px.pct_change().fillna(0.0)).sum(axis=1)
    turnover = held.diff().abs().sum(axis=1).fillna(0.0)
    return gross - turnover * cost_bps / 10_000


def drawdown(equity: pd.Series) -> pd.Series:
    return equity / equity.cummax() - 1


def hysteresis_switch(dd: pd.Series, trip: float, reset: float) -> pd.Series:
    """1.0 while active, 0.0 after drawdown passes -`trip`, back to 1.0 once it recovers above -`reset`."""
    out, on = np.ones(len(dd)), True
    for i, x in enumerate(dd.to_numpy()):
        if on and x < -trip:
            on = False
        elif not on and x > -reset:
            on = True
        out[i] = on
    return pd.Series(out, index=dd.index)


@dataclass
class PortfolioConfig:
    budgets: dict                       # sleeve name -> share of capital (fixed) or of risk (risk)
    sizing: str = "fixed"               # "fixed" dollars or "risk" (inverse-vol risk budgets)
    vol_lookback: int = 126
    kill_switch: dict = field(default_factory=dict)  # sleeve -> (trip_dd, reset_dd)
    brake_dd: float = 0.25              # portfolio brake: halve exposure beyond this drawdown
    brake_reset: float = 0.10
    brake_scale: float = 0.5
    cash_sym: str = "BIL"
    cost_bps: float = 2.0


def combine(px: pd.DataFrame, sleeves: dict[str, pd.DataFrame], cfg: PortfolioConfig):
    """Return (portfolio target weights, diagnostics)."""
    rets = pd.DataFrame({n: shadow_returns(px, w, cfg.cost_bps) for n, w in sleeves.items()})
    names = list(sleeves)
    budgets = pd.Series({n: cfg.budgets[n] for n in names}, dtype=float)
    budgets /= budgets.sum()

    # monthly sleeve allocation (decided at month end, known at that close)
    month_end = px.index.to_series().groupby(px.index.to_period("M")).transform("max") == px.index
    if cfg.sizing == "risk":
        vol = rets.rolling(cfg.vol_lookback).std().clip(lower=1e-4)
        raw = (budgets / vol).div((budgets / vol).sum(axis=1), axis=0)
        alloc = raw.where(month_end).ffill().fillna(budgets)  # before enough history: fixed
    else:
        alloc = pd.DataFrame([budgets] * len(px), index=px.index)

    # per-sleeve kill switch on each sleeve's own shadow equity
    switches = pd.DataFrame(1.0, index=px.index, columns=names)
    for n, (trip, reset) in cfg.kill_switch.items():
        switches[n] = hysteresis_switch(drawdown((1 + rets[n]).cumprod()), trip, reset)
    alloc_live = alloc * switches

    # portfolio brake, driven by the un-braked combined shadow equity
    combo_ret = (alloc_live.shift(1).fillna(0) * rets).sum(axis=1)
    brake = hysteresis_switch(drawdown((1 + combo_ret).cumprod()), cfg.brake_dd, cfg.brake_reset)
    scale = brake.replace(0.0, cfg.brake_scale)

    target = sum(sleeves[n].reindex(px.index).fillna(0.0).mul(alloc_live[n] * scale, axis=0) for n in names)
    target[cfg.cash_sym] += 1 - target.sum(axis=1)  # anything unallocated goes to T-bills
    diag = {"sleeve_returns": rets, "alloc": alloc_live, "brake": brake, "switches": switches}
    return target, diag


def ibkr_commission(shares: np.ndarray, value: np.ndarray) -> np.ndarray:
    c = np.maximum(0.35, 0.0035 * np.abs(shares))
    c = np.minimum(c, 0.01 * np.abs(value))
    return np.where(shares != 0, c, 0.0)


@dataclass
class SimResult:
    equity: pd.Series
    commissions: float
    slippage: float
    orders: int


def simulate_shares(px: pd.DataFrame, target: pd.DataFrame, capital: float,
                    slippage_bps: float = 2.0, drift_band: float = 0.02) -> SimResult:
    """Whole-share simulation. Target weights from day t-1's close are traded at day t's
    close. A position is only resized when its weight differs from target by more than
    `drift_band` (or the target goes to/from zero), to avoid needless small orders."""
    target = target.reindex(px.index).fillna(0.0)
    P = px.to_numpy()
    T = target.shift(1).fillna(0.0).to_numpy()
    shares = np.zeros(px.shape[1])
    cash = capital
    eq = np.empty(len(px))
    comm_total = slip_total = 0.0
    orders = 0
    slip = slippage_bps / 10_000
    for t in range(len(px)):
        price = P[t]
        value = cash + shares @ price
        if t > 0:
            cur_w = shares * price / value
            tgt = T[t]
            need = (np.abs(tgt - cur_w) > drift_band) | ((tgt == 0) & (shares != 0)) | ((tgt > 0) & (shares == 0))
            if need.any():
                desired = np.floor(tgt * value * (1 - 2 * slip) / price)
                delta = np.where(need, desired - shares, 0.0)
                # sells first, then buys limited by available cash
                trade_val = delta * price
                comm = ibkr_commission(delta, trade_val)
                slp = np.abs(trade_val) * slip
                sells = delta < 0
                cash += -(trade_val[sells]).sum() - comm[sells].sum() - slp[sells].sum()
                shares[sells] += delta[sells]
                for i in np.where(delta > 0)[0]:
                    cost = trade_val[i] + comm[i] + slp[i]
                    if cost > cash:  # shrink the order to what cash allows
                        n = np.floor((cash - comm[i]) / (price[i] * (1 + slip)))
                        if n <= 0:
                            continue
                        delta[i] = n
                        trade_val[i] = n * price[i]
                        comm[i] = ibkr_commission(np.array([n]), np.array([trade_val[i]]))[0]
                        slp[i] = trade_val[i] * slip
                        cost = trade_val[i] + comm[i] + slp[i]
                    cash -= cost
                    shares[i] += delta[i]
                done = delta != 0
                comm_total += comm[done].sum()
                slip_total += slp[done].sum()
                orders += int(done.sum())
        eq[t] = cash + shares @ price
    return SimResult(pd.Series(eq, index=px.index), comm_total, slip_total, orders)


def stats(equity: pd.Series) -> dict:
    r = equity.pct_change().dropna()
    years = (equity.index[-1] - equity.index[0]).days / 365.25
    cagr = (equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1
    dd = drawdown(equity)
    yearly = equity.resample("YE").last().pct_change().dropna()
    return {
        "cagr": round(float(cagr), 4),
        "vol": round(float(r.std() * np.sqrt(252)), 4),
        "sharpe": round(float(r.mean() / r.std() * np.sqrt(252)), 2) if r.std() > 0 else 0.0,
        "max_dd": round(float(dd.min()), 4),
        "calmar": round(float(cagr / -dd.min()), 2) if dd.min() < 0 else np.nan,
        "worst_year": round(float(yearly.min()), 4) if len(yearly) else np.nan,
    }
