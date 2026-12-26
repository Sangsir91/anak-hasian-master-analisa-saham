# ANAK HASIAN MASTER ANALISA SAHAM — Panduan Deployment Cloud

Build sumber: Phase 2.3.3.4 Brand Identity Update  
Cloud preparation: Phase 2.3.3.5 Cloud Deployment Preparation

## Isi paket

- Seluruh source aplikasi Phase 2.3.3.4, termasuk TradingView, Sector Explorer, Daily/Weekly, Strategy Lab dan Portfolio Monitor.
- `cloud_config.py`: pembacaan `DATABASE_URL` dari environment atau `st.secrets`, termasuk normalisasi URL PostgreSQL ke driver psycopg v3.
- `cloud_migrate.py`: backup lokal `pg_dump` dan restore aman ke database cloud kosong.
- `.gitignore` dan `.streamlit/secrets.toml.example`.

## Arsitektur target

Browser laptop/HP -> Streamlit Community Cloud -> PostgreSQL cloud.

Jangan menggunakan `localhost` sebagai host database di Streamlit Cloud. `localhost` di server cloud menunjuk ke server aplikasi itu sendiri, bukan laptop pengguna.

## Keamanan penting

1. Buat repository GitHub khusus aplikasi ini, misalnya `anak-hasian-master-analisa-saham`, dan pilih Private. Repository `master-analis-saham-v17` pada screenshot saat ini menampilkan struktur/versi sumber yang berbeda; jangan menimpanya agar proyek lama tetap aman.
2. Jangan commit `.streamlit/secrets.toml`, `.env`, connection string, file `.dump`, atau backup database.
3. Aplikasi memiliki menu Data Center yang bisa memperbarui registry dan data. Deploy sebagai aplikasi Private di Streamlit Community Cloud dan hanya beri akses kepada akun sendiri, kecuali memang ingin berbagi.
4. Database cloud sebaiknya menggunakan role pemilik aplikasi yang hanya memiliki hak pada database aplikasi. Simpan kredensial hanya di Streamlit Secrets.
5. Database lokal tidak dihapus; pertahankan sebagai backup sampai migrasi diverifikasi.

## A. Siapkan PostgreSQL cloud

Panduan contoh memakai Neon PostgreSQL, yang juga didokumentasikan oleh Streamlit. Buat project/database cloud baru dan kosong. Pertama jalankan langkah backup lokal untuk melihat versi mayor PostgreSQL sumber. Pilih PostgreSQL versi mayor yang sama jika provider menyediakannya. Catatan provider: dokumentasi Neon yang diperiksa pada 27 Desember 2026 menyebut dukungan PostgreSQL 14–17; bila server lokal lebih baru dari itu, jangan lanjutkan restore ke Neon sebelum kita memilih target yang kompatibel. Pilih region terdekat yang tersedia (mis. Singapore bila tersedia).

Ambil connection string dari dashboard provider. Untuk pemindahan database gunakan endpoint direct/unpooled jika tersedia. Untuk aplikasi gunakan connection string provider yang direkomendasikan bagi aplikasi server (Neon pooled endpoint dapat dipakai untuk app bila disediakan).

## B. Backup database lokal di Windows

Prasyarat: PostgreSQL Command Line Tools (`pg_dump` dan `pg_restore`) terpasang. Pastikan versi client sesuai atau lebih baru daripada server sumber.

Buka CMD pada folder hasil ekstraksi paket. Jalankan:

```cmd
python cloud_migrate.py export --output "%USERPROFILE%\Downloads\master_analysis_idx_cloud.dump"
```

Jika environment `DATABASE_URL` tersedia, skrip memakainya. Jika tidak, skrip meminta password PostgreSQL lokal secara tersembunyi dan memakai default localhost:5432, user postgres, database master_analysis_idx.

Skrip membuat custom-format backup seluruh database (schema, data, sequence, index, tabel snapshot, backtest dan portfolio) serta memeriksa bahwa arsip dapat dibaca.

**Jangan upload file `.dump` ke GitHub.** File backup berisi data database dan harus disimpan secara privat.

