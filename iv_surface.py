"""
Implied Volatility Surface: data processing, interpolation, and validation.
"""

import math
import warnings
import numpy as np
import pandas as pd
from scipy.interpolate import RBFInterpolator, griddata
from scipy.stats import norm
from typing import Optional

warnings.filterwarnings("ignore", category=RuntimeWarning)


# ─────────────────────────────────────────────
#  Black-Scholes utilities
# ─────────────────────────────────────────────

def bs_price(S: float, K: float, T: float, r: float, sigma: float, right: str) -> float:
    """Black-Scholes option price."""
    if T <= 0 or sigma <= 0:
        return max(0, (S - K) if right == "C" else (K - S))
    d1 = (math.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    if right.upper() == "C":
        return S * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2)
    else:
        return K * math.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)


def implied_vol_brentq(
    market_price: float,
    S: float,
    K: float,
    T: float,
    r: float,
    right: str,
    tol: float = 1e-6,
    max_iter: int = 100,
) -> Optional[float]:
    """Compute IV via Brent's method. Returns None if not converged."""
    if market_price <= 0 or S <= 0 or K <= 0 or T <= 0:
        return None
    intrinsic = max(0, (S - K) if right.upper() == "C" else (K - S))
    if market_price < intrinsic - 0.01:
        return None

    lo, hi = 1e-6, 20.0  # sigma bounds: 0.0001% to 2000%

    def f(sigma):
        return bs_price(S, K, T, r, sigma, right) - market_price

    if f(lo) * f(hi) > 0:
        return None

    for _ in range(max_iter):
        mid = (lo + hi) / 2
        if abs(hi - lo) < tol:
            return mid
        if f(mid) * f(lo) < 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


# ─────────────────────────────────────────────
#  Surface builder
# ─────────────────────────────────────────────

