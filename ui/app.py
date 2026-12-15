"""buddypick 화면 — '온보딩 메트로'. (Day020 Streamlit 채팅 UI, Day008 SSE 수신, Day009·010 OAuth/OIDC 클라이언트)

실행: streamlit run ui/app.py
API(:8020)·인가 서버(:8021)가 떠 있지 않으면 boot_api() 가 두 서버를 자식 프로세스로 띄운다(Streamlit Cloud 대응).

화면 구성
- bp_public  : 랜딩(로그인 전) — 히어로 · 입사 여정 노선도 · 개찰구(사원증 4장 태그 로그인) · 답변 경로 · ABAC · RAG 파이프라인 · 성과
- bp_shell   : 본 화면 셸 — 상단 고정 노선 안내판 · 사원증·메뉴 사이드바 · 버디에게 묻기(채팅) · 도우미 레일
- bp_pages   : 내 온보딩(세로 노선도) · 문서함 · 답변 과정 · 품질·운영(step-up)
- bp_client  : 세션 상태 · API · OAuth 2.1 + PKCE + OIDC · SSE      bp_components : 디자인 부품
디자인: Tailwind 유틸리티(ui/tailwind.css, `npm run build:css` 로 생성) + theme.css(위젯·테마 장식)
· Pretendard·Paperlogy(눈누) · Outfit·JetBrains Mono·Gaegu(구글 폰트) · Font Awesome · Unsplash.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT))
sys.path.append(str(Path(__file__).resolve().parent))  # 뒤에 붙여야 ui/app.py 가 app 패키지를 가리지 않는다

st.set_page_config(page_title="buddypick · 신입 온보딩 버디", page_icon=str(ROOT / "ui" / "assets" / "favicon.png"), layout="wide")

from bp_client import API, AS_URL, init_state, ss  # noqa: E402
from app.buildsig import code_hash  # noqa: E402
from bp_components import load_assets  # noqa: E402

load_assets()


@st.cache_resource(show_spinner="버디가 사내 문서를 읽는 중… (처음 한 번만)")
def boot_api(mine: str) -> str:
    """API·인가 서버가 없으면 uvicorn 자식 프로세스로 띄운다. 코드 해시(mine)가 바뀔 때만 다시 실행된다.

    - 이미 떠 있는 서버는 /health 의 코드 해시가 지금 코드와 같을 때만 쓴다(재배포 후 남은 옛 서버 배제)
    - Streamlit Cloud 의 Secrets 는 환경변수가 아니라 st.secrets 로만 들어오므로 자식 프로세스 환경으로 복사한다
    - 코드 해시(mine)를 캐시 키로 받는다 — Streamlit Cloud 는 푸시를 받으면 프로세스를 재시작하지 않고 화면만 다시 그려서, 인자 없이 캐시하면 app/ 이 바뀌어도 옛 API 가 계속 돈다
    """
    import signal
    import subprocess
    import time
    from urllib.parse import urlparse


    url = urlparse(API)
    if url.hostname not in ("localhost", "127.0.0.1") or os.getenv("BUDDY_NO_SPAWN"):
        return "external"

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
        for key, val in st.secrets.items():
            if key not in env and isinstance(val, (str, int, float, bool)) and str(val):
                env[key] = str(val)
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


init_state()
ss.boot = boot_api(code_hash(ROOT))

if not ss.token:
    import bp_public
    bp_public.landing()
else:
    import bp_shell
    bp_shell.app_shell()

view = ((ss.user or {}).get("username"), ss.get("menu"))
if ss.setdefault("view", view) != view:  # 로그인·계정 전환·메뉴 이동 때 Streamlit 은 스크롤 위치를 그대로 두므로 맨 위로 올린다
    ss.view, ss.view_n = view, ss.get("view_n", 0) + 1  # 내용이 같으면 Streamlit 이 앞 요소를 재사용해 스크립트를 다시 실행하지 않는다
    st.html(f"<script data-n='{ss.view_n}'>document.querySelector('[data-testid=stMain]')?.scrollTo({{top: 0}})</script>",
            unsafe_allow_javascript=True)
