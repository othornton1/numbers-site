"""AUTH_MODE=cloudflare: tokens are verified with a locally generated key pair standing in for Cloudflare's signing key."""
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from numbers_site import util
from numbers_site.auth import AccessVerifier
from numbers_site.main import create_app
from numbers_site.org import zone_scope_ids
from .helpers import settings

TEAM, AUD, ISS = "acme.cloudflareaccess.com", "aud-tag-1234", "https://acme.cloudflareaccess.com"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
WEEK = util.week_start(util.today_local("America/Los_Angeles"))
Q = f"from={WEEK}&to={util.add_days(WEEK, 6)}"


@pytest.fixture(scope="module")
def jwks_file(tmp_path_factory):
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())); jwk.update(kid="k1", alg="RS256", use="sig")
    f = tmp_path_factory.mktemp("jwks") / "jwks.json"; f.write_text(json.dumps({"keys": [jwk]}))
    return str(f)


def token(email="zl.a@example.invalid", key=KEY, kid="k1", aud=AUD, iss=ISS, exp=300, **extra):
    now = int(time.time())
    claims = {"aud": [aud], "iss": iss, "iat": now, "exp": now + exp, "type": "app", **({"email": email} if email else {}), **extra}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


def cf_client(jwks_file, **kw):
    s = settings(auth_mode="cloudflare", cf_access_team_domain=TEAM, cf_access_aud=AUD, cf_access_dev_jwks_file=jwks_file, admin_area_ids="900, 901", **kw)
    return TestClient(create_app(s), base_url="http://testserver")


def get(c, path, tok=None, **headers):
    h = dict(headers)
    if tok: h["Cf-Access-Jwt-Assertion"] = tok
    return c.get(path, headers=h)


def test_zone_leader_sees_only_their_zone(jwks_file):
    with cf_client(jwks_file) as c:
        r = get(c, "/api/session", token("zl.a@example.invalid")); assert r.status_code == 200, r.text
        s = r.json(); assert s["zones"] == ["demo-zone-a"] and s["master"] is False and s["zoneNames"] == ["Demo Zone A"]
        t = token("zl.a@example.invalid")
        assert get(c, f"/api/zones/demo-zone-a/entries?{Q}", t).status_code == 200
        assert get(c, f"/api/zones/demo-zone-b/entries?{Q}", t).status_code == 403
        assert [z["id"] for z in get(c, "/api/structure", t).json()["zones"]] == ["demo-zone-a"]
        assert get(c, "/api/debug/status", t).status_code == 403            # raw data: admins only
        assert get(c, "/api/auth/users", t).status_code == 404 and c.post("/api/auth/login", json={"email": "x"}).status_code in (404, 405)


def test_email_matching_ignores_case_and_multi_zone_leaders(jwks_file):
    with cf_client(jwks_file) as c:
        r = get(c, "/api/session", token("ZL.Both@Example.Invalid")).json()
        assert r["zones"] == ["demo-zone-a", "demo-zone-b"] and r["email"] == "zl.both@example.invalid"


def test_admin_by_area_sees_everything(jwks_file):
    with cf_client(jwks_file) as c:
        t = token("admin@example.invalid")
        s = get(c, "/api/session", t).json(); assert s["master"] is True and s["zones"] == ["demo-zone-a", "demo-zone-b"]
        assert get(c, f"/api/zones/demo-zone-b/entries?{Q}", t).status_code == 200
        assert get(c, "/api/debug/status", t).status_code == 200


def test_people_who_are_not_zone_leaders_or_admins_get_403_with_their_email(jwks_file):
    with cf_client(jwks_file) as c:
        for who, text in [("assistant@example.invalid", "not a zone leader"), ("stranger@example.invalid", "not in the mission directory")]:
            r = get(c, "/api/session", token(who)); assert r.status_code == 403 and text in r.json()["error"] and r.json()["email"] == who
            assert get(c, f"/api/zones/demo-zone-a/entries?{Q}", token(who)).status_code == 403
    with cf_client(jwks_file, zl_role_ids="2,3") as c:      # roles are configurable
        assert get(c, "/api/session", token("assistant@example.invalid")).json()["zones"] == ["demo-zone-a"]


def test_bad_tokens_are_rejected(jwks_file):
    with cf_client(jwks_file) as c:
        bad = {
            "none": None,
            "garbage": "not.a.jwt",
            "wrong key": token(key=OTHER_KEY),
            "unknown kid": token(kid="other"),
            "wrong audience": token(aud="someone-elses-app"),
            "wrong issuer": token(iss="https://evil.cloudflareaccess.com"),
            "expired": token(exp=-3600),
            "no email (service token)": token(email=None),
            "alg none": jwt.encode({"aud": [AUD], "iss": ISS, "iat": 1, "exp": int(time.time()) + 300, "email": "admin@example.invalid"}, key=None, algorithm="none"),
        }
        for name, t in bad.items():
            assert get(c, "/api/session", t).status_code == 401, name
        # a plain email header must never be trusted on its own
        assert get(c, "/api/session", None, **{"Cf-Access-Authenticated-User-Email": "admin@example.invalid"}).status_code == 401
        # the cookie works as a fallback for the header
        r = c.get("/api/session", cookies={"CF_Authorization": token("zl.a@example.invalid")}); assert r.status_code == 200


