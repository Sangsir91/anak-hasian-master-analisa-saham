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
