from .helpers import settings


def test_defaults_are_safe_and_valid():
    assert settings().problems() == []


def test_postgres_requires_its_settings():
    p = " ".join(settings(data_source="postgres").problems())
    assert "WEEKLY_FORM_ID" in p and "DATABASE_URL" in p and "DB_SCHEMA" in p and "DB_TABLE" in p


def test_refuses_real_data_with_debug_auth_on_network():
    ok = dict(data_source="postgres", database_url="postgres://x", weekly_form_id="f", db_schema="s", db_table="t")
    assert settings(**ok).problems() == []
    assert any(p.startswith("Refusing") for p in settings(**ok, host="0.0.0.0").problems())
    assert not any(p.startswith("Refusing") for p in settings(**ok, host="0.0.0.0", allow_debug_auth_on_network=True).problems())


def test_identifiers_secret_and_workers():
    assert any("identifier" in p for p in settings(data_source="postgres", database_url="u", weekly_form_id="f", db_schema="a;drop", db_table="t").problems())
    assert any("WORKERS" in p for p in settings(secret_key="", workers=2).problems())
    assert any("at least 32" in p for p in settings(secret_key="short").problems())
    assert any("SECRET_KEY is required" in p for p in settings(debug=False, secret_key="").problems())
    assert any("not implemented" in p for p in settings(auth_mode="sso").problems())
