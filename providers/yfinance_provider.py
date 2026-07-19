"""
Yahoo Finance provider — wraps yfinance for options data.

Capabilities
────────────
- Option chains with strike, bid, ask, last, IV, volume, open interest
- No Greeks (yfinance doesn't provide delta/gamma/theta/vega)
- Delayed data (typically 15 min during market hours; EOD after close)
- No auth required — pip install yfinance and go

yfinance date format is "YYYY-MM-DD"; we normalise to "YYYYMMDD" internally.
"""

from __future__ import annotations

import math
import logging
import numpy as np
import pandas as pd

from .base import BaseDataProvider, ProviderCapabilities

logger = logging.getLogger(__name__)

# Lazy import — we only need yfinance here, not in every module
try:
    import yfinance as yf
    YF_AVAILABLE = True
except ImportError:
    YF_AVAILABLE = False
    logger.warning("yfinance not installed. Run: pip install yfinance")


# ─────────────────────────────────────────────────────────────────────────────
#  Helpers
# ─────────────────────────────────────────────────────────────────────────────

_REQUIRED_COLS = ["strike", "right", "implied_vol", "bid", "ask", "last"]
_OPTIONAL_COLS = ["delta", "gamma", "theta", "vega", "volume", "open_interest"]

# yfinance column → our standardised name
_YF_COL_MAP = {
    "impliedVolatility": "implied_vol",
    "lastPrice":         "last",
    "openInterest":      "open_interest",
}


def _yf_date_to_yyyymmdd(date_str: str) -> str:
    """Convert "YYYY-MM-DD" → "YYYYMMDD"."""
    return date_str.replace("-", "")


def _yyyymmdd_to_yf_date(date_str: str) -> str:
    """Convert "YYYYMMDD" → "YYYY-MM-DD"."""
    return f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"


def _normalise_chain(raw: pd.DataFrame, right: str) -> pd.DataFrame:
    """
    Convert a raw yfinance options DataFrame to the standardised schema.
    """
    df = raw.copy()

    # Rename yfinance columns to our standard names
    df = df.rename(columns=_YF_COL_MAP)

    # Ensure right column
    df["right"] = right

    # Fill missing optional columns with nan
    for col in _OPTIONAL_COLS:
        if col not in df.columns:
            df[col] = float("nan")

    # Ensure required columns exist
    for col in _REQUIRED_COLS:
        if col not in df.columns:
            df[col] = float("nan")

    # yfinance sometimes returns negative or zero IV for deep ITM options
    df["implied_vol"] = pd.to_numeric(df["implied_vol"], errors="coerce")
    df.loc[df["implied_vol"] <= 0, "implied_vol"] = float("nan")

    # Prices to numeric
    for col in ("bid", "ask", "last", "strike"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    return df[_REQUIRED_COLS + _OPTIONAL_COLS].reset_index(drop=True)


# ─────────────────────────────────────────────────────────────────────────────
#  Provider
# ─────────────────────────────────────────────────────────────────────────────

class YFinanceProvider(BaseDataProvider):
    """
    Data provider backed by Yahoo Finance via the yfinance library.

    Stateless — no connection lifecycle needed. Every call creates a fresh
    yf.Ticker object (lightweight; just a data container).
    """

    _CAPS = ProviderCapabilities(
        name="Yahoo Finance (yfinance)",
        supports_greeks=False,
        supports_realtime=False,
        requires_auth=False,
        delay_minutes=15,
        notes="Free · no auth · 15-min delay · no Greeks",
    )

    def __init__(self):
        if not YF_AVAILABLE:
            raise ImportError(
                "yfinance is not installed. Run: pip install yfinance"
            )
        # Simple in-process cache: symbol → (expirations list, Ticker object)
        self._ticker_cache: dict[str, yf.Ticker] = {}

    # ── Capabilities ──────────────────────────────────────────────────────────

    @property
    def capabilities(self) -> ProviderCapabilities:
        return self._CAPS

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _ticker(self, symbol: str) -> "yf.Ticker":
        """Return (possibly cached) yf.Ticker for the symbol."""
        sym = symbol.upper()
        if sym not in self._ticker_cache:
            self._ticker_cache[sym] = yf.Ticker(sym)
        return self._ticker_cache[sym]

    def _invalidate(self, symbol: str) -> None:
        self._ticker_cache.pop(symbol.upper(), None)

    # ── BaseDataProvider implementation ───────────────────────────────────────

    def get_underlying_price(self, symbol: str) -> float:
        """
        Return the most recent closing price (or pre/post market if available).
        Uses fast_info for speed; falls back to history.
        """
        t = self._ticker(symbol)
        try:
            price = t.fast_info.get("lastPrice") or t.fast_info.get("previousClose")
            if price and price > 0:
                return float(price)
        except Exception:
            pass

        # Fallback: 1-day history
        hist = t.history(period="5d")
        if not hist.empty:
            return float(hist["Close"].iloc[-1])

        raise ValueError(
            f"Could not determine spot price for '{symbol}'. "
            "Check the ticker symbol."
        )

    def get_expirations(self, symbol: str) -> list[str]:
        """
        Return available expiry dates as sorted "YYYYMMDD" strings.
        yfinance returns them as "YYYY-MM-DD".
        """
        t = self._ticker(symbol)
        raw = t.options   # tuple of "YYYY-MM-DD" strings
        if not raw:
            raise ValueError(
                f"No options data found for '{symbol}'. "
                "The ticker may not have listed options, or Yahoo Finance "
                "is temporarily unavailable."
            )
        return sorted([_yf_date_to_yyyymmdd(d) for d in raw])

    def get_option_chain(
        self,
        symbol: str,
        expiration: str,   # "YYYYMMDD"
        right: str,        # "C" or "P"
    ) -> pd.DataFrame:
        """
        Fetch one side (calls or puts) of the option chain for the given expiry.
        Returns a normalised DataFrame.
        """
        yf_date = _yyyymmdd_to_yf_date(expiration)
        t = self._ticker(symbol)

        try:
            chain = t.option_chain(yf_date)
        except Exception as e:
            logger.warning(f"yfinance chain fetch failed for {symbol} {yf_date}: {e}")
            return pd.DataFrame()

        raw = chain.calls if right == "C" else chain.puts
        if raw is None or raw.empty:
            return pd.DataFrame()

        return _normalise_chain(raw, right)

    # ── Extra convenience (override to add caching/retries if desired) ────────

    def clear_cache(self) -> None:
        """Force fresh data on next request."""
        self._ticker_cache.clear()
