"""TradingView Advanced Chart embed helpers for Indonesian equities.

This module only builds the external TradingView widget configuration/HTML.
It does not fetch or write any data to PostgreSQL.
"""
from __future__ import annotations

import html
import json
import re

_ALLOWED_RANGES = {"1M", "3M", "6M", "12M", "24M"}
_SYMBOL_RE = re.compile(r"^[A-Z0-9]{1,12}$")


def normalize_idx_symbol(symbol: str) -> str:
    """Return a validated IDX ticker without the optional .JK suffix."""
    value = str(symbol or "").strip().upper()
    if value.endswith(".JK"):
        value = value[:-3]
    if not _SYMBOL_RE.fullmatch(value):
        raise ValueError(f"Kode saham IDX tidak valid untuk TradingView: {symbol!r}")
    return value


def build_tradingview_config(symbol: str, date_range: str = "12M") -> dict:
    """Build a legacy Advanced Chart widget config for an IDX instrument."""
    ticker = normalize_idx_symbol(symbol)
    if date_range not in _ALLOWED_RANGES:
        raise ValueError(f"Periode TradingView tidak didukung: {date_range!r}")
    return {
        "autosize": True,
        "symbol": f"IDX:{ticker}",
        "interval": "D",
        "range": date_range,
        "timezone": "Asia/Jakarta",
        "theme": "light",
        "style": "1",
        "locale": "id",
        "toolbar_bg": "#F3F6F9",
        "enable_publishing": False,
        "withdateranges": True,
        "hide_side_toolbar": False,
        "allow_symbol_change": True,
        "save_image": False,
        "hide_volume": False,
        "studies": [
            "BB@tv-basicstudies",
            "RSI@tv-basicstudies",
            "MACD@tv-basicstudies",
        ],
        "details": False,
        "hotlist": False,
        "calendar": False,
        "support_host": "https://www.tradingview.com",
    }


def build_tradingview_embed_html(symbol: str, date_range: str = "12M") -> str:
    """Build responsive HTML for Streamlit's components.html iframe."""
    config = build_tradingview_config(symbol, date_range)
    ticker = normalize_idx_symbol(symbol)
    container_id = f"mas_tv_chart_{ticker.lower()}"
    config["container_id"] = container_id
    config_json = json.dumps(config, ensure_ascii=False, separators=(",", ":"))
    safe_ticker = html.escape(ticker)
    return f'''<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <style>
    html, body {{ margin:0; padding:0; width:100%; height:100%; background:#ffffff; }}
    .mas-tv-shell {{ width:100%; height:790px; min-height:640px; position:relative; }}
    #mas-tv-placeholder {{ font:14px Arial,sans-serif; color:#647789; padding:16px; }}
    #{container_id} {{ width:100%; height:100%; }}
    @media(max-width:700px) {{ .mas-tv-shell {{ height:720px; min-height:600px; }} }}
  </style>
</head>
<body>
  <div class="mas-tv-shell">
    <div id="mas-tv-placeholder">Memuat chart TradingView IDX:{safe_ticker}…</div>
    <div id="{container_id}" style="width:100%;height:100%"></div>
  </div>
  <script type="text/javascript" src="https://s3.tradingview.com/tv.js"></script>
  <script type="text/javascript">
    (function() {{
      var config = {config_json};
      function mountTradingView() {{
        if (!window.TradingView || typeof window.TradingView.widget !== "function") {{
          window.setTimeout(mountTradingView, 250);
          return;
        }}
        try {{
          document.getElementById("mas-tv-placeholder").style.display = "none";
          new window.TradingView.widget(config);
        }} catch (err) {{
          var placeholder = document.getElementById("mas-tv-placeholder");
          placeholder.style.display = "block";
          placeholder.textContent = "Widget TradingView tidak dapat dimuat. Buka chart penuh melalui tautan di aplikasi.";
        }}
      }}
      mountTradingView();
    }})();
  </script>
</body>
</html>'''
