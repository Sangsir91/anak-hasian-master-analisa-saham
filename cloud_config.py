"""Cloud-safe configuration helpers for ANAK HASIAN MASTER ANALISA SAHAM."""
from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any


def resolve_database_url(
    secrets: Any | None = None,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Resolve DATABASE_URL from environment or Streamlit secrets.

    Community Cloud secrets are exposed through ``st.secrets`` and do not need
    (and should not be stored in) a committed ``.streamlit/secrets.toml`` file.
    The package installs psycopg v3, so plain PostgreSQL URLs are normalized to
    SQLAlchemy's explicit ``postgresql+psycopg`` driver.
    """
    env = environ if environ is not None else os.environ
    value = str(env.get("DATABASE_URL", "") or "").strip()

    if not value and secrets is not None:
        try:
            if isinstance(secrets, Mapping):
                value = str(secrets.get("DATABASE_URL", "") or "").strip()
            else:
                value = str(secrets.get("DATABASE_URL", "") or "").strip()
        except Exception:
            value = ""

    if value.startswith("postgres://"):
        value = "postgresql+psycopg://" + value[len("postgres://"): ]
    elif value.startswith("postgresql://"):
        value = "postgresql+psycopg://" + value[len("postgresql://"): ]
    elif value.startswith("postgresql+psycopg2://"):
        value = "postgresql+psycopg://" + value[len("postgresql+psycopg2://"): ]

    return value
