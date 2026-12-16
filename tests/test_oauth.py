"""Day009·010·012·013: OAuth 2.1 + PKCE 인가 서버, OIDC id_token"""
import jwt
import pytest

from app.security import aserver, authlog
from app.security.oidc import OIDCError, validate_id_token
from app.security.tokens import TokenError, verify
from tests.conftest import REDIRECT, pkce_flow


def test_full_flow_issues_access_and_id_token(as_client):
    _, r, t = pkce_flow(as_client, "kim.new", "openid kb:read", nonce="n-42")
    assert r.status_code == 302 and t.status_code == 200
    body = t.json()
    user = verify(body["access_token"], {"kb:read"})
    # ABAC 속성이 토큰 클레임으로 들어온다 — 리소스 서버는 이 값으로 권한과 개인화를 판단한다
    assert (user.division, user.dept, user.grade, user.status, user.hire_date) == \
        ("개발본부", "플랫폼개발팀", "사원", "수습", "2027-03-02")
    assert user.emp_no == "G27031" and user.day_n() == 49
    claims = validate_id_token(body["id_token"], as_client.get("/jwks.json").json(), aserver.ISSUER,
                               aserver.CLIENT_ID, "n-42")
    assert claims["sub"] == "kim.new"


def test_id_token_nonce_and_audience(as_client):
    _, _, t = pkce_flow(as_client, nonce="real")
    jwks = as_client.get("/jwks.json").json()
    with pytest.raises(OIDCError, match="nonce"):
        validate_id_token(t.json()["id_token"], jwks, aserver.ISSUER, aserver.CLIENT_ID, "attacker")
    with pytest.raises(OIDCError, match="aud"):  # access_token 을 id_token 자리에 넣으면 aud 가 다르다
        validate_id_token(t.json()["access_token"], jwks, aserver.ISSUER, aserver.CLIENT_ID, "real")


def test_no_openid_no_id_token(as_client):
    _, _, t = pkce_flow(as_client, scope="kb:read")
    assert "id_token" not in t.json()


def test_metadata(as_client):
    m = as_client.get("/.well-known/openid-configuration").json()
    assert m["code_challenge_methods_supported"] == ["S256"] and m["grant_types_supported"] == ["authorization_code"]


def test_wrong_verifier_and_code_reuse(as_client):
    from urllib.parse import parse_qs, urlparse

    from app.security.pkce import make_challenge, make_verifier
    v = make_verifier()
    r = as_client.post("/authorize", follow_redirects=False, data={
        "response_type": "code", "client_id": aserver.CLIENT_ID, "redirect_uri": REDIRECT, "state": "s",
        "code_challenge": make_challenge(v), "scope": "kb:read", "username": "lee.sales", "password": "demo1234"})
    code = parse_qs(urlparse(r.headers["location"]).query)["code"][0]
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT, "client_id": aserver.CLIENT_ID}
    bad = as_client.post("/token", data={**form, "code_verifier": make_verifier()})
    assert bad.json()["detail"]["error"] == "invalid_grant"  # 가로챈 코드 + 다른 verifier
    again = as_client.post("/token", data={**form, "code_verifier": v})
    assert again.json()["detail"]["error"] == "invalid_grant"  # 실패한 시도로도 코드는 이미 소모됐다


def test_authorize_rejections(as_client):
    _, r, _ = pkce_flow(as_client, redirect_uri="http://evil.example/cb")
    assert r.status_code == 400 and "location" not in r.headers
    _, r, _ = pkce_flow(as_client, username="kim.new", scope="kb:read hr:admin")
    assert r.json()["detail"]["error"] == "invalid_scope"  # 인사팀이 아니면 hr:admin 은 상한 밖
    _, r, _ = pkce_flow(as_client, resource="https://other-api.example")
    assert r.json()["detail"]["error"] == "invalid_target"
    _, r, _ = pkce_flow(as_client, password="wrong")
    assert r.status_code == 401


