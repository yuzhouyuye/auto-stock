"""The production strategy: one place that turns daily prices into portfolio target weights.

Both the backtest (scripts/run_portfolio.py) and the IBKR rebalancer use this, so what
trades on the paper account is exactly what was backtested.
"""
import pandas as pd

from .portfolio import PortfolioConfig, combine
from .sleeves import defensive_rotation, leveraged_trend, mean_reversion

# v2 (2026-12-11): mean reversion trades 3x ETFs, trend share 50%, portfolio brake off.
BUDGETS = {"trend_lev": 50, "mean_rev": 30, "defensive": 20}
MR_PARAMS = dict(rsi_entry=20, max_hold=10, trade_map={"SPY": "UPRO", "QQQ": "TQQQ"})
NO_BRAKE = dict(brake_dd=9.0)
SIGNAL_SYMBOLS = ["SPY", "QQQ", "TLT", "GLD", "BIL"]
TRADED_SYMBOLS = ["TQQQ", "UPRO", "TLT", "GLD", "BIL"]


def build_sleeves(px: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {
        "trend_lev": leveraged_trend(px),
        "mean_rev": mean_reversion(px, **MR_PARAMS),
        "defensive": defensive_rotation(px),
    }


def portfolio_targets(px: pd.DataFrame, sizing: str = "fixed") -> tuple[pd.DataFrame, dict]:
    """Target weights per date (decided at that date's close) for the production portfolio."""
    cfg = PortfolioConfig(budgets=BUDGETS, sizing=sizing, **NO_BRAKE)
    return combine(px, build_sleeves(px), cfg)
