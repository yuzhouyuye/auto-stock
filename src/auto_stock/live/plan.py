"""Turn target weights + current holdings into whole-share orders (pure, no broker calls).

Same rules as the backtest's `simulate_shares`: a position is only resized when its
weight is off target by more than `drift_band`, or it must open or close.
"""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class PlannedOrder:
    symbol: str
    action: str        # "BUY" or "SELL"
    quantity: int
    price: float       # reference price used for sizing
    current_weight: float
    target_weight: float

    @property
    def value(self) -> float:
        return self.quantity * self.price


def plan_orders(targets: dict[str, float], positions: dict[str, float], prices: dict[str, float],
                net_liquidation: float, drift_band: float = 0.02, cash_buffer: float = 0.01,
                min_order_value: float = 25.0) -> list[PlannedOrder]:
    """Orders that move `positions` (shares) toward `targets` (weights of net liquidation).

    `cash_buffer` keeps a slice of equity unspent so close-price moves and commissions
    cannot push the account into margin. Symbols held but not in `targets` are sold.
    Sells come first in the returned list.
    """
    if net_liquidation <= 0:
        raise ValueError("net liquidation must be positive")
    investable = net_liquidation * (1 - cash_buffer)
    orders = []
    for sym in sorted(set(targets) | {s for s, q in positions.items() if q}):
        tgt = float(targets.get(sym, 0.0))
        held = float(positions.get(sym, 0.0))
        if sym not in prices or not prices[sym] > 0:
            raise ValueError(f"no price for {sym}")
        price = prices[sym]
        cur_w = held * price / net_liquidation
        must = (tgt == 0 and held != 0) or (tgt > 0 and held == 0)
        if not must and abs(tgt - cur_w) <= drift_band:
            continue
        desired = math.floor(tgt * investable / price)
        delta = int(desired - held)
        if delta == 0 or (abs(delta) * price < min_order_value and not (tgt == 0 and held != 0)):
            continue
        orders.append(PlannedOrder(sym, "BUY" if delta > 0 else "SELL", abs(delta), price, cur_w, tgt))
    return sorted(orders, key=lambda o: o.action != "SELL")
