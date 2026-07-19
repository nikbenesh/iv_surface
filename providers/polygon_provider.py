"""
Polygon.io provider — uses the official Polygon REST API v3.

Status: STUB / TEMPLATE
───────────────────────
Polygon returns IV and Greeks (delta, gamma, theta, vega) on the
/v3/snapshot/options/{underlyingAsset} endpoint.

To activate:
  1. Create a free account at https://polygon.io
  2. Copy your API key
  3. pip install requests  (already a transitive dep)
  4. Select "Polygon.io" in the dashboard sidebar and paste the key

Free tier limits: 5 requests/minute, 15-min delayed data.
Starter ($29/mo): unlimited requests, real-time data.

Relevant endpoints
──────────────────
GET /v3/snapshot/options/{underlyingAsset}
    ?expiration_date=YYYY-MM-DD
    &contract_type=call|put
    &limit=250
    &apiKey=...

Response fields we use:
  details.strike_price        → strike
  details.contract_type       → right ("call"/"put" → "C"/"P")
  details.expiration_date     → expiry
  implied_volatility          → implied_vol   (already decimal)
  greeks.delta / .gamma / .theta / .vega
  day.open / .close / .vwap   → last (proxy)
  last_quote.bid / .ask       → bid / ask
"""

from __future__ import annotations

import logging
import math
import time
import numpy as np
import pandas as pd

from .base import BaseDataProvider, ProviderCapabilities

logger = logging.getLogger(__name__)

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False


class PolygonProvider(BaseDataProvider):
    """
    Polygon.io options data provider.

    Pass api_key to __init__ or connect(api_key=...).
    """

    _BASE = "https://api.polygon.io"

    _CAPS = ProviderCapabilities(
        name="Polygon.io",
        supports_greeks=True,
        supports_realtime=True,    # on paid plan
        requires_auth=True,
        delay_minutes=15,          # free tier; 0 on paid
        notes="Free tier: 5 req/min, 15-min delay · Starter $29/mo: real-time + Greeks",
    )

    def __init__(self, api_key: str = ""):
        if not REQUESTS_AVAILABLE:
            raise ImportError("requests is not installed. Run: pip install requests")
        self._api_key = api_key

    # ── Capabilities ──────────────────────────────────────────────────────────

    @property
    def capabilities(self) -> ProviderCapabilities:
        return self._CAPS

    def connect(self, api_key: str = "", **kwargs) -> bool:
        if api_key:
            self._api_key = api_key
        return bool(self._api_key)

    def is_connected(self) -> bool:
        return bool(self._api_key)

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _get(self, path: str, params: dict | None = None) -> dict:
        url = self._BASE + path
        p = params or {}
        p["apiKey"] = self._api_key
        r = requests.get(url, params=p, timeout=15)
        r.raise_for_status()
        return r.json()

    # ── BaseDataProvider implementation ───────────────────────────────────────

    def get_underlying_price(self, symbol: str) -> float:
        raise NotImplementedError(
            "PolygonProvider.get_underlying_price: TODO — "
            "GET /v2/last/trade/{symbol} → results.p (price)"
        )

    def get_expirations(self, symbol: str) -> list[str]:
        raise NotImplementedError(
            "PolygonProvider.get_expirations: TODO — "
            "GET /v3/reference/options/contracts?underlying_ticker=SYMBOL "
            "and extract unique expiration_date values, sorted."
        )

    def get_option_chain(
        self,
        symbol: str,
        expiration: str,    # "YYYYMMDD"
        right: str,         # "C" or "P"
    ) -> pd.DataFrame:
        raise NotImplementedError(
            "PolygonProvider.get_option_chain: TODO — "
            "GET /v3/snapshot/options/{symbol}"
            "?expiration_date=YYYY-MM-DD&contract_type=call|put"
            "then normalise the 'results' list into a DataFrame."
        )
