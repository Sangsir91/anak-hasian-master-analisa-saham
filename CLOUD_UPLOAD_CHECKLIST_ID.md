# Checklist upload GitHub dan deploy Streamlit

## Repository GitHub baru
- [ ] Buat repo `anak-hasian-master-analisa-saham` (disarankan Private).
- [ ] Upload isi folder paket ke root repo, bukan file ZIP-nya.
- [ ] Pastikan app.py berada di root.
- [ ] Pastikan `.streamlit/config.toml` dan `requirements.txt` ada.
- [ ] Jangan upload `.streamlit/secrets.toml`, `.dump`, `.env`, atau file backup.

## Database
- [ ] Buat PostgreSQL cloud project/database kosong.
- [ ] Buat backup lokal dengan `cloud_migrate.py export`.
- [ ] Simpan dump di luar folder repository.
- [ ] Restore ke database cloud kosong dengan `cloud_migrate.py restore`.
- [ ] Cocokkan jumlah baris tabel inti.
- [ ] Simpan database lokal sebagai backup.

## Streamlit Community Cloud
- [ ] Hubungkan akun GitHub.
- [ ] Create app dari repo baru, branch main, entrypoint app.py.
- [ ] Python 3.12.
- [ ] Masukkan DATABASE_URL PostgreSQL cloud di Secrets.
- [ ] Deploy.
- [ ] Ubah Sharing menjadi Private / Only specific people.
- [ ] Uji dari laptop.
- [ ] Uji URL yang sama dari HP.
