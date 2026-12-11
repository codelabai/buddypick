"""buddypick 화면 — '사내 생활 플래너'. (Day020 Streamlit 채팅 UI, Day008 SSE 수신, Day009·010 OAuth/OIDC 클라이언트)

실행: streamlit run ui/app.py
API(:8020)·인가 서버(:8021)가 떠 있지 않으면 boot_api() 가 두 서버를 자식 프로세스로 띄운다(Streamlit Cloud 대응).
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import sys
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(Path(__file__).resolve().parent))  # buddyviz 용. 뒤에 붙여야 ui/app.py 가 app 패키지를 가리지 않는다

from buddyviz import (ASSETS, ROUTE_LABEL, avatar_img, avatar_uri, desk_calendar, gauge, icon, id_badge,  # noqa: E402
                      mark, planner_hero, ring, stamp)

API = os.getenv("API_URL", "http://127.0.0.1:8020")  # localhost 는 Windows 에서 IPv6(::1) 시도로 호출마다 수 초 지연된다
AS_URL = os.getenv("AS_URL", "http://127.0.0.1:8021")
BOT_AVATAR = str(ASSETS / "avatar_bot.png")
st.set_page_config(page_title="buddypick · 신입 온보딩 버디", page_icon=str(ASSETS / "favicon.png"), layout="wide")
st.markdown(f"<style>{(Path(__file__).parent / 'style.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


@st.cache_resource
def boot_api() -> str:
    """API·인가 서버가 없으면 uvicorn 자식 프로세스로 띄운다. 프로세스당 한 번만 실행된다.

    - 이미 떠 있는 서버는 /health 의 코드 해시가 지금 코드와 같을 때만 쓴다(재배포 후 남은 옛 서버 배제)
    - Streamlit Cloud 의 Secrets 는 환경변수가 아니라 st.secrets 로만 들어오므로 자식 프로세스 환경으로 복사한다
    """
    import signal
    import subprocess
    import time
    from urllib.parse import urlparse

    from app.buildsig import code_hash

    url = urlparse(API)
    if url.hostname not in ("localhost", "127.0.0.1") or os.getenv("BUDDY_NO_SPAWN"):
        return "external"
    mine = code_hash(ROOT)

    def build_of(u: str) -> str | None:
        try:
            return httpx.get(f"{u}/health", timeout=1.5).json().get("build")
        except (httpx.HTTPError, ValueError):
            return None

    def kill_port(port: int) -> None:
        if os.name == "nt":
            out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
            for line in out.splitlines():
                if f":{port} " in line and "LISTENING" in line:
                    subprocess.run(["taskkill", "/PID", line.split()[-1], "/F", "/T"], capture_output=True)
            return
        inodes = set()
        for proto in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                for line in Path(proto).read_text().splitlines()[1:]:
                    p = line.split()
                    if p[3] == "0A" and int(p[1].split(":")[1], 16) == port:
                        inodes.add(f"socket:[{p[9]}]")
            except OSError:
                pass
        for proc in Path("/proc").iterdir():
            if proc.name.isdigit():
                try:
                    if any(os.readlink(fd) in inodes for fd in (proc / "fd").iterdir()):
                        os.kill(int(proc.name), signal.SIGTERM)
                except OSError:
                    continue

    builds = {API: build_of(API), AS_URL: build_of(AS_URL)}
    if all(b == mine for b in builds.values()):
        return "already-running"
    for u, b in builds.items():
        if b is not None:  # 옛 버전 서버가 포트를 쥐고 있다
            kill_port(urlparse(u).port)
    time.sleep(1.0)
    env = dict(os.environ)
    try:
        for key in ("GEMINI_API_KEY", "OPENAI_API_KEY", "REDIS_URL"):
            if key not in env and st.secrets.get(key):
                env[key] = str(st.secrets[key])
    except Exception:
        pass
    log = open(ROOT / ".api_boot.log", "ab")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    for target, port in (("app.security.aserver:app", urlparse(AS_URL).port), ("app.main:app", url.port)):
        subprocess.Popen([sys.executable, "-m", "uvicorn", target, "--host", "127.0.0.1", "--port", str(port)],
                         cwd=str(ROOT), stdout=log, stderr=log, creationflags=flags, env=env)
    for _ in range(200):
        if build_of(API) == mine and build_of(AS_URL) == mine:
            return "spawned"
        time.sleep(0.25)
    return "failed"


BOOT = boot_api()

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
ROUTES = [("search", "문서 검색", "규정·가이드 질문은 BM25·벡터·절차 그래프 3채널로 찾아 출처와 함께 답해요"),
          ("procedure", "절차 안내", "'○○ 하려면 뭐부터?'는 선행 과제를 거슬러 올라가 순서와 내 날짜로 알려 줘요"),
          ("tool", "개인 계산", "연차·수습 종료일·마감일·이용 자격은 내 입사일과 고용 상태로 계산해요"),
          ("handoff", "담당자 연결", "자료에 없으면 지어내지 않고, 물어볼 담당자와 내선을 찾아 줘요"),
          ("policy", "정책", "동료 개인정보·규정 우회·법률 판단은 행동강령을 인용해 멈춰요")]

ss = st.session_state
for k, v in {"token": None, "user": None, "messages": [], "last": None, "oauth": None, "pending": None, "glossary": None}.items():
    ss.setdefault(k, v)


def api(method: str, path: str, **kw) -> httpx.Response:
    headers = {"Authorization": f"Bearer {ss.token}"} if ss.token else {}
    return httpx.request(method, f"{API}{path}", headers=headers, timeout=60, **kw)


def persona(username: str | None = None) -> dict:
    return next(x for x in PERSONAS if x["username"] == (username or ss.user["username"]))


def health() -> dict:
    try:
        return httpx.get(f"{API}/health", timeout=3).json()
    except httpx.HTTPError:
        return {}


# ======================================================================= OAuth 2.1 + PKCE + OIDC 클라이언트
REDIRECT_URI = "http://localhost:8501/callback"
CLIENT_ID = "buddypick-ui"
RESOURCE = os.getenv("RESOURCE_URI", "https://buddypick.local/api")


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
        raise PermissionError(f"{d.get('error')}: {d.get('error_description')}" if isinstance(d, dict) else str(d))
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
            "user": {"username": idc["sub"], "name": idc["name"], **{k: access.get(k) for k in
                                                                     ("emp_no", "division", "dept", "grade", "status", "hire_date")}}}


def do_login(username: str, scope: str, password: str = "demo1234") -> None:
    try:
        res = oauth_login(username, password, scope)
    except (PermissionError, httpx.HTTPError) as e:
        st.error(f"로그인 실패 — {e}")
        return
    ss.token, ss.user, ss.oauth = res["token"], res["user"], {"steps": res["steps"], "scope": res["scope"]}
    ss.messages, ss.last = [], None
    st.rerun()


def stream_chat(question: str):
    holder: dict = {}

    def gen():
        with httpx.stream("POST", f"{API}/chat/stream", json={"question": question},
                          headers={"Authorization": f"Bearer {ss.token}"}, timeout=60) as r:
            if r.status_code != 200:
                holder["error"] = (r.status_code, r.read().decode("utf-8", "ignore"))
                yield f"요청 실패 ({r.status_code})"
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
    return gen, holder




# ======================================================================= 공통
CITE_SUP = re.compile(r"\[(\d+)\]")


def glossary() -> dict[str, str]:
    if ss.glossary is None:
        try:
            ss.glossary = {t["term"]: t["meaning"] for t in api("GET", "/glossary").json()["terms"]}
        except Exception:
            ss.glossary = {}
    return ss.glossary


def annotate(escaped: str) -> str:
    """사내 용어(1on1·코어타임·배포 프리즈 …)에 점선 밑줄 + 마우스를 올리면 뜻이 보이는 툴팁을 단다(처음 한 번씩만)."""
    for term, meaning in sorted(glossary().items(), key=lambda x: -len(x[0])):
        t = html.escape(term)
        if t in escaped and f">{t}<" not in escaped:
            escaped = escaped.replace(t, f"<abbr class='term' title='{html.escape(meaning, quote=True)}'>{t}</abbr>", 1)
    return escaped


def line_html(line: str) -> str:
    body = annotate(html.escape(line))
    return CITE_SUP.sub(lambda m: f"<sup>{m.group(1)}</sup>", body)


def fmt_answer(answer: str) -> str:
    """'- ' 근거 문장 · '▸' 도구/절차 결과 줄 · 첫 문장(요약) · ※ 꼬리말을 구분해 그린다."""
    out, foot = [], ""
    for i, raw in enumerate(l for l in answer.splitlines() if l.strip()):
        line = raw.strip()
        if line.startswith("※"):
            foot = html.escape(line)
        elif line.startswith("▸"):
            text = line[1:].strip()
            cls = ("done" if "· 완료" in text else "open" if "지금 할 수 있음" in text else
                   "locked" if "선행 과제 남음" in text else "plain")
            ic = {"done": icon("check", 18), "locked": icon("lock", 18)}.get(cls, icon("note", 18) if cls == "open" else "")
            out.append(f"<div class='res {cls}'>{ic}<div>{line_html(text)}</div></div>")
        elif line.startswith("- "):
            out.append(f"<div class='li'><div>{line_html(line[2:])}</div></div>")
        else:
            out.append(f"<div class='{'lead' if i == 0 else ''}'>{line_html(line)}</div>")
    return f"<div class='ans'>{''.join(out)}{f'<div class=foot2>{foot}</div>' if foot else ''}</div>"


def contact_card(h: dict) -> str:
    return (f"<div class='contact'><div class='av'>{icon('handoff', 22)}</div><div><b>{html.escape(h['name'])}</b> "
            f"<span class='d'>{html.escape(h['dept'])} · {html.escape(h['task'])} 담당</span></div>"
            f"<div class='ext'><span>내선</span><b>{html.escape(str(h['ext']))}</b></div></div>")


def render_sources(cites: list[dict]) -> None:
    rows = []
    for c in cites:
        m = c.get("meta") or {}
        where = (f"{m['format']} · {m['table']} {m['row']}행" if "table" in m else f"{m.get('format', '')} · {m['sheet']} {m['row']}행"
                 if "sheet" in m else f"{m.get('format', '')} · {c['heading']}")
        if m.get("hwp_version"):
            where += f" · HWP {m['hwp_version']} 레코드 {m['hwp_records']}개"
        lock = f" <span class='pol'>{html.escape(c['policy'])}</span>" if c.get("restricted") else ""
        via = {"procedure": "절차 그래프", "tool": "계산 근거", "policy": "행동강령", "handoff": "담당자 안내",
               "search": f"관련도 {c.get('rerank')}"}.get(c.get("via"), "")
        rows.append(f"<div class='src'><div class='n'>{c['n']}</div><div style='flex:1'><div class='head'>"
                    f"<span class='fmt {m.get('format', 'MD')}'>{m.get('format', '')}</span>{html.escape(c['title'])}{lock}</div>"
                    f"<div class='where'>{html.escape(where)} · {c['chunk_id']} · {via}</div>"
                    f"<div class='body'>{html.escape(c['text'][:240])}</div></div></div>")
    st.markdown("".join(rows), unsafe_allow_html=True)


def render_result(meta: dict, answer: str, followups: bool = False) -> None:
    route = "cache" if meta.get("cached") else (meta.get("route") or "policy")
    st.markdown(f"<div class='meta-row'><span class='route {route}'>{icon(route, 16)}{ROUTE_LABEL[route]}</span>"
                f"<span class='ms'>{meta.get('ms', '')}ms · {meta.get('model', '')}</span></div>", unsafe_allow_html=True)
    if meta.get("rewritten"):
        st.markdown(f"<div class='ctx'>{icon('people', 14)}앞 대화에 이어서 <b>{html.escape(meta.get('context_topic') or '')}</b> 이야기로 이해했어요"
                    f" · <code>{html.escape(meta['rewritten'])}</code></div>", unsafe_allow_html=True)
    rt = meta.get("refusal_type")
    body = "".join(f"<p>{line_html(l)}</p>" for l in answer.splitlines() if l.strip())
    if rt in ("privacy", "circumvent", "legal"):
        st.markdown(f"<div class='refuse'>{stamp('반려', size=62)}<div class='ttl'>{html.escape(meta.get('refusal_title', ''))}</div>{body}</div>",
                    unsafe_allow_html=True)
    elif rt == "no_evidence":
        st.markdown(f"<div class='note'><div class='ttl'>자료에 없는 내용이에요</div>{body}</div>", unsafe_allow_html=True)
    else:
        st.markdown(fmt_answer(answer), unsafe_allow_html=True)
    if meta.get("handoff"):
        st.markdown(contact_card(meta["handoff"]), unsafe_allow_html=True)
    if meta.get("citations"):
        with st.expander(f"근거 출처 {len(meta['citations'])}건", expanded=False):
            render_sources(meta["citations"])
    if meta.get("procedure"):
        with st.expander("절차 그래프 질의 (Cypher)"):
            st.code(meta["procedure"]["cypher"], language="cypher")
    if followups and meta.get("followups"):
        cols = st.columns(len(meta["followups"]) + 2)
        for i, f in enumerate(meta["followups"]):
            with cols[i], st.container(key=f"fu_{len(ss.messages)}_{i}"):
                if st.button(f, key=f"fu-{len(ss.messages)}-{i}"):
                    ss.pending = f
                    st.rerun()


# ======================================================================= 상단 헤더
def topnav() -> None:
    h = health()
    ok = h.get("status") == "ok"
    today = dt.date.fromisoformat(h.get("today", "2027-04-20"))
    with st.container(key="topnav"):
        if ss.token:
            cols = st.columns([3.2, 2.2, 1.9, 1.25, 2.05], vertical_alignment="center")
        else:
            cols = st.columns([3.2, 2.2, 3.15, 1.25], vertical_alignment="center")
        cols[0].markdown(f"<div class='brand'>{mark(40)}<div class='wm'><b>buddy<i>pick</i></b>"
                         "<small>가람소프트 신입 온보딩 버디</small></div></div>", unsafe_allow_html=True)
        days = (today - dt.date.fromisoformat(ss.user["hire_date"])).days if ss.token else 0
        sub = ("오늘의 출근 기록" if not ss.token else f"입사 D+{days}" if days <= 365 else f"근속 {days // 365}년 차")
        cols[1].markdown(desk_calendar(today, sub), unsafe_allow_html=True)
        if ss.token:
            try:
                o = api("GET", "/onboarding").json()
                newbie = o["day_n"] <= 365
                prog = (f"<div class='navprog'>{ring(o['progress'], 40, 5)}<div class='t'><b>온보딩 {o['done']}/{o['total']}</b>"
                        f"<span>{'수습 D-' + str(o['probation']['days_left']) if o['probation'].get('days_left') is not None else '정규직'}</span></div></div>"
                        if newbie else f"<div class='navprog'>{icon('people', 26)}<div class='t'><b>{ss.user['grade']}</b><span>근속 {o['day_n'] // 365}년</span></div></div>")
            except Exception:
                prog = ""
            cols[2].markdown(prog, unsafe_allow_html=True)
        with cols[3].container(key="sys_ok" if ok else "sys_warn"), st.popover("정상" if ok else "점검", width="stretch"):
            g = h.get("graph") or {}
            st.markdown("<div class='side-t'>시스템 상태</div>", unsafe_allow_html=True)
            for label, state, sub in [("리소스 API", ok, f"boot: {BOOT}"), ("언어 모델", not str(h.get("model", "")).startswith("mock"), h.get("model") or "-"),
                                      ("검색 색인", bool(h.get("chunks")), f"문서 {h.get('docs', 0)}종 · 청크 {h.get('chunks', 0)}개"),
                                      ("절차 그래프", bool(g), f"과제 {g.get('tasks', 0)} · 관계 {g.get('edges', 0)}"),
                                      ("대화 기록", True, h.get("memory") or "-")]:
                st.markdown(f"<div style='display:flex;justify-content:space-between;gap:12px;padding:7px 0;border-bottom:1px dashed var(--line)'>"
                            f"<div><b style='font-size:13.5px'>{label}</b><div class='hint'>{html.escape(str(sub))}</div></div>"
                            f"<span class='chip {'ok' if state else 'warn'}' style='align-self:center'>{'정상' if state else '대체 동작'}</span></div>",
                            unsafe_allow_html=True)
        if ss.token:
            p = persona()
            with cols[4].container(key="acct"):
                st.markdown(f"<style>.st-key-acct{{--avatar:url({avatar_uri(p['avatar'])})}}</style>", unsafe_allow_html=True)
                with st.popover(f"{ss.user['name']} · {ss.user['grade']}", width="stretch"):
                    account_menu(p)


def account_menu(p: dict) -> None:
    u = ss.user
    st.markdown(f"<div style='display:flex;gap:12px;align-items:center;margin-bottom:10px'>{avatar_img(p['avatar'], 48)}"
                f"<div><b style='font-size:16px'>{u['name']}</b><div class='hint'>{u['division']} · {u['dept']} · {u['grade']} · {u['status']}</div>"
                f"<div class='hint'>사번 {u['emp_no']} · 입사 {u['hire_date']}</div></div></div>"
                "<div class='hint' style='font-weight:700;margin:4px 0'>토큰 클레임 = 권한을 정하는 내 속성</div>"
                + "".join(f"<span class='pol'>{k}={u[v]}</span>" for k, v in (("본부", "division"), ("부서", "dept"), ("직급", "grade"), ("고용", "status")))
                + "<div class='hint' style='font-weight:700;margin:8px 0 4px'>허용 범위 (scope)</div>"
                + "".join(f"<span class='chip info' style='margin-right:4px'>{s}</span>" for s in ss.oauth["scope"].split()), unsafe_allow_html=True)
    with st.expander("로그인 경로 — OAuth 2.1 · PKCE · OIDC"):
        for i, (name, detail) in enumerate(ss.oauth["steps"], 1):
            st.markdown(f"<div class='hint'><b>{i}. {name}</b> — {html.escape(detail)}</div>", unsafe_allow_html=True)
    a, b = st.columns(2)
    if a.button("대화 지우기", width="stretch"):
        api("DELETE", "/history")
        ss.messages, ss.last = [], None
        st.rerun()
    if b.button("퇴근하기", type="primary", width="stretch"):
        for k in ("token", "user", "oauth", "last", "pending"):
            ss[k] = None
        ss.messages, ss.audit_try = [], False
        st.rerun()


# ======================================================================= 랜딩(로그인)
def login_view() -> None:
    topnav()
    h = health()
    st.markdown(
        "<div class='hero'><div>"
        "<span class='eyebrow'><b>RAG</b>신입사원 온보딩 지식 도우미</span>"
        "<h1>입사 첫날부터,<br>옆자리에 <mark>버디</mark>가 있어요.</h1>"
        "<p class='lead'>취업규칙(HWP)·복리후생·IT 가이드·팀 업무 문서를 <b>내 본부·직급·고용 상태</b>에 맞게 찾아 출처와 함께 답합니다. "
        "연차와 수습 종료일은 내 입사일로 계산하고, 자료에 없으면 물어볼 담당자를 연결해 드려요.</p>"
        "<div class='stats'>"
        f"<div><b>{h.get('docs', 15)}종</b><span>사내 문서 · 7가지 형식</span></div>"
        "<div><b>HWP</b><span>바이너리까지 직접 파싱</span></div>"
        "<div><b>25/25</b><span>골든셋 통과</span></div>"
        "<div><b>0건</b><span>권한 밖 정보 유출</span></div></div></div>"
        f"<div>{planner_hero()}</div></div>", unsafe_allow_html=True)
    st.markdown(f"<div class='sec-t'>{icon('people', 26)}사원증을 골라 출근하기</div>"
                "<p class='sec-d'>같은 질문도 사원증의 <b>본부·직급·고용 상태</b>에 따라 보이는 문서와 답이 달라져요. 두 사람으로 번갈아 물어보세요.</p>",
                unsafe_allow_html=True)
    cols = st.columns(4, gap="medium")
    for col, p in zip(cols, PERSONAS):
        with col, st.container(key=f"person_{p['avatar']}"):
            can = "".join(f"<div>{icon('check', 15)}<span>{html.escape(x)}</span></div>" for x in p["can"])
            cannot = "".join(f"<div class='no'>{icon('lock', 15)}<span>{html.escape(x)}</span></div>" for x in p["cannot"])
            st.markdown(f"{id_badge(p)}<div class='can'><div class='hint' style='font-weight:700'>{html.escape(p['line'])}</div>{can}{cannot}</div>",
                        unsafe_allow_html=True)
            if st.button(f"{p['name']}(으)로 출근하기", key=p["username"], width="stretch", type="primary"):
                do_login(p["username"], "openid kb:read")
    st.markdown("<div class='routes5'>" + "".join(f"<div class='r'>{icon(k, 30)}<b>{t}</b><span>{d}</span></div>" for k, t, d in ROUTES)
                + "</div>", unsafe_allow_html=True)
    with st.expander("직접 로그인 (OAuth 2.1 인가 코드 + PKCE)"):
        with st.form("login"):
            u = st.text_input("아이디", "kim.new")
            pw = st.text_input("비밀번호", "demo1234", type="password")
            sc = st.text_input("요청 scope", "openid kb:read")
            if st.form_submit_button("로그인", type="primary"):
                do_login(u, sc, pw)
    st.markdown("<div class='foot'><span>© 가람소프트 · buddypick · 교육용 가상 데이터</span>"
                "<span>로그인은 화면 서버가 PKCE 흐름을 대신 수행하는 데모 방식입니다</span></div>", unsafe_allow_html=True)


# ======================================================================= 탭 ① 버디에게 묻기
def chat_tab() -> None:
    main, side = st.columns([2.5, 1], gap="large")
    with side:
        with st.container(key="card_suggest"):
            st.markdown(f"<div class='side-t'>{icon('note', 18)}이렇게 물어보세요</div>", unsafe_allow_html=True)
            with st.container(key="suggest"):
                for q in QUICK[ss.user["username"]]:
                    if st.button(q, key=f"q-{q}", width="stretch"):
                        ss.pending = q
        topic = (ss.last or {}).get("context_topic")
        st.markdown(f"<div class='ctxcard'><div class='side-t' style='margin-bottom:4px'>{icon('people', 18)}대화 맥락</div>"
                    + (f"지금 <b>{html.escape(topic)}</b> 이야기 중이에요.<div class='hint'>'그거 언제까지야?', '수습 중에도 돼?'처럼 이어서 물어보세요.</div>"
                       if topic else "<div class='hint'>주제를 기억해서 '그거', '수습 중에도?' 같은 후속 질문을 이해해요.</div>") + "</div>",
                    unsafe_allow_html=True)
        g = glossary()
        if g:
            st.markdown("<div class='card' style='margin-top:14px'><div class='side-t'>사내 용어 (마우스를 올려 보세요)</div><div class='gloss'>"
                        + "".join(f"<abbr class='term' title='{html.escape(v, quote=True)}'>{html.escape(k)}</abbr>" for k, v in list(g.items())[:10])
                        + "</div></div>", unsafe_allow_html=True)
    with main:
        board = st.container()
        q = st.chat_input("예: 법인카드 받으려면 뭐부터 해야 돼?")
        if ss.pending:
            q, ss.pending = ss.pending, None
        with board:
            if not ss.messages and not q:
                st.markdown(f"<div class='empty'>{mark(64)}<h3>{html.escape(ss.user['name'])}님, 무엇이든 물어보세요</h3>"
                            "<p>회사 생활에서 막히는 것을 물어보면 내 권한 안의 사내 문서로 답하고, 계산이 필요하면 내 입사일로 계산해요.</p></div>"
                            "<div class='routes5' style='margin-top:6px'>" + "".join(f"<div class='r'>{icon(k, 26)}<b>{t}</b><span>{d}</span></div>"
                                                                                  for k, t, d in ROUTES) + "</div>", unsafe_allow_html=True)
            for i, m in enumerate(ss.messages):
                with st.chat_message(m["role"], avatar=BOT_AVATAR if m["role"] == "assistant" else None):
                    if m["role"] == "user":
                        st.markdown(m["content"])
                    else:
                        render_result(m["meta"], m["content"], followups=(i == len(ss.messages) - 1 and not q))
            if q:
                ask(q)


def ask(q: str) -> None:
    ss.messages.append({"role": "user", "content": q})
    with st.chat_message("user"):
        st.markdown(q)
    with st.chat_message("assistant", avatar=BOT_AVATAR):
        gen, holder = stream_chat(q)
        box = st.empty()
        text = ""
        for piece in gen():
            text += piece
            box.markdown(f"<div class='ans'>{html.escape(text)}</div>", unsafe_allow_html=True)
        box.empty()
        if "error" in holder:
            st.error(f"API 오류 {holder['error'][0]}: {holder['error'][1][:300]}")
            return
        meta = holder.get("meta", {})
        ss.messages.append({"role": "assistant", "content": text, "meta": meta})
        render_result(meta, text, followups=True)
    ss.last = meta


# ======================================================================= 탭 ② 내 온보딩
PHASES = [(0, 0, "입사 첫날"), (1, 7, "첫 주"), (8, 30, "첫 달"), (31, 92, "수습 기간"), (93, 10_000, "정규직 전환 후")]


def onboarding_tab() -> None:
    o = api("GET", "/onboarding").json()
    if o["day_n"] > 365:
        team_view(o)
        return
    tl = o["timeline"]
    pr, lv = o["probation"], o["leave"]
    nxt = next((t for t in tl if t["status"] == "open"), None)
    st.markdown(
        "<div class='kpis'>"
        f"<div class='kpi'>{icon('cal', 34)}<div class='v'><span>입사</span><b>D+{o['day_n']}</b><small>{o['hire_date']} 입사 · 오늘 {o['today']}</small></div></div>"
        f"<div class='kpi'>{ring(o['progress'], 58, 7)}<div class='v'><span>온보딩 진행</span><b>{o['done']} / {o['total']}</b><small>남은 과제 {o['total'] - o['done']}개</small></div></div>"
        f"<div class='kpi'>{icon('tool', 34)}<div class='v'><span>내 연차</span><b>{lv.get('days', '-')}일</b><small>다음 발생 {lv.get('next', '-')}</small></div></div>"
        + (f"<div class='kpi'>{icon('people', 34)}<div class='v'><span>수습 종료</span><b>D-{pr['days_left']}</b><small>{pr['end']} · 전환 {pr['convert']}</small></div></div>"
           if pr.get("status") == "수습" else
           f"<div class='kpi'>{icon('check', 34)}<div class='v'><span>고용 상태</span><b>정규직</b><small>재택·법인카드 바로 가능</small></div></div>")
        + "</div>", unsafe_allow_html=True)
    left, right = st.columns([1.7, 1], gap="large")
    with right:
        if nxt:
            due = f"마감 {nxt['deadline']}" if nxt["deadline"] else f"권장 {nxt['date']}"
            st.markdown(f"<div class='next'><div class='k'>지금 할 일 ✎</div><b>{html.escape(nxt['name'])}</b>"
                        f"<span>{html.escape(nxt['desc'])}<br>{due} · 담당 {html.escape(nxt['owner'])}</span></div>", unsafe_allow_html=True)
        overdue = [t for t in tl if t["overdue"]]
        if overdue:
            st.markdown("<div class='card' style='border-color:#ffd1cb!important'><div class='side-t' style='color:var(--coral-d)'>마감이 지난 과제</div>"
                        + "".join(f"<div class='hint'>· {html.escape(t['name'])} — 마감 {t['deadline']} · {html.escape(t['owner'])}</div>" for t in overdue)
                        + "</div>", unsafe_allow_html=True)
        st.markdown("<div class='card'><div class='side-t'>체크리스트 사용법</div><div class='hint'>회색 자물쇠 과제는 앞 과제를 끝내야 체크할 수 있어요. "
                    "정규직 전환은 수습 평가 결과로 자동 반영돼요. '○○ 하려면 뭐부터?'라고 버디에게 물으면 아래 절차 그래프를 거슬러 올라가 순서를 알려 줘요.</div></div>",
                    unsafe_allow_html=True)
    with left, st.container(key="card_tl"):
        st.markdown(f"<div class='card-h'><h4>{icon('note', 20)}나의 온보딩 체크리스트</h4><span class='hint'>입사일 기준 날짜 · 체크하면 저장돼요</span></div>",
                    unsafe_allow_html=True)
        for lo, hi, name in PHASES:
            items = [t for t in tl if lo <= t["d_plus"] <= hi]
            if not items:
                continue
            st.markdown(f"<div class='phase'>{name}</div>", unsafe_allow_html=True)
            for t in items:
                with st.container(key=f"task_{t['id']}"):
                    c1, c2 = st.columns([0.07, 1], vertical_alignment="center")
                    checked = c1.checkbox(t["name"], value=t["status"] == "done", key=f"cb-{t['id']}",
                                          disabled=t["status"] == "locked" or t["id"] == "T13", label_visibility="collapsed")
                    if checked != (t["status"] == "done"):
                        r = api("PUT", f"/onboarding/tasks/{t['id']}", json={"done": checked})
                        if r.status_code == 409:
                            st.toast("선행 과제를 먼저 끝내야 해요")
                        st.rerun()
                    reqs = ", ".join(x["name"] for x in tl if x["id"] in t["requires"])
                    sub = f"D+{t['d_plus']} · {t['date']} · {t['owner']}"
                    if t["deadline"]:
                        sub += f" · 마감 {t['deadline']}"
                    if t["status"] == "locked" and reqs:
                        sub += f" · 먼저: {reqs}"
                    right_el = (stamp("완료", size=44, rotate=-12) if t["status"] == "done" else
                                "<span class='tag chip bad'>지연</span>" if t["overdue"] else
                                f"<span class='tag'>{icon('lock', 18)}</span>" if t["status"] == "locked" else
                                "<span class='tag chip warn'>할 차례</span>")
                    c2.markdown(f"<div class='task {t['status']}'><div><div class='nm'>{html.escape(t['name'])}</div>"
                                f"<div class='sub'>{html.escape(sub)}</div></div>{right_el}</div>", unsafe_allow_html=True)
    with st.container(key="card_dag"):
        st.markdown("<div class='card-h'><h4>온보딩 절차 그래프</h4><span class='hint'>초록 = 완료 · 노랑 = 지금 할 수 있음 · 회색 = 선행 과제가 남음</span></div>",
                    unsafe_allow_html=True)
        st.graphviz_chart(o["dot"], width="stretch")


def team_view(o: dict) -> None:
    st.markdown(f"<div class='kpis' style='grid-template-columns:1fr 1fr 2fr'>"
                f"<div class='kpi'>{icon('cal', 34)}<div class='v'><span>근속</span><b>{o['day_n'] // 365}년</b><small>{o['hire_date']} 입사</small></div></div>"
                f"<div class='kpi'>{icon('tool', 34)}<div class='v'><span>내 연차</span><b>{o['leave'].get('days', '-')}일</b><small>{html.escape(o['leave'].get('basis', ''))}</small></div></div>"
                f"<div class='kpi'>{icon('people', 34)}<div class='v'><span>온보딩 대상이 아니에요</span><b style='font-size:17px'>"
                + ("팀장은 우리 팀 신입의 진행 상황을 봐요" if ss.user["grade"] in ("팀장", "본부장") else "인사팀은 운영 탭에서 전체 신입을 봐요 (step-up)")
                + "</b></div></div></div>", unsafe_allow_html=True)
    if ss.user["grade"] not in ("팀장", "본부장"):
        return
    team = api("GET", "/onboarding/team").json()["team"]
    with st.container(key="card_team"):
        st.markdown(f"<div class='card-h'><h4>{icon('people', 20)}우리 팀 신입 온보딩</h4><span class='pol'>직급>=팀장 · 같은 부서</span></div>",
                    unsafe_allow_html=True)
        for m in team:
            p = persona(m["user"])
            overdue = [t["name"] for t in m["timeline"] if t["overdue"]]
            nxt = next((t["name"] for t in m["timeline"] if t["status"] == "open"), "-")
            st.markdown(f"<div class='team-row'>{avatar_img(p['avatar'], 44)}<div style='flex:1'><b>{m['name']}</b> "
                        f"<span class='hint'>입사 D+{m['day_n']} · 수습 종료 {m['probation'].get('end', '-')}</span>"
                        f"<div class='hint'>다음 과제: {html.escape(nxt)}"
                        + (f" · <span class='chip bad'>지연 {html.escape(', '.join(overdue))}</span>" if overdue else "") + "</div></div>"
                        f"{ring(m['progress'], 52, 6)}</div>", unsafe_allow_html=True)
        st.markdown("<div class='hint' style='margin-top:10px'>수습 평가 마감은 수습 종료 2주 전이에요. 평가 기준은 '수습 평가 가이드(팀장용)'에 있어요.</div>",
                    unsafe_allow_html=True)
    for m in team:
        with st.container(key=f"card_member_{m['user']}"):
            st.markdown(f"<div class='card-h'><h4>{m['name']}님 체크리스트</h4><span class='hint'>팀장은 읽기만 할 수 있어요</span></div>", unsafe_allow_html=True)
            st.dataframe(pd.DataFrame([{"과제": t["name"], "날짜": t["date"], "마감": t["deadline"] or "-", "담당": t["owner"],
                                        "상태": {"done": "완료", "open": "할 차례", "locked": "대기"}[t["status"]] + (" · 지연" if t["overdue"] else "")}
                                       for t in m["timeline"]]), hide_index=True, width="stretch")


# ======================================================================= 탭 ③ 문서함
def docs_tab() -> None:
    d = api("GET", "/documents").json()
    a = d["attributes"]
    p = persona()
    st.markdown(f"<div class='attr'>{avatar_img(p['avatar'], 56)}<div><div class='side-t' style='margin-bottom:6px'>내 사원증 속성으로 보이는 문서 {d['visible']}종</div>"
                "<div class='rows'>" + "".join(f"<div class='a'><span>{k}</span><b>{html.escape(v)}</b></div>" for k, v in a.items())
                + "</div><div class='hint' style='margin-top:8px'>문서와 구역마다 '본부=개발본부', '직급>=팀장', '인사팀' 같은 조건이 붙어 있고, "
                "검색 전에 내 속성과 비교해 걸러요. 볼 수 없는 문서는 제목도 개수도 보여 주지 않아요.</div></div></div>", unsafe_allow_html=True)
    cards = []
    for doc in d["documents"]:
        pm = doc.get("parse_meta") or {}
        masked = ", ".join(f"{k} {v}" for k, v in doc["masked"].items())
        row = [f"<span class='pol'>{html.escape(doc['policy'])}</span>"]
        row += [f"<span class='pol'>구역: {html.escape(x)}</span>" for x in doc["section_policies"]]
        if doc["hidden_sections"]:
            row.append(f"<span class='chip gray'>{icon('lock', 12)} 내 권한 밖 구역 {doc['hidden_sections']}개</span>")
        if masked:
            row.append(f"<span class='chip warn'>가린 개인정보 {html.escape(masked)}</span>")
        hwp = (f" · HWP {pm['hwp_version']} · 레코드 {pm['hwp_records']}개 · {pm['hwp_source']}" if pm else "")
        cards.append(f"<div class='doc'><span class='fmt {doc['format']}'>{doc['format']}</span> <span class='chip gray'>{html.escape(doc['category'])}</span>"
                     f"<h5>{html.escape(doc['title'])}</h5><div class='m'>{doc['date']} · 청크 {doc['visible_chunks']}개{hwp}</div>"
                     f"<div class='row'>{''.join(row)}</div><div class='pv'>{html.escape(doc['preview'][:120])}</div></div>")
    st.markdown("<div class='docs'>" + "".join(cards) + "</div>", unsafe_allow_html=True)


# ======================================================================= 탭 ④ 답변 과정
def trace_tab() -> None:
    meta = ss.last
    if not meta:
        st.markdown(f"<div class='empty'>{icon('procedure', 48)}<h3>아직 질문이 없어요</h3>"
                    "<p>'버디에게 묻기'에서 질문하면, 버디가 어떤 경로로 생각하고(생각 → 행동 → 관찰) 답했는지 여기에 보여요.</p></div>",
                    unsafe_allow_html=True)
        return
    steps = meta["trace"]["steps"]
    route = "cache" if meta.get("cached") else (meta.get("route") or "policy")
    left, right = st.columns([1, 1.25], gap="large")
    with left:
        out = [f"<div class='step start'><div class='pin'>Q</div><div class='body'><div class='cap'>질문</div>{html.escape(meta['question'])}</div></div>"]
        out += [f"<div class='step'><div class='pin'>{i}</div><div class='body'><div class='cap'>단계 {i} / {len(steps)}</div>"
                f"<span class='k'>생각</span>{html.escape(s['thought'])}<br><span class='k'>행동</span><code>{html.escape(s['action'])}</code><br>"
                f"<span class='k'>관찰</span>{html.escape(str(s['observation']))}</div></div>" for i, s in enumerate(steps, 1)]
        out.append(f"<div class='step end'><div class='pin'>A</div><div class='body'><div class='cap'>답변</div>"
                   f"<span class='route {route}'>{icon(route, 14)}{ROUTE_LABEL[route]}</span> <span class='hint'>{meta.get('ms', '')}ms</span></div></div>")
        st.markdown("<div class='sec-t' style='font-size:18px;margin:0 0 12px'>버디의 생각 순서</div><div class='steps'>" + "".join(out) + "</div>",
                    unsafe_allow_html=True)
    with right:
        cands = meta["trace"].get("candidates")
        if cands:
            with st.container(key="card_cands"):
                st.markdown(f"<div class='card-h'><h4>검색 후보 {len(cands)}개</h4><span class='hint'>권한 필터 후 열람 가능 "
                            f"{meta['trace']['allowed_chunks']}청크 → 3채널 RRF → 리랭킹</span></div>", unsafe_allow_html=True)
                before = {cid: i for i, cid in enumerate(meta["trace"]["before_rerank"], 1)}
                dash = lambda x: "–" if x is None else x  # noqa: E731
                st.dataframe(pd.DataFrame([{"최종": i, "RRF": dash(before.get(c["chunk_id"])), "BM25": dash(c["bm25_rank"]), "벡터": dash(c["vector_rank"]),
                                            "그래프": dash(c["graph_rank"]), "리랭크": c["rerank"], "권한": c.get("policy", ""), "제목": c["heading"][:22]}
                                           for i, c in enumerate(cands, 1)]), hide_index=True, width="stretch", height=390)
                st.caption("빈 칸은 그 채널 상위 10위 밖이라는 뜻이에요. 그래프 칸만 채워진 청크는 절차 그래프 관계(선행 과제·담당 부서)로 찾은 것이에요.")
        if meta.get("procedure"):
            with st.container(key="card_proc"):
                st.markdown("<div class='card-h'><h4>절차 그래프 경로</h4></div>", unsafe_allow_html=True)
                st.code(meta["procedure"]["cypher"], language="cypher")
                st.markdown("<div class='hint'>선행 과제 사슬: " + " → ".join(meta["procedure"]["chain"]) + "</div>", unsafe_allow_html=True)
        if meta.get("tool"):
            with st.container(key="card_tool"):
                st.markdown("<div class='card-h'><h4>개인화 도구 결과</h4><span class='hint'>입사일·고용 상태는 토큰 클레임에서</span></div>",
                            unsafe_allow_html=True)
                st.json(meta["tool"], expanded=False)
        if meta.get("issues"):
            st.warning("인용 검증 이슈: " + " / ".join(meta["issues"]))


# ======================================================================= 탭 ⑤ 품질·운영
def ops_tab() -> None:
    r = api("GET", "/eval/report")
    if r.status_code == 200:
        rep = r.json()
        s, c = rep["summary"], rep["compare"]
        gate = s["quality_gate"]["all_pass"]
        st.markdown(
            "<div class='kpis'>"
            f"<div class='kpi'>{icon('check', 34)}<div class='v'><span>골든셋</span><b>{s['passed']} / {s['golden_size']}</b><small>정상·다단계·근거없음·권한·형식</small></div></div>"
            f"<div class='kpi'>{stamp('통과' if gate else '미달', MINT_C if gate else CORAL_C, 48, -10)}<div class='v'><span>품질 게이트</span>"
            f"<b>{'전체 통과' if gate else '미달 있음'}</b><small>Ragas 4지표 모두 0.85 이상</small></div></div>"
            f"<div class='kpi'>{icon('lock', 34)}<div class='v'><span>권한 밖 정보 유출</span><b>{s['leak_count']}건</b><small>속성별 탐침 질문 8개 + 골든셋</small></div></div>"
            f"<div class='kpi'>{icon('procedure', 34)}<div class='v'><span>응답 지연 p95</span><b>{s['latency_ms']['p95']}ms</b><small>모의 모델 · {s['generated_at'][:10]}</small></div></div>"
            "</div>", unsafe_allow_html=True)
        cols = st.columns(4, gap="medium")
        for col, (k, lbl) in zip(cols, [("faithfulness", "Faithfulness"), ("answer_relevancy", "Answer relevancy"),
                                        ("context_precision", "Context precision"), ("context_recall", "Context recall")]):
            col.markdown(gauge(lbl, s[k]), unsafe_allow_html=True)
        st.write("")
        a, b = st.columns(2, gap="medium")
        with a, st.container(key="card_cmp1"):
            st.markdown("<div class='card-h'><h4>검색 방식 비교</h4><span class='hint'>Day042</span></div>", unsafe_allow_html=True)
            st.dataframe(pd.DataFrame(c["retrieval"]).T, width="stretch")
            st.markdown("<div class='card-h' style='margin-top:10px'><h4>임베딩 비교</h4><span class='hint'>바꿔 말한 질문 8개 · Day030</span></div>",
                        unsafe_allow_html=True)
            st.dataframe(pd.DataFrame(c["embedding"]).T, width="stretch")
            st.markdown(f"<div class='hint'>리랭킹 MRR (Day032) {c['rerank']['before']} → <b>{c['rerank']['after']}</b></div>", unsafe_allow_html=True)
        with b, st.container(key="card_cmp2"):
            st.markdown("<div class='card-h'><h4>청킹 전략 비교</h4><span class='hint'>Day028</span></div>", unsafe_allow_html=True)
            st.dataframe(pd.DataFrame(c["chunking"]).T, width="stretch")
            gr = c["graphrag"]
            st.markdown("<div class='card-h' style='margin-top:10px'><h4>절차 그래프 도입 판단</h4><span class='hint'>Day038</span></div>",
                        unsafe_allow_html=True)
            st.dataframe(pd.DataFrame(gr["chain"]).rename(columns={"question": "질문", "search_only": "검색만", "procedure_graph": "절차 그래프", "route": "경로"}),
                         hide_index=True, width="stretch")
            st.caption(("도입 권장 · " if gr["decision"]["use"] else "보류 · ") + " / ".join(gr["decision"]["reasons"]))
        cal = rep["calibration"]
        with st.container(key="card_cost"):
            st.markdown(f"<div class='card-h'><h4>비용과 평가자 보정</h4><span class='hint'>Day039 · Day042</span></div>"
                        f"<div class='hint' style='margin-bottom:10px'>사람 평가자 2명 kappa {cal['human_kappa']} · 모의 judge 기준값 "
                        f"{cal['best_threshold']}에서 사람 라벨과 kappa <b>{cal['judge_kappa']}</b> · 평가 질문의 프롬프트 예시 중복 "
                        f"{len(rep['eval_leakage'])}건 · 아래는 질문당 원가와 월 3,000건 추정(원)</div>", unsafe_allow_html=True)
            st.dataframe(pd.DataFrame(c["cost"]).T.rename(columns={"per_q": "질문당", "monthly": "월", "monthly_cached": "캐시 30% 적중"}),
                         width="stretch")
            with st.expander("문항별 결과"):
                st.dataframe(pd.DataFrame([{k: row.get(k) for k in ("id", "category", "user", "question", "route", "refused", "pass")}
                                           for row in rep["rows"]]), hide_index=True, width="stretch")
    else:
        st.info("평가 리포트가 없습니다. `python -m eval.run_eval` 을 실행하세요.")
    with st.container(key="card_hr"):
        st.markdown(f"<div class='card-h'><h4>{icon('people', 20)}전체 신입 온보딩 현황 · 대화 감사</h4><span class='chip info'>hr:admin</span></div>"
                    "<div class='hint' style='margin-bottom:10px'>최소 권한 원칙: 로그인 때는 받지 않은 권한이에요. 필요할 때 인가 서버에 다시 요청해요(step-up). "
                    "인사팀이 아니면 인가 서버가 발급하지 않아요.</div>", unsafe_allow_html=True)
        if st.button("신입 현황 열기"):
            ss.audit_try = True
        if ss.get("audit_try"):
            r = api("GET", "/hr/onboarding")
            if r.status_code == 200:
                d = r.json()
                st.markdown(f"<div class='callout ok'>{icon('check', 22)}<div><div class='ttl'>열람 허용</div>hr:admin 권한으로 조회했어요.</div></div>",
                            unsafe_allow_html=True)
                st.dataframe(pd.DataFrame([{"이름": n["name"], "부서": n["dept"], "상태": n["status"], "입사": f"D+{n['day_n']}",
                                            "진행": f"{n['done']}/{n['total']}", "다음 과제": n["next"], "지연": ", ".join(n["overdue"]) or "-"}
                                           for n in d["newbies"]]), hide_index=True, width="stretch")
                act = pd.DataFrame(d["activity"])
                if not act.empty:
                    act["last_active"] = pd.to_datetime(act["last_active"], unit="s").dt.strftime("%m-%d %H:%M:%S")
                    st.dataframe(act, hide_index=True, width="stretch")
            elif r.status_code == 403:
                need = r.json()["detail"].get("scope") or "hr:admin"
                st.markdown(f"<div class='callout lock'>{icon('lock', 22)}<div><div class='ttl'>권한이 더 필요해요 · 403 insufficient_scope</div>"
                            f"필요한 scope: <code>{html.escape(need)}</code><div class='hint' style='margin-top:4px'>"
                            f"WWW-Authenticate: {html.escape(r.headers.get('www-authenticate', ''))[:150]}…</div></div></div>", unsafe_allow_html=True)
                if st.button("권한 상승 요청 (step-up)", type="primary"):
                    try:
                        res = oauth_login(ss.user["username"], "demo1234", " ".join(sorted(set(need.split()) | {"openid"})))
                        ss.token, ss.oauth = res["token"], {"steps": res["steps"], "scope": res["scope"]}
                        st.rerun()
                    except PermissionError as e:
                        st.error(f"인가 서버가 거절했어요 — {e}. (인사팀이 아니라 scope 상한 밖이에요)")


MINT_C, CORAL_C = "#12a594", "#ff6b5b"

# ======================================================================= 진입
if not ss.token:
    login_view()
else:
    topnav()
    t1, t2, t3, t4, t5 = st.tabs(["버디에게 묻기", "내 온보딩", "문서함", "답변 과정", "품질·운영"])
    with t1:
        chat_tab()
    with t2:
        onboarding_tab()
    with t3:
        docs_tab()
    with t4:
        trace_tab()
    with t5:
        ops_tab()
