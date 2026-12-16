"""Day007·008·010·011·016·022: API, 인증 실패 6종, PRM, step-up, 속성별 문서·온보딩, SSE·WebSocket, 토큰 버킷"""
import time

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import settings
from app.security.aserver import ISSUER, KID, PRIVATE_KEY, RESOURCE
from tests.conftest import mint

Q = {"question": "VPN은 어떻게 신청해?"}


def forge(**over):
    now = int(time.time())
    claims = {"sub": "lee.sales", "name": "이오리", "division": "영업본부", "dept": "영업지원팀", "grade": "선임",
              "status": "정규", "hire_date": "2027-02-01", "scope": "kb:read",
              "iss": ISSUER, "aud": RESOURCE, "iat": now, "exp": now + 600, **over}
    return jwt.encode(claims, PRIVATE_KEY, algorithm="RS256", headers={"kid": KID})


def test_auth_failures_six(client):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    bad_sig = jwt.encode({"sub": "lee.sales", "scope": "kb:read", "aud": RESOURCE, "iss": ISSUER, "exp": time.time() + 60},
                         other, algorithm="RS256", headers={"kid": KID})
    cases = [None, "abc", bad_sig, forge(exp=int(time.time()) - 5), forge(aud="https://other-api.example"),
             forge(iss="https://evil.example")]
    for tok in cases:  # 없음 · 형식 오류 · 서명 위조 · 만료 · aud 불일치(토큰 무단 전달) · iss 불일치
        h = {"Authorization": f"Bearer {tok}"} if tok else {}
        assert client.post("/chat", json=Q, headers=h).status_code == 401


def test_prm_discovery_chain(client):
    r = client.get("/me")
    assert r.status_code == 401 and "resource_metadata=" in r.headers["www-authenticate"]
    prm = client.get("/.well-known/oauth-protected-resource").json()
    assert prm["resource"] == RESOURCE and prm["authorization_servers"] == [settings.as_url]


def test_stepup_hr_admin(client, auth):
    r = client.get("/hr/onboarding", headers=auth("park.hr"))  # 로그인 기본 scope 에는 hr:admin 이 없다
    assert r.status_code == 403
    assert 'error="insufficient_scope"' in r.headers["www-authenticate"] and "hr:admin" in r.json()["detail"]["scope"]
    client.post("/chat", json=Q, headers=auth("kim.new"))
    ok = client.get("/hr/onboarding", headers=auth("park.hr", "openid kb:read hr:admin")).json()
    kim = next(n for n in ok["newbies"] if n["user"] == "kim.new")
    assert kim["day_n"] == 49 and kim["next"] == "개발 서버 접근 신청" and any(a["user"] == "kim.new" for a in ok["activity"])
    assert kim["overdue"] == ["개발 서버 접근 신청"]   # 마감 D+21 이 지난 과제 — 인사팀이 먼저 챙길 신입
    assert isinstance(ok["auth"], list)   # 인가 서버가 남긴 로그인·권한 상승 기록도 함께 본다


def test_documents_by_attributes(client, auth):
    assert client.get("/documents", headers=auth("kim.new")).json()["visible"] == 11
    assert client.get("/documents", headers=auth("lee.sales")).json()["visible"] == 11
    docs = client.get("/documents", headers=auth("hong.lead")).json()
    assert docs["visible"] == 13
    comp = next(d for d in docs["documents"] if d["doc_id"] == "HR-COMP")
    assert comp["hidden_sections"] == 5 and comp["format"] == "HWP" and comp["parse_meta"]["hwp_version"] == "5.1.0.0"
    assert client.get("/documents", headers=auth("park.hr")).json()["visible"] == 15


def test_onboarding_timeline_and_lock(client, auth):
    h = auth("kim.new")
    o = client.get("/onboarding", headers=h).json()
    assert o["day_n"] == 49 and o["leave"]["days"] == 1 and o["probation"]["convert"] == "2027-06-02"
    st = {t["id"]: t["status"] for t in o["timeline"]}
    assert st["T07"] == "done" and st["T11"] == "open" and st["T14"] == "locked" and "T09" not in st
    r = client.put("/onboarding/tasks/T14", json={"done": True}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["requires"] == ["T13"]   # 선행 과제가 남으면 체크할 수 없다
    o2 = client.put("/onboarding/tasks/T11", json={"done": True}, headers=h).json()
    assert {t["id"]: t["status"] for t in o2["timeline"]}["T12"] == "open"
    client.put("/onboarding/tasks/T11", json={"done": False}, headers=h)
    assert client.put("/onboarding/tasks/T09", json={"done": True}, headers=h).status_code == 404  # 영업본부 과제


def test_team_view_only_for_leads(client, auth):
    assert client.get("/onboarding/team", headers=auth("kim.new")).status_code == 403
    team = client.get("/onboarding/team", headers=auth("hong.lead")).json()["team"]
    assert [m["user"] for m in team] == ["kim.new"]   # 같은 부서의 수습 직원만


def test_validation_error(client, auth):
    assert client.post("/chat", json={"question": "x"}, headers=auth()).status_code == 422


def test_sse_order(client, auth):
    r = client.post("/chat/stream", json=Q, headers=auth())
    events = [l.split(": ", 1)[1] for l in r.text.splitlines() if l.startswith("event:")]
    assert events[0] == "meta" and events[-1] == "done" and events.count("token") > 5


def test_websocket_chat(client, auth):
    with client.websocket_connect("/ws/chat") as ws:
        ws.send_json({"token": mint("lee.sales"), "question": "견적 승인 기준은?"})
        events = []
        while not events or events[-1] != "done":
            events.append(ws.receive_json()["event"])
        assert events[0] == "meta" and "token" in events


def test_websocket_rejects_bad_token(client):
    with client.websocket_connect("/ws/chat") as ws:
        ws.send_json({"token": "nope", "question": "안녕하세요"})
        assert ws.receive_json()["data"]["error"] == "invalid_token"


def test_token_bucket_429(client, auth):
    h = auth("lee.sales")
    codes = [client.post("/search", json=Q, headers=h).status_code for _ in range(settings.bucket_capacity + 1)]
    assert codes[0] == 200 and codes[-1] == 429


def test_glossary_and_graph(client, auth):
    terms = {t["term"] for t in client.get("/glossary", headers=auth()).json()["terms"]}
    assert {"1on1", "코어타임", "배포 프리즈"} <= terms
    assert "digraph" in client.get("/graph/procedure", headers=auth()).json()["dot"]
    assert "MERGE" in client.get("/graph/export.cypher", headers=auth()).text


def test_history_roundtrip(client, auth):
    h = auth("hong.lead")
    client.delete("/history", headers=h)
    client.post("/chat", json=Q, headers=h)
    assert len(client.get("/history", headers=h).json()["turns"]) == 1
