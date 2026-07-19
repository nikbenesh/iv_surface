"""
Interactive Brokers API Client for Options Implied Volatility Surface.
Handles connection, option chain discovery, and market data retrieval.
"""

import threading
import queue
import time
import logging
from datetime import datetime
from typing import Optional
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# --- Try to import ibapi; set a flag so the app can show a helpful error ---
try:
    from ibapi.client import EClient
    from ibapi.wrapper import EWrapper
    from ibapi.contract import Contract
    from ibapi.common import TickerId, TickAttrib
    IB_AVAILABLE = True
except ImportError:
    IB_AVAILABLE = False
    logger.warning("ibapi not installed. Run: pip install ibapi")


# ─────────────────────────────────────────────
#  Data containers
# ─────────────────────────────────────────────

@dataclass
class OptionData:
    """Holds market data for a single option contract."""
    symbol: str
    expiry: str          # YYYYMMDD
    strike: float
    right: str           # "C" or "P"
    implied_vol: float = float("nan")
    bid: float = float("nan")
    ask: float = float("nan")
    last: float = float("nan")
    delta: float = float("nan")
    gamma: float = float("nan")
    theta: float = float("nan")
    vega: float = float("nan")
    underlying_price: float = float("nan")


@dataclass
class ChainParams:
    """Option chain parameters returned by reqSecDefOptParams."""
    exchange: str
    underlying_con_id: int
    trading_class: str
    multiplier: str
    expirations: list = field(default_factory=list)
    strikes: list = field(default_factory=list)


# ─────────────────────────────────────────────
#  IB Client / Wrapper
# ─────────────────────────────────────────────

