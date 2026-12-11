import pytest

from auto_stock.live.ibkr import LiveAccountRefused, check_paper
from auto_stock.live.plan import plan_orders


def test_paper_guard_refuses_live_port_and_accounts():
    check_paper(4002, ["DU1234567"])
    check_paper(7497, ["DU1", "DU2"])
    with pytest.raises(LiveAccountRefused):
        check_paper(4001, ["DU1234567"])  # live gateway port
    with pytest.raises(LiveAccountRefused):
        check_paper(7496, ["DU1234567"])  # live TWS port
    with pytest.raises(LiveAccountRefused):
        check_paper(4002, ["U1234567"])   # live account id
    with pytest.raises(LiveAccountRefused):
        check_paper(4002, [])


def test_plan_from_cash():
    orders = plan_orders({"TQQQ": 0.5, "BIL": 0.5}, {}, {"TQQQ": 100.0, "BIL": 91.0}, 10_000)
    q = {o.symbol: (o.action, o.quantity) for o in orders}
    assert q == {"TQQQ": ("BUY", 49), "BIL": ("BUY", 54)}
    assert sum(o.value for o in orders) <= 10_000 * 0.99


def test_plan_sells_first_and_closes_positions():
    orders = plan_orders({"BIL": 1.0}, {"TQQQ": 50}, {"TQQQ": 100.0, "BIL": 91.0}, 10_000)
    assert orders[0].action == "SELL" and orders[0].symbol == "TQQQ" and orders[0].quantity == 50
    assert orders[1].action == "BUY" and orders[1].symbol == "BIL"


def test_plan_respects_drift_band():
    # 49.0% held vs 50% target: inside the 2% band, no trade
    orders = plan_orders({"TQQQ": 0.5, "BIL": 0.5}, {"TQQQ": 49, "BIL": 56}, {"TQQQ": 100.0, "BIL": 91.0}, 10_000)
    assert orders == []
