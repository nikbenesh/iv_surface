"""
Options Implied Volatility Surface — Interactive Dashboard
Streamlit + Plotly + pluggable data providers
"""

import time
import math
import logging
import numpy as np
import pandas as pd
import streamlit as st

from iv_surface import IVSurface, generate_demo_surface
from charts import (
    plot_iv_surface_3d, plot_term_structure,
    plot_smile, plot_iv_contour, plot_greeks_heatmap,
    COLORSCALES,
)
from data_fetcher import fetch_iv_surface_data
from providers import PROVIDER_REGISTRY, get_provider
from providers.base import BaseDataProvider

logging.basicConfig(level=logging.WARNING)

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="IV Surface Dashboard",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
.stApp { background: #0e1117; }
section[data-testid="stSidebar"] { background: #13161f; border-right: 1px solid #2d3048; }
[data-testid="metric-container"] { background: #1a1d27; border: 1px solid #2d3048; border-radius: 10px; padding: 12px 16px; }
.hero-title { font-size: 2.1rem; font-weight: 700; background: linear-gradient(135deg, #7c6af7 0%, #f7a76c 100%); -webkit-background-clip: text; -webkit-text-fill-color: transparent; background-clip: text; margin-bottom: 0; }
.hero-sub { color: #6b7280; font-size: 0.95rem; margin-top: 4px; }
.badge { display: inline-block; border-radius: 20px; padding: 3px 12px; font-size: 0.8rem; font-weight: 600; }
.badge-ready  { background: #064e3b; color: #10b981; border: 1px solid #10b981; }
.badge-stub   { background: #451a03; color: #f59e0b; border: 1px solid #f59e0b; }
.badge-demo   { background: #1c1917; color: #f59e0b; border: 1px solid #f59e0b; }
.provider-caps { background: #1a1d27; border: 1px solid #2d3048; border-left: 3px solid #7c6af7; border-radius: 8px; padding: 10px 14px; font-size: 0.82rem; color: #9ca3af; line-height: 1.8; }
.stTabs [data-baseweb="tab-list"] { gap: 4px; background: #13161f; border-radius: 10px; padding: 4px; }
.stTabs [data-baseweb="tab"] { border-radius: 8px; color: #9ca3af; font-weight: 500; }
.stTabs [aria-selected="true"] { background: #1a1d27 !important; color: #7c6af7 !important; }
hr { border-color: #2d3048 !important; }
.stButton > button { background: linear-gradient(135deg, #7c6af7, #a78bfa); color: white; border: none; border-radius: 8px; font-weight: 600; padding: 0.5rem 1.5rem; }
.stButton > button:hover { background: linear-gradient(135deg, #6d5ce6, #9370f0); box-shadow: 0 4px 15px rgba(124,106,247,0.4); transform: translateY(-1px); }
.info-box { background: #1a1d27; border: 1px solid #2d3048; border-left: 3px solid #7c6af7; border-radius: 8px; padding: 12px 16px; margin: 8px 0; font-size: 0.875rem; color: #9ca3af; }
</style>
""", unsafe_allow_html=True)


# ── Session state ─────────────────────────────────────────────────────────────
def _init():
    defaults = {
        "provider_key": "yfinance",
        "provider": None,
        "surface_df": None,
        "underlying_price": None,
        "current_symbol": None,
        "demo_mode": False,
        "last_fetch_time": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

_init()


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## ⚙️ Configuration")
    st.markdown("---")

    # ── Provider selector ──────────────────────────────────────────────────
    st.markdown("### 🔌 Data Provider")

    provider_keys   = list(PROVIDER_REGISTRY.keys())
    provider_labels = [PROVIDER_REGISTRY[k]["label"] for k in provider_keys]

    selected_label = st.selectbox(
        "Provider",
        provider_labels,
        index=provider_keys.index(st.session_state.provider_key),
        help="Select data source. Ready = fully implemented. Stub = template only.",
    )
    selected_key = provider_keys[provider_labels.index(selected_label)]
    meta = PROVIDER_REGISTRY[selected_key]

    if selected_key != st.session_state.provider_key:
        st.session_state.provider_key = selected_key
        st.session_state.provider = None   # reset on change

    # Status badge
    if meta["status"] == "ready":
        st.markdown('<span class="badge badge-ready">● Ready</span>', unsafe_allow_html=True)
    else:
        st.markdown('<span class="badge badge-stub">● Stub — not implemented</span>', unsafe_allow_html=True)
        st.warning("This provider is a template. Choose **Yahoo Finance** to fetch live data.")

    # ── Dynamic credential fields ──────────────────────────────────────────
    connect_kwargs = {}
    for field in meta.get("connect_fields", []):
        key, label, ftype = field["key"], field["label"], field["type"]
        default, help_txt = field["default"], field.get("help", "")
        if ftype == "password":
            connect_kwargs[key] = st.text_input(label, value=default, type="password", help=help_txt)
        elif ftype == "number":
            connect_kwargs[key] = st.number_input(label, value=default, help=help_txt)
        else:
            connect_kwargs[key] = st.text_input(label, value=default, help=help_txt)

    # ── Connect button ─────────────────────────────────────────────────────
    if st.button("Connect / Initialise", use_container_width=True):
        try:
            p = get_provider(selected_key)
            ok = p.connect(**connect_kwargs)
            if ok:
                st.session_state.provider = p
                caps = p.capabilities
                st.success(f"✅ Connected: {caps.name}")
            else:
                st.error("Connection failed — check credentials / server.")
        except ImportError as e:
            st.error(f"Missing dependency: {e}")
        except Exception as e:
            st.error(f"Error: {e}")

    # Show capabilities card once provider is connected
    if st.session_state.provider is not None:
        caps = st.session_state.provider.capabilities
        tick = "✅"
        cross = "❌"
        delay_str = "real-time" if caps.delay_minutes == 0 else f"{caps.delay_minutes}-min delay"
        st.markdown(
            f"""<div class="provider-caps">
            <b>{caps.name}</b><br>
            {tick if caps.supports_greeks else cross} Greeks &nbsp;|&nbsp;
            {tick if caps.supports_realtime else cross} Real-time ({delay_str})<br>
            {cross if caps.requires_auth else tick} Auth required<br>
            <span style="font-style:italic;color:#6b7280">{caps.notes}</span>
            </div>""",
            unsafe_allow_html=True,
        )

    # Auto-initialise yfinance (stateless — no credentials needed)
    if st.session_state.provider is None and selected_key == "yfinance":
        try:
            p = get_provider("yfinance")
            p.connect()
            st.session_state.provider = p
        except Exception:
            pass

    st.markdown("---")

    # ── Symbol & fetch config ──────────────────────────────────────────────
    st.markdown("### 🔍 Symbol")
    symbol_input = st.text_input(
        "Ticker", value="AAPL",
        placeholder="e.g. AAPL, SPY, TSLA, QQQ",
    ).upper().strip()

    right_filter = st.radio("Option Type", ["Both", "Calls", "Puts"], index=0, horizontal=True)
    use_otm      = st.toggle("OTM Only", value=True)

    st.markdown("---")
    st.markdown("### 🗓️ Expiry / Strike Filter")
    max_expiries = st.slider("Max Expiries", 3, 20, 10)
    max_strikes  = st.slider("Max Strikes per Expiry", 5, 40, 25)
    moneyness_lo = st.slider("Min Moneyness (K/S)", 0.50, 0.90, 0.75, step=0.05)
    moneyness_hi = st.slider("Max Moneyness (K/S)", 1.10, 1.50, 1.25, step=0.05)

    st.markdown("---")
    provider_ready = (
        st.session_state.provider is not None
        and st.session_state.provider.is_connected()
        and meta["status"] == "ready"
    )

    fetch_live = st.button(
        "📡 Fetch Live Data",
        use_container_width=True,
        disabled=not provider_ready,
        help="Connect a provider first" if not provider_ready else "",
    )
    demo_btn = st.button("🎲 Load Demo Data", use_container_width=True)

    st.markdown("---")
    st.markdown("### 🎨 Chart Settings")
    colorscale       = st.selectbox("Color Scale", list(COLORSCALES.keys()), index=0)
    surface_opacity  = st.slider("Surface Opacity", 0.3, 1.0, 0.85, step=0.05)
    show_scatter     = st.toggle("Show Raw Quotes", value=True)
    show_atm         = st.toggle("Show ATM Line", value=True)
    x_axis           = st.radio("X Axis", ["DTE", "T (years)"], horizontal=True)
    y_axis           = st.radio("Y Axis", ["Strike", "Moneyness"], horizontal=True)
    interp_method    = st.selectbox("Interpolation", ["rbf", "linear", "cubic"], index=0)
    dark_theme       = st.toggle("Dark Theme", value=True)


# ── Main header ───────────────────────────────────────────────────────────────
st.markdown("""
<div style="padding: 0.5rem 0 1.5rem 0">
  <p class="hero-title">📈 Options IV Surface</p>
  <p class="hero-sub">Interactive 3D Implied Volatility Surface · pluggable data providers</p>
</div>
""", unsafe_allow_html=True)


# ── Demo mode ──────────────────────────────────────────────────────────────────
if demo_btn:
    with st.spinner("Generating demo surface..."):
        demo_df, demo_S = generate_demo_surface(
            symbol=symbol_input, n_expiries=max_expiries, n_strikes=max_strikes,
        )
    st.session_state.surface_df      = demo_df
    st.session_state.underlying_price = demo_S
    st.session_state.current_symbol   = symbol_input
    st.session_state.demo_mode        = True
    st.session_state.last_fetch_time  = time.time()
    st.success(f"✅ Demo surface for **{symbol_input}** — {len(demo_df)} points.")


# ── Live fetch ─────────────────────────────────────────────────────────────────
if fetch_live and provider_ready:
    progress_bar = st.progress(0.0, text="Initialising...")
    status_txt   = st.empty()

    def _cb(frac, msg):
        progress_bar.progress(frac, text=msg)
        status_txt.caption(msg)

    # try:
    raw_df, S = fetch_iv_surface_data(
        provider        = st.session_state.provider,
        symbol          = symbol_input,
        right_filter    = right_filter,
        max_expiries    = max_expiries,
        min_dte         = 5,
        max_dte         = 730,
        max_strikes_per_expiry = max_strikes,
        moneyness_range = (moneyness_lo, moneyness_hi),
        use_otm_only    = use_otm,
        progress_cb     = _cb,
    )
    st.session_state.surface_df      = raw_df
    st.session_state.underlying_price = S
    st.session_state.current_symbol   = symbol_input
    st.session_state.demo_mode        = False
    st.session_state.last_fetch_time  = time.time()
    progress_bar.progress(1.0, "Complete!")
    st.success(f"✅ {len(raw_df)} contracts for **{symbol_input}** · Spot ≈ ${S:.2f}")
    # except Exception as e:
    #     progress_bar.empty()
    #     status_txt.empty()
    #     st.error(f"❌ {e}")


# ── Display ────────────────────────────────────────────────────────────────────
if st.session_state.surface_df is not None:
    df_raw = st.session_state.surface_df
    S      = st.session_state.underlying_price
    sym    = st.session_state.current_symbol

    try:
        surface = IVSurface(df_raw, underlying_price=S)
    except Exception as e:
        st.error(f"Surface build error: {e}")
        st.stop()

    if not surface.has_data:
        st.warning("⚠️ Not enough data points. Try widening moneyness range or increasing max strikes.")
        st.stop()

    stats = surface.get_summary_stats()

    # Metrics row
    st.markdown(f"### {sym} · Volatility Surface")
    mode = "🎲 Demo" if st.session_state.demo_mode else f"📡 {selected_label}"
    ts = (pd.Timestamp(st.session_state.last_fetch_time, unit="s").strftime("%H:%M:%S")
          if st.session_state.last_fetch_time else "—")

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Spot",       f"${stats.get('underlying_price', S):.2f}")
    atm = stats.get("atm_iv", float("nan"))
    c2.metric("ATM IV",     f"{atm*100:.1f}%" if not math.isnan(atm) else "—")
    c3.metric("IV Range",   f"{stats.get('iv_min',0)*100:.1f}% – {stats.get('iv_max',0)*100:.1f}%")
    c4.metric("Expiries",   stats.get("num_expiries", 0))
    c5.metric("Strikes",    stats.get("num_strikes",  0))
    c6.metric(f"Source · {ts}", mode)
    st.markdown("---")

    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "🌐 3D Surface", "📊 Contour Map", "📈 Term Structure", "😁 Smile / Skew", "🔢 Data & Greeks",
    ])

    cs = COLORSCALES[colorscale]

    with tab1:
        try:
            T_grid, K_grid, IV_grid = surface.get_grid(n_strikes=60, n_expiries=40, method=interp_method)
            fig3d = plot_iv_surface_3d(
                T_grid, K_grid, IV_grid, symbol=sym, S=S,
                colorscale=cs, show_scatter=show_scatter,
                raw_df=surface.surface_df, dark=dark_theme,
                x_axis=x_axis, y_axis=y_axis,
                show_atm_line=show_atm, opacity=surface_opacity,
            )
            st.plotly_chart(fig3d, use_container_width=True,
                            config={"displayModeBar": True, "scrollZoom": True})
            st.markdown(
                '<div class="info-box">💡 <b>Navigation:</b> drag to rotate · scroll to zoom · '
                'shift+drag to pan · double-click to reset · hover for exact values</div>',
                unsafe_allow_html=True,
            )
        except Exception as e:
            st.error(f"3D plot error: {e}")

    with tab2:
        try:
            if "T_grid" not in dir():
                T_grid, K_grid, IV_grid = surface.get_grid(n_strikes=60, n_expiries=40, method=interp_method)
            st.plotly_chart(
                plot_iv_contour(T_grid, K_grid, IV_grid, S=S, symbol=sym, dark=dark_theme, colorscale=cs),
                use_container_width=True,
            )
        except Exception as e:
            st.error(f"Contour plot error: {e}")

    with tab3:
        st.plotly_chart(
            plot_term_structure(surface.surface_df, S=S, symbol=sym, dark=dark_theme),
            use_container_width=True,
        )
        atm_df = surface.surface_df.dropna(subset=["implied_vol"])
        atm_df = atm_df[(atm_df["moneyness"] - 1.0).abs() < 0.05]
        if len(atm_df) >= 2:
            ts_tbl = atm_df.groupby("dte")["implied_vol"].mean().reset_index().sort_values("dte")
            ts_tbl["ATM IV (%)"] = (ts_tbl["implied_vol"] * 100).round(2)
            st.caption("📋 ATM IV by expiry:")
            st.dataframe(ts_tbl[["dte", "ATM IV (%)"]].rename(columns={"dte": "DTE"}),
                         use_container_width=True, hide_index=True)

    with tab4:
        exp_options = sorted(surface.surface_df["expiry"].unique())
        sel_exp = st.multiselect(
            "Select expiries",
            options=exp_options,
            default=exp_options[:min(5, len(exp_options))],
            format_func=lambda e: (
                f"{e[:4]}-{e[4:6]}-{e[6:]}  "
                f"(DTE={surface.surface_df[surface.surface_df['expiry']==e]['dte'].iloc[0]})"
            ),
        )
        if sel_exp:
            st.plotly_chart(
                plot_smile(surface.surface_df, S=S, symbol=sym,
                           selected_expiries=sel_exp, dark=dark_theme),
                use_container_width=True,
            )

    with tab5:
        col_l, col_r = st.columns([3, 2])
        with col_l:
            st.markdown("#### 📋 Raw Data")
            disp = surface.surface_df.copy()
            disp["IV (%)"] = (disp["implied_vol"] * 100).round(2)
            disp["T (yr)"] = disp["T"].round(4)
            disp["K/S"]    = disp["moneyness"].round(3)
            show_cols = ["expiry", "strike", "right", "dte", "T (yr)", "K/S", "IV (%)"]
            for g in ["delta", "gamma", "theta", "vega"]:
                if g in disp.columns and disp[g].notna().any():
                    show_cols.append(g)
            st.dataframe(disp[show_cols].sort_values(["expiry", "strike"]),
                         use_container_width=True, height=420, hide_index=True)
            csv = disp[show_cols].to_csv(index=False).encode()
            st.download_button(
                "⬇️ Download CSV", data=csv,
                file_name=f"{sym}_iv_{pd.Timestamp.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
            )

        with col_r:
            st.markdown("#### 📊 Summary")
            for k, v in stats.items():
                label = k.replace("_", " ").title()
                if isinstance(v, float):
                    st.metric(label, f"{v*100:.2f}%" if "iv" in k else f"{v:.2f}")
                else:
                    st.metric(label, str(v))

            greek_cols = [c for c in surface.surface_df.columns
                          if c in ("delta", "gamma", "theta", "vega")
                          and surface.surface_df[c].notna().any()]
            if greek_cols:
                st.markdown("#### 🇬🇷 Greeks Heatmap")
                sel_greek = st.selectbox("Greek", greek_cols)
                st.plotly_chart(
                    plot_greeks_heatmap(surface.surface_df, greek=sel_greek,
                                        symbol=sym, dark=dark_theme),
                    use_container_width=True,
                )
            else:
                st.markdown(
                    '<div class="info-box">Greeks not available for this provider. '
                    'Polygon.io or IB provide delta/gamma/theta/vega.</div>',
                    unsafe_allow_html=True,
                )

else:
    # Empty state
    st.markdown("---")
    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("""
        <div style="background:#1a1d27;border:1px solid #2d3048;border-radius:12px;padding:24px">
        <h3 style="color:#7c6af7">🚀 Quick Start</h3>
        <ol style="color:#9ca3af;line-height:2">
          <li>Select <b>Yahoo Finance</b> in the sidebar (already connected)</li>
          <li>Type a US ticker  e.g. <code>AAPL</code>, <code>SPY</code>, <code>TSLA</code></li>
          <li>Click <b>Fetch Live Data</b></li>
        </ol>
        <p style="color:#6b7280;font-size:0.85rem">No account needed for Yahoo Finance.
        Click <b>Load Demo Data</b> for instant synthetic surface.</p>
        </div>
        """, unsafe_allow_html=True)
    with col_b:
        st.markdown("""
        <div style="background:#1a1d27;border:1px solid #2d3048;border-radius:12px;padding:24px">
        <h3 style="color:#f7a76c">🔌 Adding a New Provider</h3>
        <ol style="color:#9ca3af;line-height:2">
          <li>Create <code>providers/my_provider.py</code></li>
          <li>Inherit <code>BaseDataProvider</code></li>
          <li>Implement 3 methods:<br>
              <code>get_underlying_price()</code><br>
              <code>get_expirations()</code><br>
              <code>get_option_chain()</code></li>
          <li>Add entry to <code>PROVIDER_REGISTRY</code> in <code>providers/__init__.py</code></li>
          <li>Done — appears in the sidebar automatically</li>
        </ol>
        </div>
        """, unsafe_allow_html=True)