## C. Restore ke database cloud kosong

Jalankan:

```cmd
python cloud_migrate.py restore --input "%USERPROFILE%\Downloads\master_analysis_idx_cloud.dump"
```

Skrip meminta connection string cloud melalui input tersembunyi. Target harus benar-benar database baru/kosong. Jika menemukan tabel pada schema public, skrip membatalkan restore dan tidak menimpa data.

Sesudah restore, skrip menampilkan jumlah baris tabel inti. Pastikan `stock_master_registry`, `stock_eod_history`, `stock_technical_snapshot`, `stock_dynamic_universe`, `backtest_runs`, `backtest_trades`, dan `backtest_portfolio_daily` sesuai dengan database sumber.

## D. Upload source ke GitHub

1. Buat repository baru khusus, misalnya `anak-hasian-master-analisa-saham`, jangan menimpa repository scanner/versi lama.
2. Pilih Private bila ingin aplikasi pribadi.
3. Ekstrak ZIP deployment dan upload **isi foldernya** ke root repository. Jangan upload ZIP sebagai satu file saja.
4. Pastikan `app.py`, `requirements.txt`, `cloud_config.py`, `phase2_engine.py`, `backtest_engine.py`, `portfolio_engine.py`, `tradingview_chart.py`, `data_ops_utils.py`, `.streamlit/config.toml`, `sql/`, dan `tests/` berada di repository.
5. Pastikan tidak ada `secrets.toml`, `.dump`, atau password yang di-commit.

## E. Deploy ke Streamlit Community Cloud

1. Buka https://share.streamlit.io dan login menggunakan GitHub.
2. Pilih Create app, lalu repository khusus yang baru dibuat, branch `main`, entrypoint `app.py`.
3. Di Advanced settings, pilih Python 3.12.
4. Di Secrets, masukkan satu baris (gunakan connection string cloud, bukan lokal):

```toml
DATABASE_URL = "postgresql+psycopg://DB_USER:DB_PASSWORD@DB_HOST:5432/DB_NAME?sslmode=require"
```

Ubah placeholder sesuai connection string dari provider. Untuk provider yang memberi `postgresql://`, ubah awalan menjadi `postgresql+psycopg://`. Jangan mengirim password ke chat atau memasukkannya ke GitHub.
5. Deploy dan tunggu sampai app sehat.
6. Di App settings > Sharing, pilih **Only specific people can view this app**. Jangan biarkan aplikasi yang memiliki menu tulis database terbuka untuk publik.
7. Uji di laptop. Buka URL yang sama di HP dan login dengan akun yang diundang/diotorisasi.

## F. Validasi setelah deployment

- Executive Dashboard: 946 registry; OHLCV sekitar 429 ribu; EOD/snapshot sesuai sumber.
- Daily Screener: setup, ranking, Sector Explorer, Trading Plan.
- Weekly Screener: setup, ranking dan Sector Explorer.
- Single Stock Research: TradingView Advanced Chart beserta BB, Volume, RSI dan MACD; data internal PostgreSQL tetap tersedia.
- Strategy Lab: snapshot historis, run backtest dan hasil lama.
- Portfolio Monitor: history run, equity curve dan posisi simulasi.
- Data Center: mapping IDX-IC, OHLCV dan data operations log.

Jangan jalankan ulang seluruh pengumpulan EOD hanya untuk memvalidasi migrasi.

## Catatan operasional

- Yahoo Finance adalah provider EOD yang ditampilkan aplikasi saat ini, bukan feed resmi BEI.
- Deploy ke Streamlit Cloud tidak otomatis membuat pengumpulan EOD terjadwal. Pengumpulan data dari UI tetap dijalankan manual; otomatisasi terjadwal merupakan pekerjaan terpisah.
- Streamlit Community Cloud adalah layanan berbagi/deploy aplikasi, bukan server database. Backup dan kapasitas PostgreSQL mengikuti provider database yang dipilih.
- Data TradingView berasal dari TradingView; snapshot, technical score dan trading plan internal berasal dari PostgreSQL. Angkanya dapat berbeda karena sumber data/waktu pembaruan berbeda.
