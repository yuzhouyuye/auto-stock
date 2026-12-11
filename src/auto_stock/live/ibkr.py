"""Interactive Brokers connection for the PAPER account only.

Connection settings come from environment variables (see .env.example); nothing secret
is stored in code. Login happens in IB Gateway / TWS itself, never here.

Two independent guards refuse anything that is not a paper account:
1. the API port must be a paper port (4002 IB Gateway, 7497 TWS);
2. every account the session manages must be a paper account (id starting with "DU").
There is deliberately no switch to turn these off.
"""
import os
from dataclasses import dataclass

from ib_async import IB, Order, Stock

PAPER_PORTS = {4002, 7497}


class LiveAccountRefused(RuntimeError):
    pass


@dataclass(frozen=True)
class IBSettings:
    host: str = "127.0.0.1"
    port: int = 4002
    client_id: int = 17

    @classmethod
    def from_env(cls) -> "IBSettings":
        return cls(
            host=os.getenv("IBKR_HOST", "127.0.0.1"),
            port=int(os.getenv("IBKR_PORT", "4002")),
            client_id=int(os.getenv("IBKR_CLIENT_ID", "17")),
        )


def check_paper(port: int, accounts: list[str]) -> None:
    if port not in PAPER_PORTS:
        raise LiveAccountRefused(f"port {port} is not a paper-trading port {sorted(PAPER_PORTS)}")
    if not accounts:
        raise LiveAccountRefused("IBKR reported no managed accounts")
    live = [a for a in accounts if not a.upper().startswith("DU")]
    if live:
        raise LiveAccountRefused(f"non-paper account(s) on this session: {live}")


class PaperBroker:
    def __init__(self, settings: IBSettings, readonly: bool = True):
        check_paper(settings.port, ["DU-pending"])  # port check before connecting at all
        self.settings = settings
        self.readonly = readonly
        self.ib = IB()

    def __enter__(self):
        s = self.settings
        self.ib.connect(s.host, s.port, clientId=s.client_id, readonly=self.readonly, timeout=15)
        self.accounts = self.ib.managedAccounts()
        try:
            check_paper(s.port, self.accounts)
        except LiveAccountRefused:
            self.ib.disconnect()
            raise
        self.account = self.accounts[0]
        return self

    def __exit__(self, *exc):
        self.ib.disconnect()

    def net_liquidation(self) -> float:
        for v in self.ib.accountSummary(self.account):
            if v.tag == "NetLiquidation" and v.currency == "USD":
                return float(v.value)
        raise RuntimeError("NetLiquidation not found in account summary")

    def positions(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for p in self.ib.positions(self.account):
            if p.contract.secType == "STK":
                out[p.contract.symbol] = out.get(p.contract.symbol, 0.0) + float(p.position)
        return out

    def open_orders(self) -> list:
        return list(self.ib.openTrades())

    def place_moc(self, symbol: str, action: str, quantity: int, ref: str = "auto-stock"):
        """Market-on-close order: fills at today's closing auction, matching the backtest."""
        if self.readonly:
            raise RuntimeError("broker opened read-only")
        contract = Stock(symbol, "SMART", "USD")
        self.ib.qualifyContracts(contract)
        order = Order(action=action, totalQuantity=quantity, orderType="MOC", tif="DAY",
                      account=self.account, orderRef=ref)
        return self.ib.placeOrder(contract, order)

    def sleep(self, seconds: float):
        self.ib.sleep(seconds)
