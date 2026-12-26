import pytest

from tradingview_chart import (
    build_tradingview_config,
    build_tradingview_embed_html,
    normalize_idx_symbol,
)


def test_normalize_idx_symbol_accepts_plain_and_yahoo_suffix():
    assert normalize_idx_symbol("bbca") == "BBCA"
    assert normalize_idx_symbol("BBCA.JK") == "BBCA"


@pytest.mark.parametrize("bad_symbol", ["", "BBCA;alert(1)", "IDX:BBCA", "BBCA/US", "BBCA JK"])
def test_normalize_idx_symbol_rejects_unsafe_symbols(bad_symbol):
    with pytest.raises(ValueError):
        normalize_idx_symbol(bad_symbol)


def test_widget_config_uses_idx_market_and_requested_indicators():
    config = build_tradingview_config("BBCA", "6M")
    assert config["symbol"] == "IDX:BBCA"
    assert config["range"] == "6M"
    assert config["interval"] == "D"
    assert config["hide_volume"] is False
    assert config["studies"] == [
        "BB@tv-basicstudies",
        "RSI@tv-basicstudies",
        "MACD@tv-basicstudies",
    ]


def test_widget_config_rejects_unsupported_range():
    with pytest.raises(ValueError):
        build_tradingview_config("BBCA", "5Y")


def test_embed_contains_tradingview_widget_and_safe_container():
    markup = build_tradingview_embed_html("BBCA.JK", "12M")
    assert "https://s3.tradingview.com/tv.js" in markup
    assert '"symbol":"IDX:BBCA"' in markup
    assert "BB@tv-basicstudies" in markup
    assert "RSI@tv-basicstudies" in markup
    assert "MACD@tv-basicstudies" in markup
    assert "mas_tv_chart_bbca" in markup
