"""AUTH_MODE=gateway: Cloudflare Access protects the hostname, a separate service authenticates the zone leader and hands the browser over
with a signed token (missionary id + the zone they lead). Tokens here are minted locally, the way that service would."""
import time
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from fastapi.testclient import TestClient

from numbers_site.auth import parse_scope
from numbers_site.main import ConfigError, create_app
from numbers_site.util import add_days, today_local, week_start
from .helpers import settings

SECRET = "g" * 40
LOGIN = "https://sso.example.invalid/login"
WEEK = week_start(today_local("America/Los_Angeles")); Q = f"from={WEEK}&to={add_days(WEEK, 6)}"


def token(secret=SECRET, alg="HS256", **claims):
    base = {"sub": "700123", "scope": "demo-zone-a", "exp": int(time.time()) + 300}
    base.update(claims)
    return jwt.encode({k: v for k, v in base.items() if v is not None}, secret, algorithm=alg)


def gw(**kw) -> TestClient:
    base = dict(auth_mode="gateway", gateway_secret=SECRET, secret_key="s" * 40, gateway_login_url=LOGIN)
    base.update(kw)
    return TestClient(create_app(settings(**base)), base_url="http://testserver", follow_redirects=False)


def hand_over(c, tok):
    return c.get("/api/auth/callback", params={"token": tok})


def test_unauthenticated_requests_are_told_where_to_sign_in():
    with gw() as c:
        r = c.get("/api/session"); assert r.status_code == 401
        u = urlparse(r.json()["loginUrl"]); assert f"{u.scheme}://{u.netloc}{u.path}" == LOGIN
        assert parse_qs(u.query)["return_to"] == ["http://testserver/api/auth/callback"]
        assert c.get("/api/zones/demo-zone-a/entries?" + Q).status_code == 401
    with gw(gateway_return_param="", gateway_login_url="") as c:
        assert c.get("/api/session").json()["loginUrl"] == ""                                      # nothing configured yet: still a clean 401


def test_hand_over_starts_a_session_for_the_zone_in_the_token():
    with gw() as c:
        r = hand_over(c, token()); assert r.status_code == 303 and r.headers["location"] == "/portal/"
        s = c.get("/api/session").json()
        assert (s["missionaryId"], s["zones"], s["zoneNames"], s["master"]) == ("700123", ["demo-zone-a"], ["Demo Zone A"], False)
        assert s["email"] == "missionary-700123"
        assert c.get("/api/zones/demo-zone-a/entries?" + Q).status_code == 200
        assert c.get("/api/zones/demo-zone-b/entries?" + Q).status_code == 403                    # someone else's zone
        assert c.get("/api/debug/status").status_code == 403                                      # admin pages are not for zone leaders
        assert [z["name"] for z in c.get("/api/structure").json()["zones"]] == ["Demo Zone A"]


def test_name_and_email_claims_are_used_when_present():
    with gw() as c:
        hand_over(c, token(name="Elder Example", email="elder@example.invalid"))
        s = c.get("/api/session").json(); assert (s["name"], s["email"]) == ("Elder Example", "elder@example.invalid")


@pytest.mark.parametrize("bad", ["expired", "wrong key", "no id", "no scope", "garbage", "no exp"])
def test_bad_tokens_do_not_sign_anyone_in(bad):
    tok = {"expired": lambda: token(exp=int(time.time()) - 600), "wrong key": lambda: token(secret="x" * 40), "no id": lambda: token(sub=None),
           "no scope": lambda: token(scope=None), "garbage": lambda: "not.a.token", "no exp": lambda: token(exp=None)}[bad]()
    with gw() as c:
        r = hand_over(c, tok); assert r.status_code == 303 and r.headers["location"].startswith("/login/?error=")
        assert c.get("/api/session").status_code == 401
    with gw() as c:
        assert hand_over(c, "").headers["location"].startswith("/login/?error=")                  # no token at all


def test_unsigned_tokens_are_refused():
    import base64, json
    b = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    with gw() as c:
        unsigned = f"{b({'alg': 'none', 'typ': 'JWT'})}.{b({'sub': '1', 'scope': 'demo-zone-a', 'exp': int(time.time()) + 300, 'admin': True})}."
        assert hand_over(c, unsigned).headers["location"].startswith("/login/?error=") and c.get("/api/session").status_code == 401


def test_admins_see_every_zone():
    with gw() as c:
        hand_over(c, token(scope=None, admin=True)); s = c.get("/api/session").json()
        assert s["master"] and set(s["zones"]) == {"demo-zone-a", "demo-zone-b"} and c.get("/api/debug/status").status_code == 200
    with gw() as c:
        hand_over(c, token(scope="*")); assert c.get("/api/session").json()["master"]
    with gw(gateway_admin_ids="42, 700123") as c:
        hand_over(c, token(scope=None)); assert c.get("/api/session").json()["master"]


def test_several_zones_and_a_zone_the_site_does_not_know():
    with gw() as c:
        hand_over(c, token(scope=["demo-zone-a", "demo-zone-b", 999]))
        s = c.get("/api/session").json(); assert s["zones"] == ["demo-zone-a", "demo-zone-b"] and s["unmatchedZones"] == ["zone #999"]


