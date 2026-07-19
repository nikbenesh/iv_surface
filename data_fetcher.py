"""
Provider-agnostic data fetcher.

Orchestrates the full fetch pipeline:
  1. Get available expirations via provider.get_expirations()
  2. Filter to the user's DTE range
  3. Fetch chains for each expiration via provider.get_full_chain()
  4. Apply strike / moneyness filters
  5. Return a clean DataFrame ready for IVSurface

The fetcher never imports any provider class directly — it only
speaks BaseDataProvider.  Swapping yfinance -> Polygon -> IB requires
zero changes in this file.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime
from typing import Callable, Optional

import numpy as np
import pandas as pd

from providers.base import BaseDataProvider

logger = logging.getLogger(__name__)


def fetch_iv_surface_data(
    provider: BaseDataProvider,
    symbol: str,
    *,
    right_filter: str = "Both",
    max_expiries: int = 10,
    min_dte: int = 5,
    max_dte: int = 730,
    max_strikes_per_expiry: int = 25,
    moneyness_range: tuple = (0.70, 1.30),
    use_otm_only: bool = True,
    progress_cb: Optional[Callable] = None,
) -> tuple:
    """
    Fetch and filter option chain data from any BaseDataProvider.

    Returns (DataFrame, spot_price).
    DataFrame columns: expiry, strike, right, implied_vol, bid, ask, last,
                       delta, gamma, theta, vega, volume, open_interest,
                       dte, T, moneyness
    """

    def _progress(frac: float, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(min(frac, 1.0), msg)
            except Exception:
                pass

    # 1. Spot price
    _progress(0.02, f"Getting spot price for {symbol}...")
    try:
        S = provider.get_underlying_price(symbol)
    except Exception as e:
        raise ValueError(f"Could not get spot price for '{symbol}': {e}") from e

    logger.info(f"{symbol} spot price: {S:.2f}")

    # 2. Expirations
    _progress(0.05, "Fetching available expirations...")
    try:
        all_expirations = provider.get_expirations(symbol)
    except Exception as e:
        raise ValueError(f"Could not get expirations for '{symbol}': {e}") from e

    today = datetime.today().date()
    filtered = []
    for exp in all_expirations:
        try:
            exp_dt = datetime.strptime(exp, "%Y%m%d").date()
            dte = (exp_dt - today).days
            if min_dte <= dte <= max_dte:
                filtered.append((dte, exp))
        except ValueError:
            continue

    filtered.sort()
    selected = [exp for _, exp in filtered[:max_expiries]]

    if not selected:
        raise ValueError(
            f"No expirations found between {min_dte} and {max_dte} DTE for '{symbol}'."
        )

    logger.info(f"Selected {len(selected)} expirations for {symbol}")

    # 3. Fetch chains
    lo_m, hi_m = moneyness_range
    frames = []
    total = len(selected)

    for i, exp in enumerate(selected):
        exp_dt = datetime.strptime(exp, "%Y%m%d").date()
        dte = (exp_dt - today).days
        T = dte / 365.0

        _progress(0.08 + 0.85 * (i / total), f"Fetching chain {i+1}/{total}  (DTE={dte})...")

        try:
            df = provider.get_full_chain(symbol, exp, right_filter=right_filter)
        except Exception as e:
            logger.warning(f"Chain fetch failed for {exp}: {e}")
            continue

        if df is None or df.empty:
            continue

        # Strike filter
        df = df[
            (df["strike"] >= lo_m * S) &
            (df["strike"] <= hi_m * S)
        ].copy()

        # OTM filter
        if use_otm_only:
            call_mask = (df["right"] == "C") & (df["strike"] >= S)
            put_mask  = (df["right"] == "P") & (df["strike"] <= S)
            df = df[call_mask | put_mask].copy()

        if df.empty:
            continue

        # Thin strikes
        df = _thin_strikes(df, max_strikes_per_expiry)

        # Time columns
        df["dte"]       = dte
        df["T"]         = T
        df["moneyness"] = df["strike"] / S

        frames.append(df)

    if not frames:
        raise ValueError(
            f"No usable option data returned for '{symbol}'. "
            "Try widening the moneyness range or DTE window, or check market hours."
        )

    result = pd.concat(frames, ignore_index=True)
    result = _clean(result, S)

    _progress(1.0, f"Done — {len(result)} contracts loaded.")
    logger.info(f"Fetched {len(result)} options for {symbol}, spot={S:.2f}")

    return result, S


def _thin_strikes(df: pd.DataFrame, max_n: int) -> pd.DataFrame:
    """Reduce to at most max_n evenly-spaced strikes per (expiry, right)."""
    groups = []
    for (exp, right), grp in df.groupby(["expiry", "right"], sort=False):
        grp = grp.sort_values("strike")
        n = len(grp)
        if n > max_n:
            idx = np.linspace(0, n - 1, max_n, dtype=int)
            grp = grp.iloc[idx]
        groups.append(grp)
    return pd.concat(groups, ignore_index=True) if groups else pd.DataFrame()


def _clean(df: pd.DataFrame, S: float) -> pd.DataFrame:
    """Type coercion, dedup, sanity bounds."""
    df = df.copy()

    num_cols = ["strike", "implied_vol", "bid", "ask", "last",
                "delta", "gamma", "theta", "vega", "volume", "open_interest",
                "T", "dte", "moneyness"]
    for col in num_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    has_iv    = df["implied_vol"].notna() & (df["implied_vol"] > 0)
    has_price = (df["bid"].fillna(0) > 0) | (df["ask"].fillna(0) > 0) | (df["last"].fillna(0) > 0)
    df = df[has_iv | has_price].copy()

    df.loc[df["implied_vol"] > 20,   "implied_vol"] = float("nan")
    df.loc[df["implied_vol"] < 1e-4, "implied_vol"] = float("nan")

    df = df.drop_duplicates(subset=["expiry", "strike", "right"], keep="first")
    return df.reset_index(drop=True)
