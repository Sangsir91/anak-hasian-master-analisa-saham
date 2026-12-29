# V3.8.0 — GitHub Actions EOD Scanner

## Secrets

Repository → Settings → Secrets and variables → Actions:

- `DATABASE_URL`: Neon PostgreSQL connection string.

Streamlit Community Cloud Secrets untuk pemicu manual:

```toml
GITHUB_ACTIONS_TOKEN = "<fine-grained PAT dengan Actions read/write>"
GITHUB_REPOSITORY = "<owner>/<repository>"
```

Jangan commit atau mengirim kredensial ke chat.

## Cara kerja

- Tombol manual aplikasi membuat `eod_scan_jobs` dan `eod_scan_job_items`, lalu memanggil GitHub `workflow_dispatch`. Workflow menjalankan `python eod_worker.py --once`.
- Jadwal otomatis menjalankan `python eod_worker.py --scheduled`. Worker membuat satu job idempoten per tanggal UTC dan memasukkan semua saham dengan `registry_status='ACTIVE'` dari `stock_master_registry`.
- Jadwal: 10:15 UTC = 17:15 WIB, Senin–Jumat.
- Concurrency group mencegah dua EOD workflow berjalan bersamaan.
- Setiap saham dicatat di `eod_scan_job_items` dan `data_collection_log`.
- Status `NO_DATA` tidak mengeluarkan saham dari Master Registry.
- Setelah EOD sukses tanpa status ERROR, worker menjalankan `refresh_phase2()` untuk menghitung snapshot, catch-up technical history, dan Dynamic Top 150.
- Jika refresh analisis gagal, job ditandai `COMPLETED_ANALYSIS_FAILED` dan workflow gagal agar masalah terlihat.

## Batasan

GitHub cron menggunakan UTC, dapat terlambat beberapa menit, dan tidak memakai kalender libur BEI. Pada tanggal libur bursa, snapshot dapat tetap menggunakan tanggal perdagangan terakhir yang tersedia dari Yahoo Finance. Sumber harga adalah Yahoo Finance EOD, bukan feed resmi BEI.

Workflow memiliki timeout 350 menit. Bila job mencapai batas waktu, gunakan job monitor dan mekanisme recovery item stale yang sudah ada; jangan membuat job duplikat tanpa memeriksa antrean.
