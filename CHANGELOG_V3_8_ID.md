# Changelog V3.8.0

## Perbaikan inti

- EOD worker kini menjalankan refresh analisis dan mencatat kegagalan refresh sebagai `COMPLETED_ANALYSIS_FAILED`.
- `refresh_phase2` melakukan catch-up maksimal 20 sesi technical history per simbol, memakai OHLCV terbaru sebagai input rolling indikator.
- History dan snapshot kini menggunakan model entry/SL/TP1/TP2 yang memiliki target R/R awal 1:2 pada TP1.
- Dynamic Top 150 dibangun ulang secara idempoten per tanggal; keanggotaan stale untuk tanggal yang sama dibersihkan tanpa menyentuh Master Registry atau tanggal historis lainnya.
- Single Stock Research menggabungkan `stock_technical_history` dan `stock_technical_snapshot`. Perbaikan ini menghindari query yang meminta Support/Resistance dari history padahal kolomnya hanya ada pada snapshot.
- Screener memisahkan Top 3 Actionable, Top 10 Dynamic Top 150, dan peluang di luar Top 150.
- Risk Gate Top 3 mensyaratkan Top 150, Data Quality OK, label/sinyal BUY atau STRONG, skor minimal 65, rencana harga valid, dan R/R TP1 minimal 1:2.
- GitHub Actions menambahkan jadwal otomatis weekdays 17:15 WIB (10:15 UTC), di samping workflow manual.
- `stock_data_status.rows_stored` mencatat jumlah baris upsert pada SUCCESS dan mempertahankan angka sebelumnya pada NO_DATA/ERROR.

## Kompatibilitas

- Perubahan database bersifat additive: hanya menambah kolom TP2 dan model_version pada snapshot jika belum ada.
- Tidak ada DROP/TRUNCATE/restore database.
- Master Registry dan OHLCV historis dipertahankan.
- `quantitative_scores` dan `trading_signals` tetap bukan tabel output utama V3.8; output aktif tersimpan pada technical history/snapshot.

## Batasan validasi

- ATR plan adalah baseline riset dan belum dibuktikan sebagai strategi unggul oleh backtest out-of-sample.
- Provider data tetap Yahoo Finance EOD.
- Paket belum dihubungkan ke Neon pengguna atau dideploy ke hosting dari lingkungan ini.
