from cloud_config import resolve_database_url


def test_environment_takes_precedence_over_streamlit_secrets():
    assert resolve_database_url(
        secrets={"DATABASE_URL": "postgresql://secret/db"},
        environ={"DATABASE_URL": "postgresql://env/db"},
    ) == "postgresql+psycopg://env/db"


def test_streamlit_cloud_secrets_work_without_local_secrets_file():
    assert resolve_database_url(
        secrets={"DATABASE_URL": "postgresql://cloud-user:secret@host/db?sslmode=require"},
        environ={},
    ) == "postgresql+psycopg://cloud-user:secret@host/db?sslmode=require"


def test_legacy_postgres_scheme_is_normalized():
    assert resolve_database_url(secrets={}, environ={"DATABASE_URL": "postgres://h/db"}) == "postgresql+psycopg://h/db"


def test_psycopg2_url_is_normalized_to_installed_driver():
    assert resolve_database_url(secrets={}, environ={"DATABASE_URL": "postgresql+psycopg2://h/db"}) == "postgresql+psycopg://h/db"


def test_empty_database_url_returns_empty_string():
    assert resolve_database_url(secrets={}, environ={}) == ""
