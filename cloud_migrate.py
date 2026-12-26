#!/usr/bin/env python
"""Safe PostgreSQL export/restore helper for ANAK HASIAN MASTER ANALISA SAHAM.

Examples:
  python cloud_migrate.py export --output "%USERPROFILE%\\Downloads\\master_analysis_idx_cloud.dump"
  python cloud_migrate.py restore --input "%USERPROFILE%\\Downloads\\master_analysis_idx_cloud.dump"
  python cloud_migrate.py verify

Passwords/connection strings are prompted with getpass when they are not supplied
through SOURCE_DATABASE_URL / DATABASE_URL or TARGET_DATABASE_URL environment
variables. Passwords are passed to pg_dump/pg_restore through the child-process
PGPASSWORD environment, never printed by this script.
"""
from __future__ import annotations

import argparse
import getpass
import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5432
DEFAULT_USER = "postgres"
DEFAULT_DB = "master_analysis_idx"
CORE_TABLES = [
    "stock_master_registry",
    "stock_eod_history",
    "stock_data_status",
    "data_collection_log",
    "stock_technical_snapshot",
    "stock_dynamic_universe",
    "stock_technical_history",
    "backtest_runs",
    "backtest_trades",
    "backtest_forward_returns",
    "backtest_portfolio_daily",
]


def find_pg_tool(tool_name: str) -> str:
    found = shutil.which(tool_name)
    if found:
        return found
    # Common Windows PostgreSQL installer locations.
    candidates = glob.glob("C:\\Program Files\\PostgreSQL\\*\\bin\\" + tool_name + ".exe")
    if candidates:
        def version_key(path: str) -> tuple[int, ...]:
            parent = Path(path).parent.parent.name
            try:
                return tuple(int(v) for v in parent.split("."))
            except ValueError:
                return (0,)
        return sorted(candidates, key=version_key, reverse=True)[0]
    raise RuntimeError(
        f"{tool_name} tidak ditemukan. Instal PostgreSQL Command Line Tools "
        "atau tambahkan folder PostgreSQL\\bin ke PATH Windows."
    )


def source_url() -> Any:
    raw = (os.getenv("SOURCE_DATABASE_URL") or os.getenv("DATABASE_URL") or "").strip()
    if raw:
        return make_url(raw)
    print("Koneksi sumber lokal: localhost:5432 / database master_analysis_idx / user postgres")
    password = getpass.getpass("Masukkan password PostgreSQL lokal (input tersembunyi): ")
    if not password:
        raise RuntimeError("Password lokal kosong; proses dibatalkan.")
    return URL.create(
        "postgresql+psycopg", username=DEFAULT_USER, password=password,
        host=DEFAULT_HOST, port=DEFAULT_PORT, database=DEFAULT_DB,
    )


def target_url() -> Any:
    raw = (os.getenv("TARGET_DATABASE_URL") or "").strip()
    if not raw:
        raw = getpass.getpass("Tempel connection string PostgreSQL CLOUD (input tersembunyi): ").strip()
    if not raw:
        raise RuntimeError("Connection string target kosong; proses dibatalkan.")
    return make_url(raw)


def normalize_sqlalchemy_url(url: Any) -> Any:
    driver = url.drivername
    if driver in {"postgresql", "postgres"} or driver == "postgresql+psycopg2":
        return url.set(drivername="postgresql+psycopg")
    if driver != "postgresql+psycopg":
        raise RuntimeError(f"Driver PostgreSQL tidak dikenali: {driver}")
    return url


def libpq_args(url: Any) -> tuple[list[str], dict[str, str]]:
    if not url.host or not url.database or not url.username:
        raise RuntimeError("Connection string harus memuat host, database, dan username.")
    args = [
        "--host", str(url.host),
        "--port", str(url.port or 5432),
        "--username", str(url.username),
        "--dbname", str(url.database),
        "--no-password",
    ]
    env = os.environ.copy()
    if url.password:
        env["PGPASSWORD"] = url.password
    query = dict(url.query or {})
    sslmode = query.get("sslmode")
    if isinstance(sslmode, (list, tuple)):
        sslmode = sslmode[0] if sslmode else None
    if sslmode:
        env["PGSSLMODE"] = str(sslmode)
    elif str(url.host).endswith(".neon.tech"):
        env["PGSSLMODE"] = "require"
    channel_binding = query.get("channel_binding")
    if channel_binding:
        env["PGCHANNELBINDING"] = str(channel_binding)
    return args, env


def check_connection(url: Any) -> dict[str, Any]:
    sqlalchemy_url = normalize_sqlalchemy_url(url)
    engine = create_engine(sqlalchemy_url, pool_pre_ping=True, connect_args={"connect_timeout": 15})
    try:
        with engine.connect() as conn:
            row = conn.execute(text("SELECT current_database() AS db, current_user AS usr, version() AS version")).mappings().one()
            return dict(row)
    finally:
        engine.dispose()


