"""
Plotly 3D and 2D visualizations for the IV Surface dashboard.
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
from typing import Optional


# ─────────────────────────────────────────────
#  Color schemes
# ─────────────────────────────────────────────

COLORSCALES = {
    "Plasma": "Plasma",
    "Viridis": "Viridis",
    "RdBu (Diverging)": "RdBu",
    "Spectral": "Spectral",
    "Turbo": "Turbo",
    "Ice": "ice",
    "Hot": "Hot",
}

DARK_BG = "#0e1117"
DARK_PAPER = "#1a1d27"
GRID_COLOR = "#2d3048"
TEXT_COLOR = "#e0e0e0"
ACCENT = "#7c6af7"
ACCENT2 = "#f7a76c"


def _base_layout(title: str, dark: bool = True) -> dict:
    bg = DARK_BG if dark else "white"
    paper = DARK_PAPER if dark else "#f8f9fa"
    font_color = TEXT_COLOR if dark else "#333"
    grid = GRID_COLOR if dark else "#e0e0e0"
    return dict(
        title=dict(text=title, font=dict(size=18, color=ACCENT, family="Inter, sans-serif")),
        # paper_bgcolor=paper,
        # plot_bgcolor=bg,
        font=dict(color=font_color, family="Inter, sans-serif", size=12),
        margin=dict(l=10, r=10, t=60, b=10),
    )


# ─────────────────────────────────────────────
#  3D Surface
# ─────────────────────────────────────────────

def plot_iv_surface_3d(
    T_grid: np.ndarray,
    K_grid: np.ndarray,
    IV_grid: np.ndarray,
    symbol: str,
    S: float,
    colorscale: str = "Plasma",
    show_scatter: bool = True,
    raw_df: Optional[pd.DataFrame] = None,
    dark: bool = True,
    x_axis: str = "DTE",         # "DTE" or "T (years)"
    y_axis: str = "Strike",      # "Strike" or "Moneyness"
    show_atm_line: bool = True,
    opacity: float = 0.85,
) -> go.Figure:
    """
    Main 3D volatility surface plot.
    X = time to expiry, Y = strike, Z = implied vol (%).
    """
    # Axis transforms
    if x_axis == "DTE":
        X = T_grid * 365
        x_label = "Days to Expiry"
    else:
        X = T_grid
        x_label = "T (years)"

    if y_axis == "Moneyness":
        Y = K_grid / S
        y_label = "Moneyness (K/S)"
        atm_y = 1.0
    else:
        Y = K_grid
        y_label = "Strike ($)"
        atm_y = S

    Z = IV_grid * 100  # → percentage

    bg = DARK_BG if dark else "white"
    paper = DARK_PAPER if dark else "#f8f9fa"
    font_color = TEXT_COLOR if dark else "#333"
    grid = GRID_COLOR if dark else "#ddd"
    axis_line = GRID_COLOR if dark else "#aaa"

    fig = go.Figure()

    # ── Surface ────────────────────────────────────────────────────────────
    fig.add_trace(
        go.Surface(
            x=X,
            y=Y,
            z=Z,
            colorscale=colorscale,
            opacity=opacity,
            colorbar=dict(
                title=dict(text="IV (%)", font=dict(color=font_color)),
                tickfont=dict(color=font_color),
                len=0.6,
                thickness=15,
                x=1.02,
            ),
            hovertemplate=(
                f"<b>{x_label}</b>: %{{x:.1f}}<br>"
                f"<b>{y_label}</b>: %{{y:.2f}}<br>"
                "<b>IV</b>: %{z:.1f}%<extra></extra>"
            ),
            lighting=dict(ambient=0.6, diffuse=0.8, roughness=0.5, specular=0.4, fresnel=0.2),
            contours=dict(
                z=dict(show=True, usecolormap=True, highlightcolor="white", project_z=True),
            ),
            name="IV Surface",
        )
    )

    # ── Raw data scatter ───────────────────────────────────────────────────
    if show_scatter and raw_df is not None and len(raw_df) > 0:
        df = raw_df.copy()
        df = df.dropna(subset=["implied_vol"])
        df = df[(df["implied_vol"] > 0)]

        sx = df["T"] * 365 if x_axis == "DTE" else df["T"]
        sy = df["strike"] / S if y_axis == "Moneyness" else df["strike"]
        sz = df["implied_vol"] * 100
        colors = [ACCENT if r == "C" else ACCENT2 for r in df["right"]]

        fig.add_trace(
            go.Scatter3d(
                x=sx,
                y=sy,
                z=sz,
                mode="markers",
                marker=dict(size=3, color=colors, opacity=0.9, symbol="circle"),
                hovertemplate=(
                    "<b>%{text}</b><br>"
                    f"{x_label}: %{{x:.1f}}<br>"
                    f"{y_label}: %{{y:.3f}}<br>"
                    "IV: %{z:.1f}%<extra></extra>"
                ),
                text=[
                    f"{'Call' if r=='C' else 'Put'} K={k:.0f}"
                    for r, k in zip(df["right"], df["strike"])
                ],
                name="Market Quotes",
            )
        )

    # ── ATM line ───────────────────────────────────────────────────────────
    if show_atm_line:
        x_range = np.linspace(X.min(), X.max(), 50)
        atm_iv = []
        # Find nearest y to atm for each x slice
        y_unique = np.unique(Y)
        atm_idx = np.argmin(np.abs(y_unique - atm_y))
        atm_y_val = y_unique[atm_idx]

        # interpolate z along the atm line
        for xv in x_range:
            xi = np.argmin(np.abs(X[0, :] - xv)) if X.ndim == 2 else 0
            yi = atm_idx
            try:
                atm_iv.append(Z[yi, xi])
            except Exception:
                atm_iv.append(float("nan"))

        fig.add_trace(
            go.Scatter3d(
                x=x_range,
                y=np.full_like(x_range, atm_y_val),
                z=atm_iv,
                mode="lines",
                line=dict(color="white", width=4, dash="solid"),
                name="ATM Vol",
                hovertemplate="<b>ATM IV</b>: %{z:.1f}%<extra></extra>",
            )
        )

    # ── Layout ─────────────────────────────────────────────────────────────
    axis_common = dict(
        backgroundcolor=bg,
        gridcolor=grid,
        showbackground=True,
        tickfont=dict(color=font_color, size=10),
        # titlefont=dict(color=font_color, size=12),
        zerolinecolor=axis_line,
    )
    fig.update_layout(
        **_base_layout(f"<b>{symbol}</b>  ·  Implied Volatility Surface  ·  Spot: ${S:.2f}", dark),
        scene=dict(
            xaxis=dict(title=x_label, **axis_common),
            yaxis=dict(title=y_label, **axis_common),
            zaxis=dict(title="Implied Vol (%)", **axis_common),
            camera=dict(eye=dict(x=1.6, y=-1.6, z=0.8)),
            bgcolor=bg,
        ),
        height=680,
        legend=dict(
            x=0.01, y=0.99,
            bgcolor="rgba(0,0,0,0.4)" if dark else "rgba(255,255,255,0.8)",
            font=dict(color=font_color),
            bordercolor=GRID_COLOR,
            borderwidth=1,
        ),
        uirevision="surface",  # keep camera angle on re-render
    )
    return fig


# ─────────────────────────────────────────────
#  2D Term Structure
# ─────────────────────────────────────────────

def plot_term_structure(
    raw_df: pd.DataFrame,
    S: float,
    symbol: str,
    moneyness_bands: list[float] = [0.90, 0.95, 1.00, 1.05, 1.10],
    dark: bool = True,
) -> go.Figure:
    """IV vs DTE for different moneyness levels (term structure slices)."""
    colors = px.colors.qualitative.Plotly
    paper = DARK_PAPER if dark else "#f8f9fa"
    font_color = TEXT_COLOR if dark else "#333"
    grid = GRID_COLOR if dark else "#e0e0e0"

    fig = go.Figure()
    df = raw_df.dropna(subset=["implied_vol"]).copy()
    df["moneyness"] = df["strike"] / S

    for i, m in enumerate(moneyness_bands):
        tol = 0.03
        subset = df[(df["moneyness"] - m).abs() < tol]
        if len(subset) < 2:
            continue
        subset = subset.groupby("dte")["implied_vol"].mean().reset_index()
        subset = subset.sort_values("dte")
        label = f"K/S = {m:.2f} {'(ATM)' if abs(m-1)<0.01 else ''}"
        fig.add_trace(
            go.Scatter(
                x=subset["dte"],
                y=subset["implied_vol"] * 100,
                mode="lines+markers",
                name=label,
                line=dict(color=colors[i % len(colors)], width=2),
                marker=dict(size=6),
                hovertemplate=f"<b>{label}</b><br>DTE: %{{x}}<br>IV: %{{y:.1f}}%<extra></extra>",
            )
        )

    fig.update_layout(
        **_base_layout(f"{symbol} · Term Structure (IV vs DTE)", dark),
        xaxis=dict(title="Days to Expiry", gridcolor=grid, color=font_color),
        yaxis=dict(title="Implied Vol (%)", gridcolor=grid, color=font_color),
        # # paper_bgcolor=paper,
        # # plot_bgcolor=DARK_BG if dark else "white",
        height=380,
        legend=dict(font=dict(color=font_color)),
    )
    return fig


# ─────────────────────────────────────────────
#  2D Smile / Skew
# ─────────────────────────────────────────────

def plot_smile(
    raw_df: pd.DataFrame,
    S: float,
    symbol: str,
    selected_expiries: Optional[list[str]] = None,
    dark: bool = True,
) -> go.Figure:
    """IV vs Strike (smile) for selected expiries."""
    colors = px.colors.qualitative.Plotly
    paper = DARK_PAPER if dark else "#f8f9fa"
    font_color = TEXT_COLOR if dark else "#333"
    grid = GRID_COLOR if dark else "#e0e0e0"

    df = raw_df.dropna(subset=["implied_vol"]).copy()
    if selected_expiries:
        df = df[df["expiry"].isin(selected_expiries)]

    expiries = df["expiry"].unique()
    fig = go.Figure()

    for i, exp in enumerate(sorted(expiries)):
        subset = df[df["expiry"] == exp].sort_values("strike")
        if len(subset) < 3:
            continue
        # DTE label
        dte = subset["dte"].iloc[0] if "dte" in subset.columns else "?"
        label = f"DTE={dte}"

        fig.add_trace(
            go.Scatter(
                x=subset["strike"] / S,
                y=subset["implied_vol"] * 100,
                mode="lines+markers",
                name=label,
                line=dict(color=colors[i % len(colors)], width=2),
                marker=dict(size=5),
                hovertemplate=(
                    f"<b>{label}</b><br>"
                    "K/S: %{x:.3f}<br>"
                    "IV: %{y:.1f}%<extra></extra>"
                ),
            )
        )

    # ATM line
    fig.add_vline(x=1.0, line_dash="dash", line_color="white" if dark else "gray",
                  annotation_text="ATM", annotation_font_color=font_color)

    fig.update_layout(
        **_base_layout(f"{symbol} · Volatility Smile / Skew", dark),
        xaxis=dict(title="Moneyness (K/S)", gridcolor=grid, color=font_color),
        yaxis=dict(title="Implied Vol (%)", gridcolor=grid, color=font_color),
        # # paper_bgcolor=paper,
        # # plot_bgcolor=DARK_BG if dark else "white",
        height=380,
        legend=dict(font=dict(color=font_color)),
    )
    return fig


# ─────────────────────────────────────────────
#  Greeks heatmap
# ─────────────────────────────────────────────

def plot_greeks_heatmap(
    raw_df: pd.DataFrame,
    greek: str = "delta",
    symbol: str = "",
    dark: bool = True,
) -> go.Figure:
    """Heatmap of a Greek across strikes and expiries."""
    paper = DARK_PAPER if dark else "#f8f9fa"
    font_color = TEXT_COLOR if dark else "#333"

    df = raw_df.dropna(subset=[greek]).copy() if greek in raw_df.columns else raw_df.copy()
    if greek not in df.columns or df[greek].isna().all():
        fig = go.Figure()
        fig.update_layout(
            **_base_layout(f"No {greek} data available", dark),
            # paper_bgcolor=paper, height=350,
        )
        return fig

    pivot = df.pivot_table(index="strike", columns="dte", values=greek, aggfunc="mean")
    pivot = pivot.sort_index(ascending=False)

    fig = go.Figure(
        go.Heatmap(
            z=pivot.values,
            x=[str(c) for c in pivot.columns],
            y=[f"{k:.0f}" for k in pivot.index],
            colorscale="RdBu",
            colorbar=dict(title=greek.capitalize(), tickfont=dict(color=font_color)),
            hovertemplate=f"DTE: %{{x}}<br>Strike: %{{y}}<br>{greek}: %{{z:.4f}}<extra></extra>",
        )
    )
    fig.update_layout(
        **_base_layout(f"{symbol} · {greek.capitalize()} Heatmap", dark),
        xaxis=dict(title="Days to Expiry", color=font_color),
        yaxis=dict(title="Strike ($)", color=font_color),
        # paper_bgcolor=paper,
        height=350,
    )
    return fig


# ─────────────────────────────────────────────
#  Contour / heat map of IV surface (2D)
# ─────────────────────────────────────────────

def plot_iv_contour(
    T_grid: np.ndarray,
    K_grid: np.ndarray,
    IV_grid: np.ndarray,
    S: float,
    symbol: str,
    dark: bool = True,
    colorscale: str = "Plasma",
) -> go.Figure:
    """2D contour / heatmap version of the IV surface."""
    paper = DARK_PAPER if dark else "#f8f9fa"
    font_color = TEXT_COLOR if dark else "#333"
    grid = GRID_COLOR if dark else "#e0e0e0"

    fig = go.Figure(
        go.Contour(
            x=T_grid[0, :] * 365,
            y=K_grid[:, 0] / S,
            z=IV_grid * 100,
            colorscale=colorscale,
            contours=dict(showlabels=True, labelfont=dict(color=font_color, size=10)),
            colorbar=dict(title="IV (%)", tickfont=dict(color=font_color)),
            hovertemplate="DTE: %{x:.0f}<br>K/S: %{y:.3f}<br>IV: %{z:.1f}%<extra></extra>",
        )
    )
    # ATM line
    fig.add_hline(y=1.0, line_dash="dash", line_color="white" if dark else "gray",
                  annotation_text="ATM", annotation_font_color=font_color)

    fig.update_layout(
        **_base_layout(f"{symbol} · IV Surface (Contour)", dark),
        xaxis=dict(title="Days to Expiry", gridcolor=grid, color=font_color),
        yaxis=dict(title="Moneyness (K/S)", gridcolor=grid, color=font_color),
        # paper_bgcolor=paper,
        # plot_bgcolor=DARK_BG if dark else "white",
        height=420,
    )
    return fig