if IB_AVAILABLE:
    class IBWrapper(EWrapper):
        """Receives callbacks from the IB API."""

        def __init__(self):
            super().__init__()
            # queues for inter-thread communication
            self.chain_queue: queue.Queue = queue.Queue()
            self.tick_queues: dict[int, queue.Queue] = {}
            self.error_queue: queue.Queue = queue.Queue()
            self.next_req_id: int = 1
            self._req_id_lock = threading.Lock()

            # populated during data fetch
            self.option_data: dict[int, OptionData] = {}
            self.chain_params: list[ChainParams] = []
            self._chain_done = threading.Event()

        # ── Lifecycle ──────────────────────────────────────────────────────

        def nextValidId(self, orderId: int):
            with self._req_id_lock:
                self.next_req_id = orderId

        def error(self, reqId: TickerId, errorCode: int, errorString: str, advancedOrderRejectJson=""):
            # 200 = No security definition found
            # 162 = Historical data service error
            # 10197 = No market data during off-hours
            benign = {2104, 2106, 2158, 2119, 10197}  # connection status codes
            msg = f"[IB Error {errorCode}] reqId={reqId}: {errorString}"
            if errorCode not in benign:
                logger.warning(msg)
                self.error_queue.put((reqId, errorCode, errorString))
            else:
                logger.debug(msg)

        # ── Option chain params ────────────────────────────────────────────

        def securityDefinitionOptionParameter(
            self,
            reqId: int,
            exchange: str,
            underlyingConId: int,
            tradingClass: str,
            multiplier: str,
            expirations: set,
            strikes: set,
        ):
            cp = ChainParams(
                exchange=exchange,
                underlying_con_id=underlyingConId,
                trading_class=tradingClass,
                multiplier=multiplier,
                expirations=sorted(expirations),
                strikes=sorted(strikes),
            )
            self.chain_params.append(cp)

        def securityDefinitionOptionParameterEnd(self, reqId: int):
            self._chain_done.set()

        # ── Market data ticks ──────────────────────────────────────────────

        def tickPrice(self, reqId: TickerId, tickType: int, price: float, attrib: TickAttrib):
            if reqId not in self.option_data:
                return
            opt = self.option_data[reqId]
            # tick types: 1=bid, 2=ask, 4=last
            if tickType == 1 and price > 0:
                opt.bid = price
            elif tickType == 2 and price > 0:
                opt.ask = price
            elif tickType == 4 and price > 0:
                opt.last = price

        def tickOptionComputation(
            self,
            reqId: TickerId,
            tickType: int,
            tickAttrib: int,
            impliedVol: float,
            delta: float,
            optPrice: float,
            pvDividend: float,
            gamma: float,
            vega: float,
            theta: float,
            undPrice: float,
        ):
            """
            tickType 10 = bid greeks, 11 = ask greeks, 12 = last greeks, 13 = model greeks
            We use model greeks (13) as the most reliable IV source.
            """
            if reqId not in self.option_data:
                return
            opt = self.option_data[reqId]
            if tickType == 13:  # model / theoretical
                if impliedVol and impliedVol > 0:
                    opt.implied_vol = impliedVol
                if delta:
                    opt.delta = delta
                if gamma:
                    opt.gamma = gamma
                if theta:
                    opt.theta = theta
                if vega:
                    opt.vega = vega
                if undPrice and undPrice > 0:
                    opt.underlying_price = undPrice
            # notify waiting thread
            if reqId in self.tick_queues:
                self.tick_queues[reqId].put(True)

        def tickSnapshotEnd(self, reqId: int):
            if reqId in self.tick_queues:
                self.tick_queues[reqId].put("DONE")

        def tickGenericTick(self, reqId: TickerId, tickType: int, value: float):
            # tickType 106 = shortable, but also used for impliedVol in some versions
            pass


    class IBClient(EClient, IBWrapper):
        """Combined IB client that can connect to TWS or IB Gateway."""

        def __init__(self):
            IBWrapper.__init__(self)
            EClient.__init__(self, wrapper=self)
            self._thread: Optional[threading.Thread] = None
            self.connected = False

        # ── Connection ─────────────────────────────────────────────────────

        def connect_and_run(self, host: str = "127.0.0.1", port: int = 7497, client_id: int = 1) -> bool:
            """Connect to TWS/Gateway and start message loop in background thread."""
            try:
                self.connect(host, port, clientId=client_id)
                self._thread = threading.Thread(target=self.run, daemon=True)
                self._thread.start()
                # Wait for nextValidId callback (confirms connection)
                timeout = 10
                start = time.time()
                while not self.isConnected() and time.time() - start < timeout:
                    time.sleep(0.1)
                self.connected = self.isConnected()
                return self.connected
            except Exception as e:
                logger.error(f"Connection failed: {e}")
                return False

        def disconnect_safe(self):
            try:
                self.disconnect()
                self.connected = False
            except Exception:
                pass

        # ── Request helpers ────────────────────────────────────────────────

        def _next_id(self) -> int:
            with self._req_id_lock:
                rid = self.next_req_id
                self.next_req_id += 1
            return rid

        def _make_stock_contract(self, symbol: str, exchange: str = "SMART", currency: str = "USD") -> "Contract":
            c = Contract()
            c.symbol = symbol.upper()
            c.secType = "STK"
            c.exchange = exchange
            c.currency = currency
            return c

        def _make_option_contract(
            self,
            symbol: str,
            expiry: str,
            strike: float,
            right: str,
            exchange: str = "SMART",
            currency: str = "USD",
        ) -> "Contract":
            c = Contract()
            c.symbol = symbol.upper()
            c.secType = "OPT"
            c.exchange = exchange
            c.currency = currency
            c.lastTradeDateOrContractMonth = expiry
            c.strike = strike
            c.right = right
            c.multiplier = "100"
            return c

        # ── Public API ─────────────────────────────────────────────────────

        def fetch_chain_params(self, symbol: str, timeout: int = 20) -> list[ChainParams]:
            """Fetch available expirations and strikes for a symbol."""
            self.chain_params = []
            self._chain_done.clear()
            rid = self._next_id()
            underlying = self._make_stock_contract(symbol)
            self.reqSecDefOptParams(rid, symbol.upper(), "", "STK", 0)
            self._chain_done.wait(timeout=timeout)
            return self.chain_params

        def fetch_iv_for_options(
            self,
            symbol: str,
            contracts_info: list[dict],  # [{"expiry": ..., "strike": ..., "right": ...}]
            exchange: str = "SMART",
            timeout_per: float = 3.0,
            progress_callback=None,
        ) -> list[OptionData]:
            """
            Request snapshot market data for each option contract.
            Returns list of OptionData with IV populated where available.
            """
            results = []
            total = len(contracts_info)

            for i, info in enumerate(contracts_info):
                rid = self._next_id()
                opt_data = OptionData(
                    symbol=symbol,
                    expiry=info["expiry"],
                    strike=info["strike"],
                    right=info["right"],
                )
                self.option_data[rid] = opt_data
                self.tick_queues[rid] = queue.Queue()

                contract = self._make_option_contract(
                    symbol,
                    info["expiry"],
                    info["strike"],
                    info["right"],
                    exchange=exchange,
                )
                # genericTickList "106" = implied vol, snapshot=True
                self.reqMktData(rid, contract, "106", True, False, [])

                # Wait for snapshot end or timeout
                try:
                    deadline = time.time() + timeout_per
                    while time.time() < deadline:
                        try:
                            msg = self.tick_queues[rid].get(timeout=0.2)
                            if msg == "DONE":
                                break
                        except queue.Empty:
                            continue
                except Exception:
                    pass

                self.cancelMktData(rid)
                results.append(opt_data)

                if progress_callback:
                    progress_callback(i + 1, total)

            return results

else:
    # Stub so the rest of the app can import without crashing
    class IBClient:  # type: ignore
        def __init__(self):
            self.connected = False
            raise ImportError(
                "ibapi is not installed. Please run: pip install ibapi"
            )
