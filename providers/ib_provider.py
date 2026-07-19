"""
Interactive Brokers provider — wraps ib_client.IBClient behind the
BaseDataProvider interface.

Status: STUB / TEMPLATE
───────────────────────
This file shows exactly what to implement when adding IB back.
The ib_client.py module already exists and does the heavy lifting;
this class just adapts it to the provider interface.

To activate:
  1. Install ibapi:  pip install ibapi
  2. Start TWS or IB Gateway
  3. Select "Interactive Brokers" in the dashboard sidebar
"""

from __future__ import annotations

import math
import logging
import numpy as np
import pandas as pd
from datetime import datetime

from .base import BaseDataProvider, ProviderCapabilities

logger = logging.getLogger(__name__)

try:
    from ib_client import IBClient, IB_AVAILABLE
except ImportError:
    IB_AVAILABLE = False
    IBClient = None


class IBProvider(BaseDataProvider):
    """
    Interactive Brokers market data provider.

    Requires:
    - ibapi installed  (pip install ibapi)
    - TWS or IB Gateway running and configured to accept API connections
    - Active market data subscriptions for US options
    """

    _CAPS = ProviderCapabilities(
        name="Interactive Brokers (ibapi)",
        supports_greeks=True,
        supports_realtime=True,
        requires_auth=True,
        delay_minutes=0,
        notes="Real-time · Greeks · requires TWS/Gateway + account",
    )

    def __init__(self):
        if not IB_AVAILABLE:
            raise ImportError(
                "ibapi is not installed. Run: pip install ibapi\n"
                "Or download from: https://www.interactivebrokers.com/en/trading/ib-api.php"
            )
        self._client: IBClient | None = None
        self._connected = False

    # ── Capabilities ──────────────────────────────────────────────────────────

    @property
    def capabilities(self) -> ProviderCapabilities:
        return self._CAPS

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def connect(self, host: str = "127.0.0.1", port: int = 7497, client_id: int = 1) -> bool:
        try:
            self._client = IBClient()
            ok = self._client.connect_and_run(host=host, port=port, client_id=client_id)
            self._connected = ok
            return ok
        except Exception as e:
            logger.error(f"IB connect failed: {e}")
            self._connected = False
            return False

    def disconnect(self) -> None:
        if self._client:
            self._client.disconnect_safe()
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected and self._client is not None

    # ── BaseDataProvider implementation ───────────────────────────────────────

    def get_underlying_price(self, symbol: str) -> float:
        raise NotImplementedError(
            "IBProvider.get_underlying_price: TODO — "
            "use reqMktData on the STK contract and read tick type 4 (last)."
        )

    def get_expirations(self, symbol: str) -> list[str]:
        """Delegate to ib_client.fetch_chain_params."""
        if not self.is_connected():
            raise ConnectionError("IBProvider is not connected.")
        chain_params = self._client.fetch_chain_params(symbol)
        if not chain_params:
            raise ValueError(f"No option chain found for '{symbol}'.")
        # Pick SMART chain; fall back to first available
        smart = [p for p in chain_params if p.exchange == "SMART"]
        chain = smart[0] if smart else chain_params[0]
        return sorted(chain.expirations)   # already YYYYMMDD from IB

    def get_option_chain(
        self,
        symbol: str,
        expiration: str,
        right: str,
    ) -> pd.DataFrame:
        raise NotImplementedError(
            "IBProvider.get_option_chain: TODO — "
            "adapt ib_client.fetch_iv_for_options to return a normalised DataFrame."
        )
