# ANAK HASIAN MASTER ANALISA SAHAM

Professional IDX Equity Research Dashboard — Daily Trading & Weekly Swing.

## Fitur utama
- Executive Dashboard profesional.
- Daily Trading Screener dan Weekly Swing Screener.
- Sector Explorer berdasarkan mapping IDX-IC.
- Single Stock Research dengan TradingView Advanced Chart, Bollinger Bands, Volume, RSI, dan MACD.
- Strategy Lab, Historical Backtesting dan Portfolio Backtest Monitor.
- Data Center untuk Master Universe, Historical OHLCV, EOD Data Collection dan Data Operations Log.

## Menjalankan lokal

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Atur `DATABASE_URL` pada environment atau `.streamlit/secrets.toml` lokal. Gunakan PostgreSQL database `master_analysis_idx` yang sudah ada.

## Deployment Streamlit Community Cloud

Ikuti `CLOUD_DEPLOYMENT_GUIDE_ID.md`. Paket ini mendukung pembacaan `DATABASE_URL` langsung dari Streamlit Cloud Secrets. Database harus dipindahkan ke PostgreSQL cloud; Streamlit Cloud tidak dapat mengakses `localhost` pada laptop.

## Keamanan

Jangan commit `.streamlit/secrets.toml`, connection string, `.env`, atau backup database. Untuk aplikasi yang memiliki menu operasi tulis, deploy sebagai private app dan batasi viewer.

## Pengujian

```bash
python -m pytest tests -q
```


## Phase 2.3.3.6 — One-click EOD update

Halaman EOD Data Collection kini menyediakan satu tombol untuk memproses seluruh
registry aktif. Pengguna tidak lagi mengatur ukuran batch atau urutan registry.
Aplikasi membagi pekerjaan menjadi kelompok internal, mencatat status setiap
simbol, mencoba ulang satu kali untuk error sementara, lalu menjalankan
`refresh_phase2(engine)` untuk memperbarui snapshot teknikal dan Dynamic Top 150.
Daily dan Weekly Screener membaca snapshot yang telah diperbarui.

Catatan: fitur ini adalah pembaruan manual satu klik. Penjadwalan AUTO EOD
melalui workflow terjadwal merupakan komponen deployment terpisah dan belum
diaktifkan oleh perubahan ini. Provider harga tetap Yahoo Finance, bukan feed
resmi BEI.


## Phase 2.4.1 — GitHub Actions EOD
Cloud EOD processing uses GitHub Actions standard runners for this public repository; no paid Render Background Worker is required. See `GITHUB_ACTIONS_DEPLOYMENT_GUIDE_ID.md`.


## Phase 2.4.2 — Technical Indicators Enhancement

- Single Stock Research now displays MA20, MA50, MA200, Support 1/2 and Resistance 1/2 as explicit values.
- Internal chart draws the moving averages and the latest support/resistance levels.
- Indicator retrieval falls back to `stock_technical_snapshot` when `stock_technical_history` is missing or has no data for the selected symbol.
- Support/resistance use confirmed five-session swing pivots with a 120-session lookback; levels are reference zones, not guaranteed reversal prices.
- Screener and Strategy Lab tables expose the added levels.
- Database changes are additive (`ADD COLUMN IF NOT EXISTS`); existing OHLCV, snapshots, Dynamic Top 150 and backtest records are retained.

After deployment, open Strategy Lab and click **Jalankan / Perbarui Analisis** once to populate the new support/resistance fields for the latest EOD snapshot.
