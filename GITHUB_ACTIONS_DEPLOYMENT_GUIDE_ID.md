# Phase 2.4.1 — GitHub Actions Cloud EOD Scanner (tanpa Render Worker)

## 1. Upload source
Upload seluruh isi ZIP ini ke repository `Sangsir91/anak-hasian-master-analisa-saham`, branch `main`, replace file yang sama. Pastikan folder `.github/workflows/eod_scan.yml` ikut ter-upload. Jangan upload `.streamlit/secrets.toml` atau kredensial.

## 2. GitHub Actions secret
Di GitHub repository: Settings → Secrets and variables → Actions → New repository secret.
- Name: `DATABASE_URL`
- Secret: Neon PostgreSQL connection string yang sama dengan aplikasi Streamlit.

## 3. Streamlit Community Cloud secrets
Di pengaturan aplikasi Streamlit → Settings → Secrets, tambahkan:

```toml
GITHUB_ACTIONS_TOKEN = "<GitHub fine-grained PAT>"
GITHUB_REPOSITORY = "Sangsir91/anak-hasian-master-analisa-saham"
```

Buat fine-grained PAT dengan akses hanya ke repository ini dan permission Actions: Read and write. Token hanya disimpan di Streamlit Secrets, jangan commit ke GitHub dan jangan kirim lewat chat.

## 4. Enable Actions
GitHub repository → Actions. Jika diminta, enable workflows. Pastikan workflow `ANAK HASIAN EOD Scan` tampil.

## 5. Cara operasi
Klik Data Center → EOD Data Collection → konfirmasi → UPDATE & SCAN SELURUH SAHAM. Streamlit membuat job/items di Neon lalu memanggil GitHub workflow_dispatch. GitHub runner memproses antrean dan keluar setelah satu job selesai. Laptop/HP boleh sleep atau browser ditutup.

## 6. Biaya dan batasan
GitHub menyatakan standard GitHub-hosted runners gratis dan unlimited untuk repository public. Jangan gunakan larger runners. GitHub Actions tetap tunduk pada batas waktu job; workflow diberi timeout 350 menit. Jika proses melebihi batas, perlu rancangan resume/chunking tambahan. Repository public berarti kode dapat dilihat publik. Lindungi database dengan secret dan jangan menyimpan data pribadi/credential di repository.

## 7. Penting
- Hapus/tidak perlu membuat Render Background Worker; tidak perlu layanan Render berbayar.
- Yahoo Finance tetap sumber data EOD (bukan feed resmi BEI).
- Streamlit Secrets dan GitHub Actions Secrets adalah dua tempat terpisah: `GITHUB_ACTIONS_TOKEN` berada di Streamlit; `DATABASE_URL` berada di GitHub Actions Secrets.
- Gunakan Neon pooled URL untuk koneksi normal. Jangan tampilkan URL/password di screenshot/chat.
