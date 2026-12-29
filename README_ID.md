# ANAK HASIAN MASTER ANALISA SAHAM — V3.8.0

Professional IDX Equity Research Dashboard untuk Daily Trading dan Weekly Swing.

## Fokus V3.8.0

- Mempertahankan seluruh Master Registry dan OHLCV historis yang sudah ada.
- Menjadikan `stock_technical_snapshot` sebagai snapshot analisis terbaru untuk dashboard.
- Mengejar ketertinggalan `stock_technical_history` hingga 20 sesi terbaru per saham ketika EOD diperbarui.
- Mempertahankan Dynamic Top 150 sebagai universe prioritas, tanpa menghapus peluang di luar Top 150.
- Memisahkan Top 3 Actionable (Risk Gate), Top 10 Dynamic Top 150, dan peluang di luar Top 150.
- Menambahkan TP2 untuk Daily Trading dan Weekly Swing.
- Memperbaiki Single Stock Research agar menggabungkan technical history dengan snapshot terbaru, termasuk Support/Resistance.
- Menambahkan jadwal EOD otomatis melalui GitHub Actions pada hari kerja pukul 17:15 WIB (10:15 UTC), selain pemicu manual dari aplikasi.
- Menandai job sebagai `COMPLETED_ANALYSIS_FAILED` apabila pengumpulan EOD selesai tetapi refresh analisis gagal.

## Formula rencana transaksi awal

Level adalah referensi riset EOD, bukan harga eksekusi atau jaminan hasil.

| Horizon | Stop Loss | TP1 | TP2 | R/R TP1 | R/R TP2 |
|---|---:|---:|---:|---:|---:|
| Daily Trading | 1.0 ATR | 2.0 ATR | 3.0 ATR | 1:2 | 1:3 |
| Weekly Swing | 1.5 ATR | 3.0 ATR | 4.0 ATR | 1:2 | 1:2.67 |

Top 3 Actionable hanya menampilkan saham yang berada dalam Dynamic Top 150, berstatus Data Quality OK, memiliki label dan sinyal BUY/STRONG CANDIDATE, skor minimal 65, rencana entry/SL/TP valid, dan R/R TP1 minimal 1:2. Bila tidak ada yang lolos, aplikasi menampilkan keadaan kosong; sistem tidak memaksakan kandidat.

Parameter ATR ini merupakan baseline model V3.8.0 dan **harus divalidasi dengan backtest out-of-sample** sebelum dipakai sebagai keputusan transaksi nyata. Entry menggunakan Close EOD; harga eksekusi berikutnya dapat berbeda karena gap, biaya, slippage, likuiditas, dan kondisi pasar.

## Arsitektur data

- `stock_master_registry`: sumber referensi saham; seluruh kandidat tetap dipertahankan.
- `stock_eod_history`: sumber OHLCV EOD.
- `stock_dynamic_universe`: histori keanggotaan dan ranking Dynamic Top 150.
- `stock_technical_history`: histori fitur, scoring dan sinyal; V3.8.0 mengisi sesi teknikal terbaru yang belum tersimpan (maksimum 20 sesi catch-up per saham per refresh).
- `stock_technical_snapshot`: output analisis terbaru untuk screener dan dashboard.
- `technical_indicators`: tabel indikator terpisah yang sudah ada pada instalasi tertentu; tidak menjadi sumber utama screener V3.8.0. Screener memakai history/snapshot.
- `quantitative_scores` dan `trading_signals`: tabel terpisah yang tidak digunakan sebagai output utama V3.8.0; scoring dan signal yang aktif disimpan pada tabel technical history/snapshot.

Tidak ada proses yang menghapus Master Registry atau OHLCV historis. Refresh hanya membersihkan baris snapshot dan Dynamic Top 150 yang sudah tidak termasuk komposisi baru pada tanggal yang sama; tanggal historis lain tetap dipertahankan.

## Menjalankan lokal

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Atur `DATABASE_URL` pada environment atau `.streamlit/secrets.toml` lokal. Jangan memasukkan password/connection string ke Git, ZIP publik, atau chat.

## Deployment

Ikuti `V3_8_DEPLOYMENT_GUIDE_ID.md` dan `GITHUB_ACTIONS_DEPLOYMENT_GUIDE_ID.md`. Deploy sebagai aplikasi privat dan lindungi Neon dengan secret. Workflow otomatis memerlukan GitHub Actions Secret `DATABASE_URL`; tombol manual dari aplikasi juga memerlukan Streamlit Secret `GITHUB_ACTIONS_TOKEN` dan `GITHUB_REPOSITORY`.

GitHub cron menggunakan UTC. Jadwal 10:15 UTC berarti 17:15 WIB. Jadwal berjalan Senin–Jumat; GitHub cron tidak memahami kalender libur BEI, sehingga pada hari libur data terakhir yang tersedia dapat tetap menjadi tanggal snapshot.

Sumber harga tetap Yahoo Finance EOD, bukan feed resmi BEI.

## Pengujian

```bash
python -m compileall -q .
python -m pytest tests -q
```

Uji otomatis memvalidasi fungsi perhitungan, rasio risiko/imbalan, catch-up technical history, utilitas data, konfigurasi cloud, dan kontrak visual source. Uji integrasi ke Neon harus dilakukan setelah deploy menggunakan secret database milik pengguna; paket ini tidak membawa kredensial dan tidak menjalankan migrasi pada database pengguna.
