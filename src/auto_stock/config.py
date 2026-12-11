"""Strategy and risk settings. No credentials live here: broker settings come from env vars."""
from dataclasses import dataclass


@dataclass(frozen=True)
class BacktestConfig:
    symbol: str = "SPY"            # risk asset
    cash_symbol: str | None = None  # e.g. "BIL" to park cash in T-bills; None = 0% cash return
    start: str = "2005-01-01"
    end: str | None = None
    initial_capital: float = 1_000.0
    sma_window: int = 200          # trend filter length (trading days)
    cost_bps: float = 5.0          # commission + slippage per side, in basis points
    max_drawdown: float = 0.15     # portfolio kill switch: go to cash beyond this drawdown
