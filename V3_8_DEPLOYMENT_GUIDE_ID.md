# Panduan Deployment MASTER ANALISA SAHAM V3.8.0

## 1. Backup dan keamanan sebelum deploy

1. Simpan ZIP/source lama sebagai rollback.
2. Pastikan Neon memiliki backup/PITR yang sesuai dengan paket dan kebijakan akun.
3. Jangan mengirim `DATABASE_URL`, password, PAT, atau file backup ke chat/GitHub.
4. Jangan menghapus atau membuat ulang Neon project/database.

## 2. Update source aplikasi

1. Ekstrak ZIP V3.8.0.
2. Upload isi ZIP ke repository aplikasi yang benar, branch deployment yang dipakai Streamlit.
3. Pertahankan `.streamlit/secrets.toml` hanya pada pengaturan secret hosting; jangan commit file secret lokal.
4. Pastikan folder `.github/workflows/eod_scan.yml` ikut ter-upload.
5. `requirements.txt` tetap memerlukan Streamlit, pandas, SQLAlchemy, psycopg, yfinance dan Plotly.

## 3. Secrets

Di Streamlit Community Cloud:

```toml
DATABASE_URL = "<Neon PostgreSQL connection string>"
GITHUB_ACTIONS_TOKEN = "<fine-grained GitHub PAT dengan Actions read/write>"
GITHUB_REPOSITORY = "<owner>/<repository>"
```

Di GitHub repository → Settings → Secrets and variables → Actions:

- `DATABASE_URL` = connection string Neon yang sesuai.

Gunakan repository private dan akses aplikasi dibatasi. PAT hanya diperlukan untuk tombol pemicu EOD manual dari aplikasi; workflow cron terjadwal memakai `DATABASE_URL` GitHub Actions Secret.

## 4. Perubahan database V3.8.0

Pada saat `refresh_phase2()` dijalankan, `ensure_phase2_tables()` menerapkan DDL additive `CREATE TABLE IF NOT EXISTS` dan `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` untuk `daily_tp2`, `swing_tp2`, dan `model_version` pada `stock_technical_snapshot`.

Alternatif pemeriksaan/manual migration sebelum refresh:

```sql
ALTER TABLE public.stock_technical_snapshot
    ADD COLUMN IF NOT EXISTS daily_tp2 NUMERIC(20,6);
ALTER TABLE public.stock_technical_snapshot
    ADD COLUMN IF NOT EXISTS swing_tp2 NUMERIC(20,6);
ALTER TABLE public.stock_technical_snapshot
    ADD COLUMN IF NOT EXISTS model_version TEXT DEFAULT 'V3.8.0';
```

Jangan menjalankan DROP, TRUNCATE, atau restore database. File `sql/v3_8_additive.sql` menambahkan dua kolom TP2 serta kolom metadata `model_version`; tidak ada perintah DROP, TRUNCATE, atau penghapusan data.

## 5. EOD otomatis dan manual

- Otomatis: GitHub Actions berjalan Senin–Jumat pukul 17:15 WIB (10:15 UTC), membuat job idempoten dengan seluruh simbol `registry_status='ACTIVE'`, lalu memproses job.
- Manual: Data Center → EOD Data Collection membuat job/items di Neon lalu men-trigger `workflow_dispatch`; worker menjalankan `python eod_worker.py --once`.
- `NO_DATA` tetap merupakan status terminal non-error dan saham tetap ada di Master Registry.
- Bila EOD selesai tetapi refresh analisis gagal, job diberi status `COMPLETED_ANALYSIS_FAILED` agar masalah tidak tersembunyi di balik status `COMPLETED`.

GitHub cron berjalan pada hari kerja, bukan kalender libur BEI, dan waktu eksekusi cron dapat mengalami keterlambatan dari GitHub. Saat hari libur, provider dapat hanya mengembalikan tanggal perdagangan sebelumnya. Periksa tanggal `latest_trade_date` sebelum menggunakan snapshot.

## 6. Setelah deploy: checklist verifikasi

1. Buka aplikasi; pastikan Executive Dashboard memuat snapshot dan tanggal EOD.
2. Buka Strategy Lab dan jalankan pembaruan analisis satu kali bila diperlukan.
3. Periksa Neon `stock_technical_snapshot`: tanggal terbaru, `daily_tp2`, `swing_tp2` terisi pada kandidat valid.
4. Periksa `stock_technical_history`: sesi yang tertinggal terisi hingga tanggal terbaru (hingga maksimum 20 sesi catch-up per saham dalam satu refresh).
5. Periksa `stock_dynamic_universe`: tanggal terbaru memiliki maksimal 150 simbol unik, ranking 1–150.
6. Buka Single Stock Research: chart internal harus menggabungkan technical history dan snapshot terbaru, serta menampilkan MA dan Support/Resistance.
7. Buka Daily Trading/Weekly Swing: Top 3 Actionable harus hanya menampilkan kandidat yang lolos Risk Gate. Bila kosong, itu hasil yang valid.
8. Buka GitHub Actions dan periksa log worker. Konfirmasi EOD job status serta jumlah `SUCCESS`, `NO_DATA`, `ERROR`, dan hasil refresh analisis.

Tidak ada langkah dalam panduan ini yang mengharuskan menghapus registry, OHLCV, snapshot historis, atau database Neon.