def test_permission_changes_apply_after_the_cache_expires(jwks_file):
    with cf_client(jwks_file, access_cache_seconds=0) as c:
        app = c.app
        assert get(c, "/api/session", token("zl.a@example.invalid")).status_code == 200
        from numbers_site.org import FakeOrg
        saved = dict(FakeOrg.PEOPLE)
        try:
            FakeOrg.PEOPLE.pop("zl.a@example.invalid")
            assert get(c, "/api/session", token("zl.a@example.invalid")).status_code == 403
        finally:
            FakeOrg.PEOPLE.update(saved)
    with cf_client(jwks_file, access_cache_seconds=600) as c:        # cached: the same lookup is reused
        t = token("zl.a@example.invalid"); assert get(c, "/api/session", t).status_code == 200
        from numbers_site.org import FakeOrg
        saved = dict(FakeOrg.PEOPLE)
        try:
            FakeOrg.PEOPLE.pop("zl.a@example.invalid")
            assert get(c, "/api/session", t).status_code == 200
        finally:
            FakeOrg.PEOPLE.update(saved)


def test_csrf_check_still_applies(jwks_file):
    with cf_client(jwks_file) as c:
        t = token("zl.a@example.invalid")
        assert c.post(f"/api/zones/demo-zone-a/weeks/{WEEK}/unlock", json={}, headers={"Cf-Access-Jwt-Assertion": t, "Origin": "https://evil.example"}).status_code == 403
        assert c.post(f"/api/zones/demo-zone-a/weeks/{WEEK}/unlock", json={}, headers={"Cf-Access-Jwt-Assertion": t, "Origin": "http://testserver"}).status_code == 200


def test_zone_names_without_a_portal_zone_are_reported(jwks_file):
    from numbers_site.org import FakeOrg
    FakeOrg.PEOPLE["zl.new@example.invalid"] = {"leadership": [{"scope": "zone", "role_id": 2, "scope_id": 777}], "area_id": "1"}
    FakeOrg.UNITS["777"] = "Brand New Zone"
    try:
        with cf_client(jwks_file) as c:
            s = get(c, "/api/session", token("zl.new@example.invalid")).json()
            assert s["zones"] == [] and s["unmatchedZones"] == ["Brand New Zone"]
    finally:
        FakeOrg.PEOPLE.pop("zl.new@example.invalid"); FakeOrg.UNITS.pop("777")


def test_leadership_parsing():
    j = [{"scope": "zone", "role_id": 2, "scope_id": 17, "role_name": "ZL_ROLE"}, {"scope": "zone", "role_id": 2, "scope_id": "17"},
         {"scope": "district", "role_id": 2, "scope_id": 5}, {"scope": "zone", "role_id": 5, "scope_id": 9}, {"scope": "zone", "role_id": 2},
         "junk", {"scope": "ZONE", "role_id": "2", "scope_id": 21}]
    assert zone_scope_ids(j, {"2"}) == ["17", "21"]
    assert zone_scope_ids(json.dumps(j), {"2", "5"}) == ["17", "9", "21"]
    assert zone_scope_ids(None, {"2"}) == [] and zone_scope_ids("not json", {"2"}) == [] and zone_scope_ids({"scope": "zone", "role_id": 2, "scope_id": 3}, {"2"}) == ["3"]


def test_config_problems_for_cloudflare_mode():
    base = dict(auth_mode="cloudflare", data_source="postgres", database_url="u", weekly_form_id="f", db_schema="s", db_table="t")
    msgs = " | ".join(settings(**base).problems())
    assert "CF_ACCESS_TEAM_DOMAIN" in msgs and "CF_ACCESS_AUD" in msgs and "ORG_SCHEMA" in msgs
    ok = settings(**base, cf_access_team_domain="https://acme.cloudflareaccess.com/", cf_access_aud="a", org_schema="o", org_missionaries_table="m", org_units_table="u", secret_key="")
    assert ok.problems() == [] and ok.cf_team_host == TEAM
    assert any("DEBUG" in p for p in settings(auth_mode="cloudflare", cf_access_team_domain=TEAM, cf_access_aud="a", debug=False).problems())
    assert any("DEV_JWKS" in p for p in settings(**base, cf_access_team_domain=TEAM, cf_access_aud="a", org_schema="o", org_missionaries_table="m", org_units_table="u",
                                                  cf_access_dev_jwks_file="/x", debug=False, secret_key="").problems())
    assert not any(p.startswith("Refusing") for p in settings(**base, host="0.0.0.0", cf_access_team_domain=TEAM, cf_access_aud="a", org_schema="o",
                                                               org_missionaries_table="m", org_units_table="u", debug=False, secret_key="").problems())
