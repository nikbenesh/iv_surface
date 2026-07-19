# 📈 Options Implied Volatility Surface Dashboard

Interactive 3D volatility surface dashboard powered by **Interactive Brokers API**, **Streamlit**, and **Plotly**.

---

## ✨ Features

| Feature | Description |
|---|---|
| 🌐 **3D IV Surface** | Fully interactive 3D surface — rotate, zoom, hover for exact values |
| 📊 **Contour Map** | 2D heatmap view with labeled contours |
| 📈 **Term Structure** | IV vs DTE slices at configurable moneyness levels |
| 😁 **Smile / Skew** | Vol smile per expiry showing put/call skew |
| 🔢 **Data Table** | Raw quotes with CSV export |
| 🇬🇷 **Greeks Heatmap** | Delta/gamma/theta/vega across the surface (live only) |
| 🎲 **Demo Mode** | Synthetic surface with realistic skew — no IB needed |

---

## 🚀 Quick Start

### 1. Install dependencies

```bash
cd iv_surface
pip install -r requirements.txt
```

> **IB API note:** The `ibapi` package is the official Interactive Brokers Python client.
> If pip install fails, download it from:
> https://www.interactivebrokers.com/en/trading/ib-api.php
> → API Software → Latest → unzip → `cd IBJts/source/pythonclient && python setup.py install`

### 2. Open Trader Workstation (TWS) or IB Gateway

- Log in to TWS or IB Gateway
- Go to **Edit → Global Configuration → API → Settings**
- Enable: ✅ `Enable ActiveX and Socket Clients`
- Set **Socket port**: `7497` (paper) or `7496` (live)
- Enable: ✅ `Allow connections from localhost only` (for security)
- Optionally: disable `Read-Only API` if you want order entry (not needed here)

### 3. Run the dashboard

```bash
streamlit run app.py
```

The browser will open at `http://localhost:8501`.

---

## 📋 How to Use

1. **Connect**: Enter host/port in the sidebar and click **Connect**
2. **Enter ticker**: Type a US equity ticker (e.g. `AAPL`, `SPY`, `TSLA`, `QQQ`)
3. **Configure filters**: Set expiry count, strike range, moneyness bounds
4. **Fetch data**: Click **📡 Fetch Live Data**
5. **Explore**: Switch between tabs for different chart views

### Demo mode (no IB needed)
Click **🎲 Load Demo Data** to generate a synthetic volatility surface with realistic skew and term structure.

---

## 🏗️ Project Structure

```
iv_surface/
├── app.py              # Streamlit dashboard (main entry point)
├── ib_client.py        # Interactive Brokers API client
├── iv_surface.py       # IV surface math, Black-Scholes, interpolation
├── charts.py           # Plotly 3D/2D chart builders
├── data_fetcher.py     # High-level IB data fetcher with filtering
├── requirements.txt    # Python dependencies
└── README.md           # This file
```

---

## ⚙️ Architecture

```
User Input (Streamlit UI)
    │
    ▼
data_fetcher.py
    │
    ├─► ib_client.py ──► IB TWS/Gateway (port 7497/7496)
    │       │                   │
    │       │   reqSecDefOptParams()   → get strikes & expiries
    │       │   reqMktData(snapshot)  → get IV, greeks, bid/ask
    │       │
    │       └─► Returns List[OptionData]
    │
    ▼
iv_surface.py
    │
    ├─► IVSurface class
    │       ├── Black-Scholes IV calculation (fallback from bid/ask)
    │       ├── OTM option filtering
    │       ├── RBF / griddata interpolation onto regular grid
    │       └── Summary statistics
    │
    ▼
charts.py
    │
    ├─► plot_iv_surface_3d()  → Plotly 3D Surface + scatter + ATM line
    ├─► plot_iv_contour()     → 2D contour heatmap
    ├─► plot_term_structure() → IV vs DTE lines
    ├─► plot_smile()          → IV vs K/S lines per expiry
    └─► plot_greeks_heatmap() → Delta/gamma/theta/vega grid
    │
    ▼
Streamlit UI renders interactive Plotly charts
```

---

## 🔧 Configuration

### IB Ports

| Port | Description |
|------|-------------|
| 7497 | TWS Paper Trading |
| 7496 | TWS Live Trading |
| 4002 | IB Gateway Paper |
| 4001 | IB Gateway Live |

### Market Data Subscriptions

For implied volatility data, you need:
- **US Options** market data subscription in IB
- Options greeks require an active options data subscription

During **off-hours**, IB may return delayed or no market data. Use **Demo Mode** for testing.

---

## 📊 Surface Interpolation Methods

| Method | Description | Best for |
|--------|-------------|----------|
| `rbf` | Radial Basis Function (thin plate spline) | Smooth surfaces, sparse data |
| `linear` | Linear triangulation | Fast, exact at data points |
| `cubic` | Cubic spline | Smoother than linear |

---

## ⚠️ Known Limitations

- **Market hours only**: IB does not stream live IV during market close; use snapshot or demo mode
- **Data subscriptions**: Requires active US Options market data subscription
- **Rate limits**: Requesting many contracts simultaneously may trigger IB pacing limits (the fetcher requests sequentially with timeouts)
- **US equities only**: Configured for SMART/US exchanges; FX/futures options need contract adjustments

---

## 🐛 Troubleshooting

| Problem | Solution |
|---------|----------|
| `ibapi not installed` | `pip install ibapi` or install from IB website |
| `Connection failed` | Check TWS is running and API is enabled in settings |
| `No option chain found` | Verify ticker is a US equity; check market data subscription |
| `Insufficient data points` | Widen moneyness range; increase max strikes; try during market hours |
| `Error 200: No security` | Ticker not found; check spelling |
| `Error 162: Historical error` | Data not available off-hours for some instruments |

---

## 📄 License

MIT — use freely for educational and personal purposes.
Interactive Brokers API is subject to IB's own terms of service.