def test_scope_formats():
    assert parse_scope("12") == ["12"] and parse_scope(12) == ["12"] and parse_scope("12, 13;14 15") == ["12", "13", "14", "15"]
    assert parse_scope([12, "13", 12]) == ["12", "13"] and parse_scope([{"zone": 5}, {"scope_id": 6, "scope": "zone"}, {"id": "7"}]) == ["5", "6", "7"]
    assert parse_scope(None) == parse_scope("") == parse_scope(True) == parse_scope({}) == []


def test_token_in_a_header_works_without_a_session():
    with gw(gateway_token_header="Authorization") as c:
        assert c.get("/api/session", headers={"Authorization": "Bearer " + token()}).json()["zones"] == ["demo-zone-a"]
        assert c.get("/api/session", headers={"Authorization": "Bearer " + token(secret="x" * 40)}).status_code == 401
        assert c.get("/api/session").status_code == 401
        assert "numbers_session" not in c.cookies


def test_issuer_and_audience_when_configured():
    with gw(gateway_issuer="sso", gateway_audience="numbers") as c:
        assert hand_over(c, token(iss="sso", aud="numbers")).headers["location"] == "/portal/"
    for claims in (dict(iss="evil", aud="numbers"), dict(iss="sso", aud="other"), dict(aud="numbers"), dict(iss="sso")):
        with gw(gateway_issuer="sso", gateway_audience="numbers") as c:
            assert hand_over(c, token(**claims)).headers["location"].startswith("/login/?error="), claims
    with gw() as c:                                                                                # not configured: not checked
        assert hand_over(c, token(iss="anything", aud="anyone")).headers["location"] == "/portal/"


def test_claim_names_are_configurable():
    with gw(gateway_claim_id="missionary_id", gateway_claim_scope="zone_id") as c:
        assert hand_over(c, token(sub=None, missionary_id=555, scope=None, zone_id="demo-zone-b")).headers["location"] == "/portal/"
        s = c.get("/api/session").json(); assert (s["missionaryId"], s["zones"]) == ("555", ["demo-zone-b"])


def test_public_key_tokens(tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    pub = tmp_path / "gateway.pub"; pub.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    with gw(gateway_algorithms="RS256", gateway_secret="", gateway_public_key_file=str(pub)) as c:
        assert hand_over(c, token(secret=pem, alg="RS256")).headers["location"] == "/portal/"
        assert c.get("/api/session").json()["zones"] == ["demo-zone-a"]
    with gw(gateway_algorithms="RS256", gateway_secret="", gateway_public_key_file=str(pub)) as c:
        assert hand_over(c, token()).headers["location"].startswith("/login/?error=")             # an HS256 token cannot pass for an RS256 one


def test_logout_and_session_lifetime():
    with gw(gateway_logout_url="https://sso.example.invalid/bye") as c:
        hand_over(c, token()); r = c.post("/api/auth/logout")
        assert r.json() == {"ok": True, "redirect": "https://sso.example.invalid/bye"} and c.get("/api/session").status_code == 401
    with gw(gateway_session_seconds=0) as c:
        hand_over(c, token()); time.sleep(1.1); assert c.get("/api/session").status_code == 401


def test_a_zone_that_moves_or_is_renamed_still_matches_by_id():
    with gw() as c:
        hand_over(c, token()); st = c.app.state.structure
        assert c.get("/api/session").json()["zoneNames"] == ["Demo Zone A"]
        st._cache["zones"][0]["name"] = "Renamed Zone"                                             # same id, new name
        assert c.get("/api/session").json()["zoneNames"] == ["Renamed Zone"]


def test_cross_site_writes_are_still_blocked_in_gateway_mode():
    with gw() as c:
        hand_over(c, token())
        r = c.post("/api/zones/demo-zone-a/entries", json={"area": "x", "ward": "", "date": WEEK}, headers={"Origin": "https://evil.example.invalid"})
        assert r.status_code == 403


def test_template_logins_do_not_exist_in_gateway_mode():
    with gw() as c:
        assert c.post("/api/auth/login", json={"email": "master@example.invalid"}).status_code == 404
        assert c.get("/api/auth/users").status_code == 404


def test_config_problems():
    base = dict(auth_mode="gateway", debug=False)
    msgs = " | ".join(settings(**base, secret_key="", gateway_secret="short").problems())
    assert "GATEWAY_SECRET" in msgs and "SECRET_KEY" in msgs and "SESSION_HTTPS_ONLY" in msgs
    assert any("'none'" in p for p in settings(auth_mode="gateway", gateway_algorithms="none,HS256", gateway_secret=SECRET, secret_key="s" * 40).problems())
    assert any("PUBLIC_KEY" in p for p in settings(auth_mode="gateway", gateway_algorithms="RS256", secret_key="s" * 40).problems())
    ok = settings(auth_mode="gateway", gateway_secret=SECRET, secret_key="s" * 40, session_https_only=True, debug=False, gateway_login_url=LOGIN,
                  data_source="postgres", database_url="postgresql://u@h/d", db_schema="s", db_table="t")
    assert ok.problems() == []
    with pytest.raises(ConfigError): create_app(settings(auth_mode="cloudflare"))
