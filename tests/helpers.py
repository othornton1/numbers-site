from fastapi.testclient import TestClient

from numbers_site.config import Settings
from numbers_site.main import create_app


def settings(**kw) -> Settings:
    base = dict(debug=True, data_source="fake", store_path=":memory:", secret_key="k" * 40, debug_endpoints=True)
    base.update(kw)
    return Settings(_env_file=None, **base)


def client(**kw) -> TestClient:
    return TestClient(create_app(settings(**kw)), base_url="http://testserver")


def login(c: TestClient, email: str = "demo-zone-a@example.invalid"):
    r = c.post("/api/auth/login", json={"email": email})
    assert r.status_code == 200, r.text
    return c
