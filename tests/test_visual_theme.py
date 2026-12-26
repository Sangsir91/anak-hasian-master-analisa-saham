from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app.py"


def source():
    return APP.read_text(encoding="utf-8")


def test_visual_theme_palette_is_present():
    src = source()
    for token in ("--mas-navy", "--mas-blue", "--mas-cyan", "--mas-teal", "--mas-amber", "--mas-violet"):
        assert token in src


def test_all_primary_workspaces_use_shared_page_header():
    src = source()
    for title in ("Market & Research Dashboard", "Daily Trading Screener", "Weekly Swing Screener", "Single Stock Research", "Portfolio Backtest Monitor"):
        assert title in src
    assert 'class="mas-page-hero"' in src


def test_kpi_accent_cards_and_native_metrics_are_styled():
    src = source()
    for token in ("mas-tone-blue", "mas-tone-green", "mas-tone-amber", "mas-tone-teal", 'data-testid="stMetric"'):
        assert token in src


def test_responsive_layout_rules_are_present():
    src = source()
    assert "@media (max-width: 900px)" in src
    assert "@media (max-width: 640px)" in src


def test_tradingview_and_sector_explorer_remain_wired():
    src = source()
    assert "build_tradingview_embed_html" in src
    assert "Sector Explorer" in src
    assert "filter_sector_frame" in src


def test_application_brand_identity_is_consistent():
    src = source()
    assert 'page_title="ANAK HASIAN MASTER ANALISA SAHAM | Professional Equity Research"' in src
    assert '<div class="mas-brand">ANAK HASIAN</div>' in src
    assert '<div class="mas-brand mas-brand-main">MASTER ANALISA SAHAM</div>' in src
    assert 'BUILD 2.3.3.4' in src