def export_database(output: Path) -> None:
    pg_dump = find_pg_tool("pg_dump")
    pg_restore = find_pg_tool("pg_restore")
    url = source_url()
    info = check_connection(url)
    pg_dump_version = subprocess.run([pg_dump, "--version"], check=True, capture_output=True, text=True).stdout.strip()
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    args, env = libpq_args(url)
    command = [pg_dump, "--format=custom", "--no-owner", "--no-acl", "--verbose", *args, "--file", str(output)]
    print(f"Database sumber terhubung: {info['db']} sebagai {info['usr']}")
    print(f"Server: {str(info['version']).splitlines()[0]}")
    print(f"Client: {pg_dump_version}")
    print("Pilih database cloud dengan versi mayor PostgreSQL yang sama bila provider menyediakannya.")
    print("Membuat backup database lengkap. Password tidak ditampilkan...")
    subprocess.run(command, check=True, env=env)
    # Verify archive index before telling the user that the backup is usable.
    listing = subprocess.run([pg_restore, "--list", str(output)], check=True, capture_output=True, text=True)
    item_count = sum(1 for line in listing.stdout.splitlines() if line.strip() and not line.lstrip().startswith(";") )
    if output.stat().st_size <= 0 or item_count <= 0:
        raise RuntimeError("Backup tidak valid atau kosong. Jangan lanjut ke tahap restore.")
    print("\nBACKUP BERHASIL")
    print(f"File: {output}")
    print(f"Ukuran: {output.stat().st_size / (1024 * 1024):,.2f} MB")
    print(f"Objek database dalam arsip: {item_count:,}")
    print("Simpan file backup ini di luar repository GitHub. Jangan upload ke repository publik.")


def target_public_table_count(url: Any) -> int:
    engine = create_engine(normalize_sqlalchemy_url(url), pool_pre_ping=True, connect_args={"connect_timeout": 15})
    try:
        with engine.connect() as conn:
            return int(conn.execute(text("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")).scalar_one())
    finally:
        engine.dispose()


def verify_database(url: Any) -> None:
    engine = create_engine(normalize_sqlalchemy_url(url), pool_pre_ping=True, connect_args={"connect_timeout": 15})
    try:
        with engine.connect() as conn:
            print("\nVERIFIKASI DATABASE CLOUD")
            total = 0
            for table in CORE_TABLES:
                exists = conn.execute(text("SELECT to_regclass(:table_name) IS NOT NULL"), {"table_name": f"public.{table}"}).scalar_one()
                if not exists:
                    print(f"{table:32} BELUM ADA")
                    continue
                count = int(conn.execute(text(f'SELECT COUNT(*) FROM public."{table}"')).scalar_one())
                total += count
                print(f"{table:32} {count:>12,} baris")
            print(f"Total baris pada tabel inti yang ditemukan: {total:,}")
    finally:
        engine.dispose()


def restore_database(source_file: Path) -> None:
    pg_restore = find_pg_tool("pg_restore")
    source_file = source_file.expanduser().resolve()
    if not source_file.is_file() or source_file.stat().st_size <= 0:
        raise RuntimeError(f"File backup tidak ditemukan atau kosong: {source_file}")
    url = target_url()
    info = check_connection(url)
    existing_tables = target_public_table_count(url)
    if existing_tables:
        raise RuntimeError(
            f"Database target '{info['db']}' sudah memiliki {existing_tables} tabel public. "
            "Restore dibatalkan agar tidak menimpa data. Buat database cloud baru yang kosong."
        )
    args, env = libpq_args(url)
    command = [pg_restore, "--no-owner", "--no-acl", "--no-tablespaces", "--exit-on-error", "--single-transaction", *args, str(source_file)]
    print(f"Target terhubung: {info['db']} sebagai {info['usr']}")
    print("Restore database lengkap ke database target yang kosong. Password tidak ditampilkan...")
    subprocess.run(command, check=True, env=env)
    verify_database(url)
    print("\nRESTORE BERHASIL. Database lokal tidak disentuh dan tetap menjadi cadangan.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrasi aman PostgreSQL untuk Streamlit Cloud")
    sub = parser.add_subparsers(dest="action", required=True)
    p_export = sub.add_parser("export", help="Backup database lokal menjadi custom-format dump")
    p_export.add_argument("--output", type=Path, default=Path.home() / "Downloads" / "master_analysis_idx_cloud.dump")
    p_restore = sub.add_parser("restore", help="Restore dump ke database cloud kosong")
    p_restore.add_argument("--input", type=Path, required=True)
    p_verify = sub.add_parser("verify", help="Periksa tabel dan jumlah baris database cloud")
    args = parser.parse_args()
    try:
        if args.action == "export":
            export_database(args.output)
        elif args.action == "restore":
            restore_database(args.input)
        elif args.action == "verify":
            url = target_url()
            verify_database(url)
        return 0
    except subprocess.CalledProcessError as exc:
        print(f"\nPerintah PostgreSQL gagal dengan kode {exc.returncode}. Periksa versi client, koneksi, dan log di atas.", file=sys.stderr)
        return int(exc.returncode or 1)
    except Exception as exc:
        print(f"\nPROSES DIBATALKAN: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