def test_stepup_scope_is_issued_only_to_hr(as_client):
    _, _, t = pkce_flow(as_client, "park.hr", "openid kb:read hr:admin")
    assert "hr:admin" in t.json()["scope"]
    with pytest.raises(TokenError) as e:
        verify(pkce_flow(as_client, "park.hr", "openid kb:read")[2].json()["access_token"], {"hr:admin"})
    assert e.value.status == 403 and "hr:admin" in e.value.scope
    _, r, _ = pkce_flow(as_client, "hong.lead", "openid kb:read hr:admin")
    assert r.json()["detail"]["error"] == "invalid_scope"  # 팀장이라도 인사팀이 아니면 발급되지 않는다


# ---------------------------------------------------------------- 로그인 보호 (Day010 제한 · Day016 step-up)
@pytest.fixture()
def fresh_fails():
    aserver.FAILS.clear()
    yield
    aserver.FAILS.clear()


def test_lockout_after_repeated_failures(as_client, fresh_fails):
    n = aserver.settings.login_max_fails
    for _ in range(n - 1):
        _, r, _ = pkce_flow(as_client, username='kim.new', password='wrong')
        assert r.status_code == 401
    _, r, _ = pkce_flow(as_client, username='kim.new', password='wrong')
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0       # n 번째 실패에서 잠긴다
    _, r, _ = pkce_flow(as_client, username='kim.new')                                                     # 잠긴 동안은 맞는 비밀번호도 거부
    assert r.status_code == 429
    aserver.FAILS['kim.new']["until"] = 0                                 # 잠금 시간이 지나면
    _, r, _ = pkce_flow(as_client, username='kim.new')
    assert r.status_code == 302


def test_success_resets_failure_count(as_client, fresh_fails):
    for _ in range(aserver.settings.login_max_fails - 1):
        pkce_flow(as_client, username='lee.sales', password='wrong')
    _, r, _ = pkce_flow(as_client, username='lee.sales')
    assert r.status_code == 302 and 'lee.sales' not in aserver.FAILS
    _, r, _ = pkce_flow(as_client, username='lee.sales', password='wrong')
    assert r.status_code == 401                                              # 다시 1회부터 센다


def test_password_hash_salted_per_account():
    (s1, h1), (s2, h2) = aserver.CREDENTIALS['kim.new'], aserver.CREDENTIALS['lee.sales']
    assert s1 != s2 and h1 != h2                                             # 같은 비밀번호라도 해시가 다르다
    assert aserver.authenticate('kim.new', aserver.settings.demo_password)["name"]
    assert aserver.authenticate("nobody", aserver.settings.demo_password) is None
    assert all("pw" not in u for u in aserver.USERS.values())                # 계정 원장에 해시를 두지 않는다


def test_empty_scope_gets_role_default_login_scope(as_client, fresh_fails):
    """scope 를 비우면 역할별 기본 로그인 scope — 권한 상승 scope 는 들어가지 않는다."""
    _, r, t = pkce_flow(as_client, username='park.hr', scope='')
    assert t.status_code == 200 and set(t.json()["scope"].split()) == set(['kb:read', 'openid']) and t.json()["expires_in"] == aserver.TOKEN_TTL


def test_step_up_token_is_short_lived_and_audited(as_client, fresh_fails):
    _, r, t = pkce_flow(as_client, username='park.hr', scope='openid kb:read hr:admin')
    assert t.status_code == 200 and t.json()["expires_in"] == aserver.STEPUP_TTL
    c = jwt.decode(t.json()["access_token"], options={"verify_signature": False})
    assert c["exp"] - c["iat"] == aserver.STEPUP_TTL and 'hr:admin' in c["scope"].split()
    pkce_flow(as_client, username='lee.sales', password='wrong')
    events = [(a["event"], a["user"]) for a in authlog.recent(20)]
    assert ("step_up", 'park.hr') in events and ("login_failed", 'lee.sales') in events
    assert all("password" not in a and "pw" not in a for a in authlog.recent(20))
