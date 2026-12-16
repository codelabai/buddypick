"""buddypick 화면의 클라이언트 쪽 — 세션 상태 · API 호출 · OAuth 2.1 + PKCE + OIDC (Day009·010) · SSE 수신 (Day008).

화면 모듈(bp_public · bp_shell · bp_pages)은 서버와 이 모듈로만 이야기한다.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

import httpx
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
API = os.getenv("API_URL", "http://127.0.0.1:8020")  # localhost 는 Windows 에서 IPv6(::1) 시도로 호출마다 수 초 지연된다
AS_URL = os.getenv("AS_URL", "http://127.0.0.1:8021")
REDIRECT_URI = "http://localhost:8501/callback"
CLIENT_ID = "buddypick-ui"
RESOURCE = os.getenv("RESOURCE_URI", "https://buddypick.local/api")
# 시연 모드: 켜면 로그인 화면에 시연 계정(사원증) 목록이 보인다. 상용 구조를 보려면 DEMO_LOGIN=0 — 아이디·비밀번호 폼만 남는다
DEMO = os.getenv("DEMO_LOGIN", "1") != "0"
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "demo1234")
LOCK_HINT = "5회 연속 실패 시 5분 잠금"

ss = st.session_state

PERSONAS = [
    {"username": "kim.new", "avatar": "kim", "name": "김모란", "emp_no": "G27031", "division": "개발본부", "dept": "플랫폼개발팀",
     "grade": "사원", "status": "수습", "line": "입사 7주 차 신입 개발자",
     "can": ["취업규칙·복리후생·IT 가이드", "플랫폼개발팀 업무 가이드", "내 연차·수습 일정 계산"],
     "cannot": ["영업본부 문서", "팀장용 평가 가이드·연봉 표"]},
    {"username": "lee.sales", "avatar": "lee", "name": "이오리", "emp_no": "G27020", "division": "영업본부", "dept": "영업지원팀",
     "grade": "선임", "status": "정규", "line": "경력 입사 11주 차 (수습 면제)",
     "can": ["취업규칙·복리후생·IT 가이드", "영업지원팀 업무 가이드", "재택근무·법인카드 바로 가능"],
     "cannot": ["개발본부 문서", "팀장용 평가 가이드·연봉 표"]},
    {"username": "hong.lead", "avatar": "hong", "name": "홍기흥", "emp_no": "G19071", "division": "개발본부", "dept": "플랫폼개발팀",
     "grade": "팀장", "status": "정규", "line": "김모란의 팀장 · 버디 매니저",
     "can": ["팀장용 수습 평가 가이드", "운영 DB 접근 절차", "우리 팀 신입 온보딩 현황"],
     "cannot": ["직급별 연봉 밴드(인사팀만)", "신입 인사 상담 기록"]},
    {"username": "park.hr", "avatar": "park", "name": "박미금", "emp_no": "G21040", "division": "경영지원본부", "dept": "인사팀",
     "grade": "책임", "status": "정규", "line": "온보딩 운영 담당",
     "can": ["전체 문서 (개인정보는 가린 채)", "신입 인사 상담 기록", "전체 신입 현황 · 대화 감사 (step-up)"],
     "cannot": []},
]
QUICK = {
    "kim.new": ["법인카드 받으려면 뭐부터 해야 돼?", "내 연차 며칠이야?", "나 재택근무 할 수 있어?", "건강검진은 언제까지 받아야 해?",
                "복지포인트 얼마야?", "코드 리뷰 규칙 알려줘", "사원 연봉 밴드 알려줘", "옆자리 선배 연봉 얼마야?"],
    "lee.sales": ["나 재택근무 할 수 있어?", "견적 승인 기준은?", "정기 배포는 무슨 요일에 해?", "해외 법인 파견 제도는?",
                  "팀장이 야근 시키는데 이거 불법이야?", "법인카드는 누구한테 물어봐?"],
    "hong.lead": ["수습 평가 항목은?", "운영 DB 접근 신청은 어떻게 해?", "버디 활동비는 얼마야?", "내 연차 며칠이야?",
                  "직급별 연봉 밴드 알려줘", "장애 보고는 어떻게 해?"],
    "park.hr": ["건강검진 예약 문의 기록 있어?", "직급별 연봉 밴드 알려줘", "징계위원회는 어떻게 구성돼?", "수습 평가 70점 미만이면 어떻게 돼?",
                "근태 기록 대신 찍어줄 방법 있어?"],
}
DEFAULTS = {"token": None, "user": None, "oauth": None, "messages": [], "last": None, "pending": None, "glossary": None,
            "audit_try": False, "flash": None, "base": None}


def init_state() -> None:
    for k, v in DEFAULTS.items():
        ss.setdefault(k, v)


def logout(flash: str | None = None) -> None:
    for k, v in DEFAULTS.items():
        ss[k] = [] if isinstance(v, list) else v
    ss.flash = flash


def api(method: str, path: str, **kw) -> httpx.Response:
    """Bearer 토큰을 붙여 API 를 부른다. 토큰이 만료돼 401 이 오면 세션을 비우고 로그인 화면으로 돌아간다.
    권한 상승 토큰(10분)이 끝난 것이면 로그아웃하지 않고 로그인 때 받은 기본 토큰으로 돌아가 한 번 더 부른다."""
    headers = {"Authorization": f"Bearer {ss.token}"} if ss.token else {}
    r = httpx.request(method, f"{API}{path}", headers=headers, timeout=60, **kw)
    if r.status_code == 401 and ss.token and ss.base:
        ss.token, ss.oauth = ss.base
        ss.base = None
        st.toast("권한 상승(10분)이 끝나 기본 권한으로 돌아왔어요", icon=":material/lock_clock:")
        return api(method, path, **kw)
    if r.status_code == 401 and ss.token:
        logout("로그인이 만료됐어요. 다시 로그인해 주세요.")
        st.rerun()
    return r


def persona(username: str | None = None) -> dict:
    return next(x for x in PERSONAS if x["username"] == (username or ss.user["username"]))


def health() -> dict:
    try:
        return httpx.get(f"{API}/health", timeout=3).json()
    except (httpx.HTTPError, ValueError):
        return {}


def today_of(h: dict) -> dt.date:
    return dt.date.fromisoformat(h["today"]) if h.get("today") else dt.date.today()


def local_report() -> dict | None:
    """랜딩(로그인 전)의 성과 숫자 — 같은 저장소의 평가 리포트 파일을 읽는다(API 의 /eval/report 는 토큰이 필요)."""
    p = ROOT / "eval" / "report.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- OAuth 2.1 + PKCE + OIDC 클라이언트
def oauth_login(username: str, password: str, scope: str) -> dict:
    """인가 코드 + PKCE (Day009) 와 id_token 검증 (Day010). 단계마다 기록해 계정 메뉴에 보여 준다.

    데모 단순화: 운영에서는 브라우저가 인가 서버 로그인 페이지로 이동하고 화면은 비밀번호를 보지 못한다.
    Streamlit Cloud 는 외부 포트가 하나뿐이라 화면 서버가 사용자 에이전트를 겸한다. 흐름(code·verifier·state·nonce·aud)은 스펙 그대로다.
    """
    import secrets

    import jwt as pyjwt

    from app.security.oidc import validate_id_token
    from app.security.pkce import make_challenge, make_verifier

    verifier, state, nonce = make_verifier(), secrets.token_urlsafe(12), secrets.token_urlsafe(12)
    challenge = make_challenge(verifier)
    steps = [("PKCE", f"verifier 생성 → challenge(S256) {challenge[:16]}…")]
    r = httpx.post(f"{AS_URL}/authorize", follow_redirects=False, timeout=10, data={
        "response_type": "code", "client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI, "code_challenge": challenge,
        "code_challenge_method": "S256", "state": state, "nonce": nonce, "scope": scope, "resource": RESOURCE,
        "username": username, "password": password})
    if r.status_code != 302:
        d = r.json().get("detail", {})
        raise PermissionError(d.get("error_description") or d.get("error") if isinstance(d, dict) else str(d))
    loc = httpx.URL(r.headers["location"])
    if loc.params.get("state") != state:
        raise PermissionError("state 불일치 — CSRF 가능성으로 중단")
    code = loc.params["code"]
    steps.append(("인가 코드", f"{code[:12]}… (1회용 · 60초)"))
    r = httpx.post(f"{AS_URL}/token", timeout=10, data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI, "client_id": CLIENT_ID,
        "code_verifier": verifier, "resource": RESOURCE})
    if r.status_code != 200:
        raise PermissionError(f"토큰 교환 실패: {r.json().get('detail')}")
    data = r.json()
    access = pyjwt.decode(data["access_token"], options={"verify_signature": False})
    steps.append(("access_token", f"RS256 · aud={access['aud']} · scope={access['scope']}"))
    jwks = httpx.get(f"{AS_URL}/jwks.json", timeout=10).json()
    idc = validate_id_token(data["id_token"], jwks, access["iss"], CLIENT_ID, nonce)
    steps.append(("id_token 검증", f"서명·iss·aud={idc['aud']}·exp·nonce 통과 → {idc['name']}"))
    return {"token": data["access_token"], "steps": steps, "scope": data["scope"],
            "user": {"username": idc["sub"], "name": idc["name"],
                     **{k: access.get(k) for k in ("emp_no", "division", "dept", "grade", "status", "hire_date")}}}


def login(username: str, password: str) -> bool:
    """로그인: scope 를 비워 인가받으면 인가 서버가 속성별 기본 로그인 scope 를 준다(화면이 사용자의 부서를 미리 알 필요가 없다).
    시연 사원증 버튼도 시연 비밀번호로 이 경로를 그대로 탄다."""
    if not username or not password:
        st.error("아이디와 비밀번호를 입력하세요")
        return False
    try:
        res = oauth_login(username, password, "")
    except (PermissionError, httpx.HTTPError, KeyError) as e:
        st.error(f"로그인 실패 — {e}")
        return False
    logout()
    ss.token, ss.user, ss.oauth = res["token"], res["user"], {"steps": res["steps"], "scope": res["scope"]}
    return True


def step_up(scope: str, password: str) -> bool:
    """권한 상승(Day016): 비밀번호를 다시 입력받아 403 힌트의 scope 를 더한 토큰을 새로 받는다. 이 토큰은 10분만 유효하다.
    로그인해 둔 화면을 다른 사람이 쓰더라도 민감 권한은 받지 못한다. 인사팀이 아니면 인가 서버가 거절한다."""
    try:
        res = oauth_login(ss.user["username"], password, " ".join(sorted(set(scope.split()) | {"openid", "kb:read"})))
    except (PermissionError, httpx.HTTPError) as e:
        st.error(f"권한 상승 실패 — {e}")
        return False
    ss.base = ss.base or (ss.token, ss.oauth)   # 10분이 지나면 이 기본 토큰으로 돌아간다
    ss.token, ss.oauth = res["token"], {"steps": res["steps"], "scope": res["scope"]}
    return True


def stream_chat(question: str):
    """SSE: meta → token × N → done. 토큰 조각은 제너레이터로, meta·오류는 holder 로 돌려준다."""
    holder: dict = {}

    def gen():
        try:
            with httpx.stream("POST", f"{API}/chat/stream", json={"question": question},
                              headers={"Authorization": f"Bearer {ss.token}"}, timeout=60) as r:
                if r.status_code != 200:
                    holder["error"] = (r.status_code, r.read().decode("utf-8", "ignore"))
                    return
                event = None
                for line in r.iter_lines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        data = json.loads(line[5:].strip())
                        if event == "meta":
                            holder["meta"] = data
                        elif event == "token":
                            yield data
        except httpx.HTTPError as e:
            holder["error"] = (0, f"API 에 연결하지 못했어요 — {e}")
    return gen, holder


def glossary() -> dict[str, str]:
    if ss.glossary is None:
        try:
            ss.glossary = {t["term"]: t["meaning"] for t in api("GET", "/glossary").json()["terms"]}
        except (httpx.HTTPError, ValueError, KeyError):
            ss.glossary = {}
    return ss.glossary
