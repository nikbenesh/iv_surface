"""
Abstract base class for all market data providers.

Any new provider (Polygon, Tradier, ThetaData, etc.) must implement this
interface. The rest of the application only speaks to BaseDataProvider —
it never imports provider-specific code directly.

Standardised output contract
────────────────────────────
get_option_chain() always returns a DataFrame with these columns:

  Required
  ├── strike          float   strike price in USD
  ├── right           str     "C" (call) or "P" (put)
  ├── implied_vol     float   IV in decimal form (0.25 = 25 %)
  ├── bid             float   bid price  (nan if unavailable)
  ├── ask             float   ask price  (nan if unavailable)
  └── last            float   last trade price (nan if unavailable)

  Optional (fill with nan if provider doesn't supply)
  ├── delta           float
  ├── gamma           float
  ├── theta           float
  ├── vega            float
  ├── volume          float
  └── open_interest   float

Expiry format
─────────────
All dates are normalised to "YYYYMMDD" strings (e.g. "20261219") so the
rest of the pipeline (IVSurface, charts) never has to care which API
produced the data.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import pandas as pd


# ─────────────────────────────────────────────────────────────────────────────
#  Capability descriptor
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ProviderCapabilities:
    """Declares what a provider can and cannot do."""
    name: str                        # human-readable label shown in the UI
    supports_greeks: bool = False    # delta / gamma / theta / vega
    supports_realtime: bool = False  # live quotes vs delayed / EOD
    requires_auth: bool = False      # needs API key / credentials
    delay_minutes: int = 0           # 0 = real-time, 15 = 15-min delay, etc.
    notes: str = ""                  # shown in sidebar tooltip


# ─────────────────────────────────────────────────────────────────────────────
#  Base class
# ─────────────────────────────────────────────────────────────────────────────

class BaseDataProvider(ABC):
    """
    All market data providers inherit from this class.

    Subclasses must implement:
      - capabilities  (property)
      - get_underlying_price(symbol) -> float
      - get_expirations(symbol)      -> list[str]   ("YYYYMMDD")
      - get_option_chain(symbol, expiration, right) -> pd.DataFrame

    Subclasses may override:
      - connect(**kwargs)   — for providers that need a persistent connection
      - disconnect()
      - is_connected()      — return True if stateless / always ready
    """

    # ── Lifecycle (optional to override) ─────────────────────────────────────

    def connect(self, **kwargs) -> bool:
        """
        Establish connection / authenticate.
        Stateless providers (yfinance) just return True.
        Returns True on success.
        """
        return True

    def disconnect(self) -> None:
        """Clean up connections. No-op for stateless providers."""

    def is_connected(self) -> bool:
        """Return True if the provider is ready to serve requests."""
        return True

    # ── Capabilities ──────────────────────────────────────────────────────────

    @property
    @abstractmethod
    def capabilities(self) -> ProviderCapabilities:
        """Return a frozen ProviderCapabilities descriptor."""

    # ── Data API ─────────────────────────────────────────────────────────────

    @abstractmethod
    def get_underlying_price(self, symbol: str) -> float:
        """
        Return the current (or last) spot price of the underlying equity.
        Raises ValueError if the symbol is not found.
        """

    @abstractmethod
    def get_expirations(self, symbol: str) -> list[str]:
        """
        Return a sorted list of available expiration dates as "YYYYMMDD" strings.
        Raises ValueError if no expirations are found.
        """

    @abstractmethod
    def get_option_chain(
        self,
        symbol: str,
        expiration: str,    # "YYYYMMDD"
        right: str,         # "C" or "P"
    ) -> pd.DataFrame:
        """
        Return option chain data for one (expiration, right) slice.

        The returned DataFrame must contain at minimum the columns defined in
        the module docstring (strike, right, implied_vol, bid, ask, last).
        Missing optional columns should be filled with float("nan").
        """

    # ── Convenience helpers (not abstract — providers may leave as-is) ────────

    def get_full_chain(
        self,
        symbol: str,
        expiration: str,
        right_filter: str = "Both",   # "Calls", "Puts", "Both"
    ) -> pd.DataFrame:
        """
        Fetch calls and/or puts for one expiration and concatenate.
        Adds the 'expiry' column so the caller always has it.
        """
        rights = []
        if right_filter in ("Calls", "Both"):
            rights.append("C")
        if right_filter in ("Puts", "Both"):
            rights.append("P")

        frames = []
        for r in rights:
            df = self.get_option_chain(symbol, expiration, r)
            if df is not None and len(df):
                df = df.copy()
                df["right"] = r          # normalise — provider may already set it
                df["expiry"] = expiration
                frames.append(df)

        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)

    # ── String representation ─────────────────────────────────────────────────

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} — {self.capabilities.name}>"
