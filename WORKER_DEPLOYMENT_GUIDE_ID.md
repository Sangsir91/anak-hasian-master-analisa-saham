# SUPERSEDED — DO NOT DEPLOY PAID RENDER WORKER

This guide is retained for historical reference only. Phase 2.4.1 uses GitHub Actions. Follow `GITHUB_ACTIONS_DEPLOYMENT_GUIDE_ID.md`.

# Panduan Deployment — Phase 2.4.0 Cloud Background EOD Worker

## A. Upload source code
Upload seluruh isi ZIP ini ke repository `Sangsir91/anak-hasian-master-analisa-saham` pada branch `main`, replace file yang sama. Jangan upload `.streamlit/secrets.toml`; jangan menaruh password/URL database di GitHub.

## B. Render Background Worker
- Name: `ah-eod-background-worker`
- Runtime: Python 3
- Branch: `main`
- Region: Singapore
- Build Command: `pip install -r requirements.txt`
- Start Command: `python eod_worker.py`
- Environment variable: `DATABASE_URL` = connection string Neon yang sama dengan aplikasi Streamlit. Masukkan di Render Environment, bukan GitHub.
- Jangan klik Deploy sebelum source code Phase 2.4.0 sudah masuk GitHub.

## C. Cara kerja
1. Streamlit menambahkan satu job dan 946 (atau sebanyak registry aktif) item ke antrean Neon.
2. Worker mengambil job QUEUED dan memproses simbol satu per satu di server.
3. Progress dan hasil setiap simbol disimpan di Neon.
4. Laptop Sleep, browser ditutup, atau HP mati tidak menghentikan worker.
5. Jika worker restart, item RUNNING yang stale dipulihkan menjadi PENDING.
6. Error dicoba ulang satu kali tambahan; jika tetap gagal, job berstatus COMPLETED_WITH_ERRORS dan analisis otomatis dilewati.
7. Jika seluruh item selesai tanpa ERROR (SUCCESS atau NO_DATA), worker menjalankan refresh_phase2 untuk snapshot teknikal dan Dynamic Top 150.

## D. Catatan operasional
- NO_DATA dihitung sebagai hasil terminal dan tidak menghapus simbol dari registry.
- EOD source tetap Yahoo Finance, bukan feed resmi BEI.
- Database existing dipertahankan; schema antrean dibuat dengan CREATE TABLE IF NOT EXISTS.
- Gunakan Neon pooled connection string untuk aplikasi/worker normal. Jangan menampilkan kredensial di screenshot/chat.
- Setelah upload GitHub, tunggu Streamlit Community Cloud selesai redeploy. Baru deploy Render Worker.
