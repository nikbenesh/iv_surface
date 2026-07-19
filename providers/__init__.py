"""
providers package
─────────────────
Central registry of all available data providers.

Adding a new provider
─────────────────────
1. Create providers/my_provider.py  (inherit BaseDataProvider)
2. Add an entry to PROVIDER_REGISTRY below
3. The UI sidebar auto-discovers it — nothing else to change

Usage
─────
    from providers import get_provider, PROVIDER_REGISTRY

    # List available providers
    for key, meta in PROVIDER_REGISTRY.items():
        print(key, meta["label"])

    # Instantiate
    provider = get_provider("yfinance")
    provider.connect()
"""

from __future__ import annotations

from .base import BaseDataProvider, ProviderCapabilities

# ── Registry ──────────────────────────────────────────────────────────────────
# Each entry describes one provider.
#
# "cls_path"   dotted import path for lazy loading (avoids importing optional deps)
# "label"      human-readable name shown in the UI dropdown
# "status"     "ready" | "stub" — stubs show a warning in the sidebar
# "connect_fields"  list of field specs the UI should render for credentials
#                   each: {"key": str, "label": str, "type": "text"|"password"|"number",
#                          "default": any, "help": str}

PROVIDER_REGISTRY: dict[str, dict] = {
    "yfinance": {
        "label": "Yahoo Finance (yfinance)",
        "status": "ready",
        "cls_path": "providers.yfinance_provider.YFinanceProvider",
        "connect_fields": [],   # stateless — no credentials
    },
    "ib": {
        "label": "Interactive Brokers (ibapi)",
        "status": "stub",
        "cls_path": "providers.ib_provider.IBProvider",
        "connect_fields": [
            {"key": "host",      "label": "Host",      "type": "text",   "default": "127.0.0.1", "help": "TWS/Gateway host"},
            {"key": "port",      "label": "Port",      "type": "number", "default": 7497,        "help": "7497=TWS paper, 7496=TWS live"},
            {"key": "client_id", "label": "Client ID", "type": "number", "default": 1,           "help": "Unique client identifier"},
        ],
    },
    "polygon": {
        "label": "Polygon.io",
        "status": "stub",
        "cls_path": "providers.polygon_provider.PolygonProvider",
        "connect_fields": [
            {"key": "api_key", "label": "API Key", "type": "password", "default": "", "help": "From polygon.io dashboard"},
        ],
    },
}


# ── Lazy loader ───────────────────────────────────────────────────────────────

def get_provider(key: str) -> BaseDataProvider:
    """
    Instantiate a provider by registry key.
    Raises KeyError if the key is unknown.
    Raises ImportError if the provider's dependencies are missing.
    """
    if key not in PROVIDER_REGISTRY:
        raise KeyError(f"Unknown provider '{key}'. Available: {list(PROVIDER_REGISTRY)}")

    cls_path = PROVIDER_REGISTRY[key]["cls_path"]
    module_path, cls_name = cls_path.rsplit(".", 1)

    import importlib
    module = importlib.import_module(module_path)
    cls = getattr(module, cls_name)
    return cls()


__all__ = [
    "BaseDataProvider",
    "ProviderCapabilities",
    "PROVIDER_REGISTRY",
    "get_provider",
]