class IVSurface:
    """Builds, validates, and interpolates an IV surface from option data."""

    RISK_FREE_RATE = 0.05  # approximate; could be fetched from IB

    def __init__(self, df: pd.DataFrame, underlying_price: float):
        """
        df must have columns: expiry (YYYYMMDD str), strike, right, implied_vol (0-1 scale),
        optionally bid/ask/last.
        underlying_price: spot price of the underlying.
        """
        self.raw_df = df.copy()
        self.S = underlying_price
        self.surface_df: Optional[pd.DataFrame] = None
        self._build()

    def _build(self):
        df = self.raw_df.copy()
        today = pd.Timestamp.today().normalize()

        # Parse expiry → days to expiry → years to expiry
        df["expiry_dt"] = pd.to_datetime(df["expiry"], format="%Y%m%d")
        df["dte"] = (df["expiry_dt"] - today).dt.days
        df["T"] = df["dte"] / 365.0

        # Filter: positive T, valid strikes
        df = df[(df["T"] > 0) & (df["strike"] > 0)].copy()

        # If IV came from IB directly (0-1 scale), keep it.
        # If it looks like percentage (>2), divide by 100.
        if df["implied_vol"].dropna().max() > 2:
            df["implied_vol"] = df["implied_vol"] / 100

        # Fallback: compute IV from mid price if IB didn't give us one
        if "bid" in df.columns and "ask" in df.columns:
            mask = df["implied_vol"].isna() | (df["implied_vol"] <= 0)
            if mask.any():
                df.loc[mask, "implied_vol"] = df[mask].apply(
                    self._compute_iv_from_price, axis=1
                )

        # Moneyness = K / S
        df["moneyness"] = df["strike"] / self.S

        # Drop junk
        df = df.dropna(subset=["implied_vol"])
        df = df[(df["implied_vol"] > 0.001) & (df["implied_vol"] < 20)]

        # Keep both calls and puts but prefer whichever is closer to ATM
        df["otm"] = df.apply(
            lambda r: (r["strike"] >= self.S) if r["right"] == "C" else (r["strike"] <= self.S),
            axis=1,
        )
        df = df[df["otm"]].copy()

        self.surface_df = df.sort_values(["T", "strike"]).reset_index(drop=True)

    def _compute_iv_from_price(self, row) -> Optional[float]:
        """Compute IV from bid/ask mid using Black-Scholes."""
        try:
            mid = (row.get("bid", 0) + row.get("ask", 0)) / 2
            if mid <= 0 and "last" in row:
                mid = row.get("last", 0)
            if mid <= 0:
                return float("nan")
            iv = implied_vol_brentq(mid, self.S, row["strike"], row["T"], self.RISK_FREE_RATE, row["right"])
            return iv if iv else float("nan")
        except Exception:
            return float("nan")

    @property
    def has_data(self) -> bool:
        return self.surface_df is not None and len(self.surface_df) >= 4

    def get_grid(
        self,
        n_strikes: int = 50,
        n_expiries: int = 30,
        method: str = "rbf",
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        Interpolate IV onto a regular (T, K) grid.
        Returns (T_grid, K_grid, IV_grid) — all 2D arrays.
        method: 'rbf' (Radial Basis Function) or 'linear' / 'cubic' (scipy griddata).
        """
        df = self.surface_df.dropna(subset=["implied_vol"])
        if len(df) < 4:
            raise ValueError("Not enough data points to build surface.")

        T_vals = df["T"].values
        K_vals = df["strike"].values
        IV_vals = df["implied_vol"].values

        T_grid_1d = np.linspace(T_vals.min(), T_vals.max(), n_expiries)
        K_grid_1d = np.linspace(K_vals.min(), K_vals.max(), n_strikes)
        T_grid, K_grid = np.meshgrid(T_grid_1d, K_grid_1d)

        points = np.column_stack([T_vals, K_vals])
        grid_points = np.column_stack([T_grid.ravel(), K_grid.ravel()])

        if method == "rbf":
            # Normalize for better RBF performance
            T_scale = T_vals.std() or 1
            K_scale = K_vals.std() or 1
            rbf = RBFInterpolator(
                np.column_stack([T_vals / T_scale, K_vals / K_scale]),
                IV_vals,
                kernel="thin_plate_spline",
                smoothing=0.001,
            )
            IV_flat = rbf(np.column_stack([grid_points[:, 0] / T_scale, grid_points[:, 1] / K_scale]))
        else:
            IV_flat = griddata(points, IV_vals, grid_points, method=method, fill_value=float("nan"))

        IV_grid = IV_flat.reshape(T_grid.shape)
        # Clip to sane range
        IV_grid = np.clip(IV_grid, 0.001, 5.0)

        return T_grid, K_grid, IV_grid

    def get_summary_stats(self) -> dict:
        """Summary statistics for the surface."""
        df = self.surface_df
        if df is None or len(df) == 0:
            return {}
        iv = df["implied_vol"]
        atm_mask = (df["moneyness"] - 1).abs() < 0.05
        atm_iv = df.loc[atm_mask, "implied_vol"].mean() if atm_mask.any() else float("nan")
        return {
            "num_strikes": df["strike"].nunique(),
            "num_expiries": df["expiry"].nunique(),
            "num_points": len(df),
            "iv_min": iv.min(),
            "iv_max": iv.max(),
            "iv_mean": iv.mean(),
            "atm_iv": atm_iv,
            "min_dte": df["dte"].min(),
            "max_dte": df["dte"].max(),
            "underlying_price": self.S,
        }


# ─────────────────────────────────────────────
#  Demo / synthetic surface
# ─────────────────────────────────────────────

def generate_demo_surface(
    symbol: str = "AAPL",
    S: float = 180.0,
    n_expiries: int = 8,
    n_strikes: int = 15,
) -> tuple[pd.DataFrame, float]:
    """
    Generate a realistic-looking synthetic IV surface for demo / offline mode.
    Uses a parametric skew model: σ(K,T) = σ_atm(T) + skew*(K/S-1) + convexity*(K/S-1)²
    """
    rng = np.random.default_rng(42)
    rows = []

    # Term structure: near-term vol higher (vol surface typically shows term structure)
    expiry_offsets = [7, 14, 21, 45, 60, 90, 120, 180][:n_expiries]
    today = pd.Timestamp.today().normalize()

    for days in expiry_offsets:
        expiry_dt = today + pd.Timedelta(days=days)
        expiry_str = expiry_dt.strftime("%Y%m%d")
        T = days / 365.0

        # ATM vol with term structure
        sigma_atm = 0.22 + 0.08 * np.exp(-days / 60) + rng.normal(0, 0.005)

        strikes = np.linspace(S * 0.70, S * 1.30, n_strikes)
        for K in strikes:
            moneyness = K / S - 1
            # Volatility smile / skew (equity: negative skew)
            skew = -0.15
            convexity = 0.20
            iv = sigma_atm + skew * moneyness + convexity * moneyness**2
            iv = max(0.05, iv + rng.normal(0, 0.003))
            right = "C" if K >= S else "P"
            rows.append({
                "expiry": expiry_str,
                "strike": round(K, 2),
                "right": right,
                "implied_vol": iv,
                "dte": days,
                "T": T,
                "moneyness": K / S,
            })

    df = pd.DataFrame(rows)
    return df, S
