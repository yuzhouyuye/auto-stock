"""Rebalance the IBKR PAPER account to today's strategy targets.

Timing matches the backtest: targets come from the last *completed* daily close, and
orders are market-on-close (MOC), so they fill at today's closing auction. Run it on a
trading day any time before ~15:45 New York time (pre-market is fine).

    uv run python scripts/rebalance.py              # preview only (read-only connection)
    uv run python scripts/rebalance.py --offline    # preview with a pretend account, no IBKR needed
    uv run python scripts/rebalance.py --execute    # place MOC orders on the paper account

Paper only: the connection refuses non-paper ports and non-"DU" accounts.
"""
import argparse
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from dotenv import load_dotenv

from auto_stock.data import load_universe
from auto_stock.live.plan import plan_orders
from auto_stock.targets import build_sleeves, portfolio_targets

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
NY = ZoneInfo("America/New_York")


def latest_targets(refresh: bool = True):
    px = load_universe("2007-05-30", refresh=refresh, verbose=False)
    today_ny = datetime.now(NY).date()
    px = px[px.index.date < today_ny]  # never use today's unfinished bar
    target, _ = portfolio_targets(px)
    asof = px.index[-1]
    w = target.loc[asof]
    w = w[w > 1e-6].round(4)
    prices = px.loc[asof].to_dict()
    sleeves = {n: s.loc[asof][s.loc[asof] > 1e-6].round(3).to_dict()
               for n, s in build_sleeves(px).items()}
    return asof, w.to_dict(), prices, sleeves


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true", help="place MOC orders on the paper account")
    ap.add_argument("--yes", action="store_true", help="skip the confirmation prompt (with --execute)")
    ap.add_argument("--offline", action="store_true", help="no IBKR: pretend account with --capital in cash")
    ap.add_argument("--capital", type=float, default=10_000.0)
    ap.add_argument("--budget", type=float, default=None,
                    help="manage only this many dollars of the account (e.g. 10000), default: whole account")
    ap.add_argument("--no-refresh", action="store_true", help="use cached prices")
    a = ap.parse_args()
    load_dotenv(ROOT / ".env")

    asof, targets, prices, sleeves = latest_targets(refresh=not a.no_refresh)
    print(f"signals as of close {asof.date()}  (orders fill at today's close, {datetime.now(NY):%Y-%m-%d} NY)")
    for n, w in sleeves.items():
        print(f"  {n:10s} {w}")
    print("  target   ", targets)

    if a.offline:
        nlv, positions, account = a.capital, {}, "OFFLINE"
        broker = None
    else:
        from auto_stock.live.ibkr import IBSettings, PaperBroker
        broker = PaperBroker(IBSettings.from_env(), readonly=not a.execute).__enter__()
        account, nlv, positions = broker.account, broker.net_liquidation(), broker.positions()
        if broker.open_orders():
            print(f"\n{len(broker.open_orders())} open order(s) already working; cancel them in IB Gateway first.")
            broker.__exit__(); return

    missing = {s for s in set(targets) | set(positions) if s not in prices}
    if missing:  # holdings outside the strategy universe: leave them alone
        print(f"\nnot managed by this strategy, left untouched: {sorted(missing)}")
        positions = {s: q for s, q in positions.items() if s not in missing}

    base = min(nlv, a.budget) if a.budget else nlv
    orders = plan_orders(targets, positions, prices, base)
    print(f"\naccount {account}  net liquidation ${nlv:,.2f}  strategy budget ${base:,.2f}  "
          f"positions {positions or '{}'}")
    if not orders:
        print("no orders needed (all positions within the 2% drift band)")
    for o in orders:
        print(f"  {o.action:4s} {o.quantity:>6d} {o.symbol:5s} ~${o.value:>11,.2f}  "
              f"weight {o.current_weight:6.1%} -> {o.target_weight:6.1%}")

    LOGS.mkdir(exist_ok=True)
    log = {"time": datetime.now(NY).isoformat(), "account": account, "asof": str(asof.date()),
           "net_liquidation": nlv, "budget": base, "positions": positions, "targets": targets,
           "orders": [o.__dict__ for o in orders], "executed": False}

    if a.execute and orders and broker is not None:
        if not a.yes and input("\nplace these MOC orders on the PAPER account? type yes: ").strip() != "yes":
            print("cancelled")
        else:
            trades = [broker.place_moc(o.symbol, o.action, o.quantity) for o in orders]
            broker.sleep(3)
            for t in trades:
                print(f"  {t.contract.symbol:5s} {t.order.action} {t.order.totalQuantity:g}: {t.orderStatus.status}")
            log["executed"] = True
            log["statuses"] = {t.contract.symbol: t.orderStatus.status for t in trades}
    elif orders and not a.execute:
        print("\npreview only. add --execute to place these as MOC orders on the paper account.")

    out = LOGS / f"rebalance_{datetime.now(NY):%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps(log, indent=2, default=str))
    if broker is not None:
        broker.__exit__()


if __name__ == "__main__":
    main()
