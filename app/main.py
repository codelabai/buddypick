"""FastAPI 리소스 서버. (Day006 구조, Day007 DI·Pydantic, Day008 SSE·WebSocket, Day010 제한·로그, Day011 PRM, Day016 step-up)

토큰 발급은 인가 서버(app.security.aserver, :8021)가 하고, 이 서버는 공개키로 검증만 한다.
실행: uvicorn app.main:app --port 8020   (인가 서버: uvicorn app.security.aserver:app --port 8021)

scope 와 엔드포인트
  kb:read   지식 검색·답변·내 온보딩·문서함·절차 그래프   (전 직원 — 무엇이 보이는지는 속성 정책이 정한다)
  hr:admin  전체 신입 온보딩 현황·대화 감사              (인사팀 — 로그인 때는 받지 않고 필요할 때 step-up)
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .answer.memory import ChecklistStore
from .answer.service import RagService
from .answer.tools import annual_leave, probation
from .config import ROOT, settings
from .domain import Principal
from .ingest.index import KnowledgeIndex
from .search.retriever import search
from .security import authlog
from .security.aserver import USERS, principal
from .security.ratelimit import TokenBucket
from .security.tokens import TokenError, User, verify

log = logging.getLogger("buddypick")
logging.basicConfig(level=logging.INFO, format="%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


class State:
    service: RagService | None = None
    checklist: ChecklistStore | None = None
    index_ms: float = 0.0


state = State()
bucket = TokenBucket(settings.bucket_capacity, settings.bucket_refill_per_sec)


@asynccontextmanager
async def lifespan(app: FastAPI):
    t = time.perf_counter()
    index = await KnowledgeIndex().build_async()
    state.service = RagService(index)
    state.checklist = ChecklistStore()
    state.service.done_of = state.checklist.get
    state.index_ms = round((time.perf_counter() - t) * 1000)
    log.info(json.dumps({"event": "index_ready", "chunks": len(index.chunks), "ms": state.index_ms}))
    yield


app = FastAPI(title="buddypick API", version="1.0.0", lifespan=lifespan,
              description="가람소프트 신입사원 온보딩 챗봇 API (교육용 가상 데이터)")


@app.middleware("http")
async def access_log(request: Request, call_next):
    """JSON 구조화 로그 + 요청 ID (Day010). 질문 본문·토큰은 로그에 남기지 않는다."""
    rid = request.headers.get("x-request-id", uuid.uuid4().hex[:12])
    t = time.perf_counter()
    response = await call_next(request)
    response.headers["x-request-id"] = rid
    log.info(json.dumps({"event": "http", "rid": rid, "method": request.method, "path": request.url.path,
                         "status": response.status_code, "ms": round((time.perf_counter() - t) * 1000, 1)}))
    return response


# ---------------------------------------------------------------- 인가
PRM_PATH = "/.well-known/oauth-protected-resource"
SCOPES = ["kb:read", "hr:admin"]


def oauth_challenge(e: TokenError, prm_url: str) -> HTTPException:
    """401 invalid_token / 403 insufficient_scope 를 WWW-Authenticate 챌린지로 (Day011, Day016)."""
    parts = [f'resource_metadata="{prm_url}"', f'error="{e.error}"']
    if e.status == 403 and e.scope:
        parts.append(f'scope="{e.scope}"')
    return HTTPException(e.status, {"error": e.error, "error_description": e.desc, "scope": e.scope or None},
                         headers={"WWW-Authenticate": "Bearer " + ", ".join(parts)})


bearer = HTTPBearer(auto_error=False)


def require(*scopes: str):
    def dep(request: Request, cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
        prm_url = str(request.base_url).rstrip("/") + PRM_PATH
        if cred is None:
            raise oauth_challenge(TokenError("invalid_token", "Bearer 토큰이 필요합니다"), prm_url)
        try:
            return verify(cred.credentials, set(scopes))
        except TokenError as e:
            raise oauth_challenge(e, prm_url) from e
    return dep


def limited(user: User = Depends(require("kb:read"))) -> User:
    """사용자별 토큰 버킷. 비면 429 와 Retry-After."""
    if not bucket.allow(user.username):
        wait = max(1, round(bucket.retry_after(user.username)))
        raise HTTPException(429, "요청이 너무 많습니다. 잠시 후 다시 시도하세요", headers={"Retry-After": str(wait)})
    return user


def svc() -> RagService:
    if state.service is None:
        raise HTTPException(503, "색인을 준비 중입니다")
    return state.service


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500, examples=["법인카드 받으려면 뭐부터 해야 돼?"])


class DoneIn(BaseModel):
    done: bool


# ---------------------------------------------------------------- 공개
def _build_sig() -> str:
    try:
        from .buildsig import code_hash
        return code_hash()
    except Exception:
        return ""


@app.get("/health")
def health():
    s = state.service
    return {"status": "ok" if s else "starting", "chunks": len(s.index.chunks) if s else 0,
            "docs": len(s.index.docs) if s else 0, "model": s.llm.name if s else None,
            "memory": s.store.backend if s else None, "embedder": s.index.embedder.name if s else None,
            "vector_store": s.index.vector_backend if s else None,
            "graph_store": s.index.graph_backend if s else None,
            "graph": s.index.graph.stats() if s else None, "index_ms": state.index_ms, "build": _build_sig(),
            "today": settings.today.isoformat()}


@app.get(PRM_PATH)
def protected_resource_metadata():
    """RFC 9728 PRM (Day011). 토큰 없이 읽을 수 있는 유일한 문서 — 클라이언트는 여기서 인가 서버를 찾는다."""
    return {"resource": settings.resource_uri, "authorization_servers": [settings.as_url],
            "scopes_supported": SCOPES, "bearer_methods_supported": ["header"],
            "resource_name": "가람소프트 온보딩 지식 API"}


# ---------------------------------------------------------------- kb:read
def onboarding_of(p: Principal, s: RagService) -> dict:
    done = state.checklist.get(p.username)
    tl = s.index.graph.timeline(p, done)
    n_done = sum(t["status"] == "done" for t in tl)
    return {"user": p.username, "name": p.name, "hire_date": p.hire_date, "day_n": p.day_n(), "today": settings.today.isoformat(),
            "status": p.status, "timeline": tl, "done": n_done, "total": len(tl), "progress": round(n_done / max(len(tl), 1), 3),
            "leave": annual_leave(s.index, p), "probation": probation(s.index, p),
            "dot": s.index.graph.to_dot(p, done)}


@app.get("/me")
def me(user: User = Depends(require("kb:read")), s: RagService = Depends(svc)):
    return {"username": user.username, "name": user.name, "emp_no": user.emp_no, "division": user.division, "dept": user.dept,
            "grade": user.grade, "status": user.status, "hire_date": user.hire_date, "day_n": user.day_n(),
            "is_hr": user.is_hr, "attributes": user.attrs(), "scope": sorted(user.scope),
            "rate_remaining": bucket.remaining(user.username), "cache": s.cache.stats()}


@app.get("/documents")
def documents(user: User = Depends(require("kb:read")), s: RagService = Depends(svc)):
    """내 속성으로 볼 수 있는 문서만. 보이지 않는 문서는 제목도 개수도 알려 주지 않는다(존재 자체를 숨김)."""
    out = []
    for d in s.index.visible_docs(user):
        visible = [c for c in s.index.chunks if c.doc_id == d.doc_id and c.visible_to(user)]
        hidden = d.chunks - len(visible)
        out.append({**d.public(), "visible_chunks": len(visible), "hidden_sections": hidden,
                    "section_policies": sorted({c.policy_label for c in visible if c.restricted}),
                    "preview": visible[0].text if visible else ""})
    return {"visible": len(out), "documents": out, "attributes": user.attrs()}


@app.get("/glossary")
def glossary(user: User = Depends(require("kb:read")), s: RagService = Depends(svc)):
    rows = []
    for c in s.index.chunks:
        if c.doc_id == "GLOSSARY" and c.visible_to(user):
            cells = dict(x.split(": ", 1) for x in c.text.split(" / ") if ": " in x)
            rows.append({"term": cells.get("용어", ""), "meaning": cells.get("뜻", ""), "example": cells.get("예문", "")})
    return {"terms": rows}


@app.post("/search")
def search_api(body: AskIn, user: User = Depends(limited), s: RagService = Depends(svc)):
    r = search(s.index, body.question, user, k=settings.top_k)
    return {"allowed_chunks": r["allowed"], "before_rerank": r["before_rerank"],
            "results": [h.to_dict() for h in r["candidates"]]}


@app.post("/chat")
def chat(body: AskIn, user: User = Depends(limited), s: RagService = Depends(svc)):
    return s.ask(body.question, user)


def _events(result: dict):
    meta = {k: v for k, v in result.items() if k != "answer"}
    yield "meta", meta
    text = result["answer"]
    for i in range(0, len(text), 4):
        yield "token", text[i:i + 4]
    yield "done", {}


@app.post("/chat/stream")
async def chat_stream(body: AskIn, user: User = Depends(limited), s: RagService = Depends(svc)):
    """SSE (Day008): meta → token × N → done. 인용 검증을 마친 답변만 흘려보낸다(검증 후 스트리밍)."""
    result = await asyncio.to_thread(s.ask, body.question, user)

    async def gen():
        for ev, data in _events(result):
            yield f"event: {ev}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
            if ev == "token":
                await asyncio.sleep(0.01)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.websocket("/ws/chat")
async def ws_chat(ws: WebSocket):
    """WebSocket 채팅 (Day008). 브라우저 WebSocket 은 헤더를 못 붙이므로 첫 메시지로 토큰을 보낸다.

    첫 메시지: {"token": "...", "question": "..."} → 이후 {"question": "..."} 를 계속 보낼 수 있다.
    """
    await ws.accept()
    try:
        first = await ws.receive_json()
        user = verify(first.get("token", ""), {"kb:read"})
    except TokenError as e:
        await ws.send_json({"event": "error", "data": {"error": e.error, "error_description": e.desc}})
        await ws.close(code=4401)
        return
    msg = first
    try:
        while True:
            q = (msg.get("question") or "").strip()
            if len(q) >= 2:
                if not bucket.allow(user.username):
                    await ws.send_json({"event": "error", "data": {"error": "rate_limited"}})
                else:
                    result = await asyncio.to_thread(svc().ask, q, user)
                    for ev, data in _events(result):
                        await ws.send_json({"event": ev, "data": data})
            msg = await ws.receive_json()
    except WebSocketDisconnect:
        return


@app.get("/onboarding")
def onboarding(user: User = Depends(require("kb:read")), s: RagService = Depends(svc)):
    """내 온보딩: 입사일 기준 D+N 타임라인 · 과제 상태(완료/진행/대기) · 연차 · 수습 일정 · 절차 그래프."""
    return onboarding_of(user, s)


@app.put("/onboarding/tasks/{task_id}")
def mark_task(task_id: str, body: DoneIn, user: User = Depends(require("kb:read")), s: RagService = Depends(svc)):
    t = s.index.graph.tasks.get(task_id.upper())
    if not t or not t.applies_to(user):
        raise HTTPException(404, "내 체크리스트에 없는 과제입니다")
    if body.done and s.index.graph.status(t, user, state.checklist.get(user.username)) == "locked":
        raise HTTPException(409, {"error": "locked", "requires": t.requires, "message": "선행 과제를 먼저 끝내야 합니다"})
    state.checklist.set(user.username, t.id, body.done)
    return onboarding_of(user, s)


@app.get("/onboarding/team")
def onboarding_team(user: User = Depends(require("kb:read")), s: RagService = Depends(svc)):
    """팀장용: 같은 부서 신입(수습)의 온보딩 진행률. 속성(직급>=팀장 · 같은 부서)으로만 허용한다."""
    if user.grade not in ("팀장", "본부장"):
        raise HTTPException(403, "팀장 이상만 볼 수 있습니다")
    team = [principal(u) for u, rec in USERS.items() if rec["dept"] == user.dept and rec["status"] == "수습"]
    return {"team": [{k: v for k, v in onboarding_of(p, s).items() if k != "dot"} for p in team]}


@app.get("/graph/procedure")
def graph_procedure(user: User = Depends(require("kb:read")), s: RagService = Depends(svc)):
    g = s.index.graph
    return {"stats": g.stats(), "dot": g.to_dot(user, state.checklist.get(user.username))}


@app.get("/graph/export.cypher", response_class=PlainTextResponse)
def graph_export(user: User = Depends(require("kb:read")), s: RagService = Depends(svc)):
    """Neo4j 에 붙여 넣을 MERGE 스크립트 (Day019)."""
    return s.index.graph.to_cypher_script()


# ---------------------------------------------------------------- hr:admin (step-up)
@app.get("/hr/onboarding")
def hr_onboarding(user: User = Depends(require("hr:admin")), s: RagService = Depends(svc)):
    """인사팀 전용 (Day016). hr:admin 없는 토큰은 403 insufficient_scope + 필요 scope 힌트를 받는다.
    화면은 그 힌트로 인가 서버에 더 넓은 scope 를 다시 요청(step-up)한 뒤 재시도한다."""
    newbies = [p for p in (principal(u) for u in USERS) if p.day_n() <= 365]
    rows = []
    for p in newbies:
        o = onboarding_of(p, s)
        rows.append({"user": p.username, "name": p.name, "dept": p.dept, "status": p.status, "day_n": o["day_n"],
                     "progress": o["progress"], "done": o["done"], "total": o["total"],
                     "overdue": [t["name"] for t in o["timeline"] if t["overdue"]],
                     "next": next((t["name"] for t in o["timeline"] if t["status"] == "open"), None)})
    return {"hr": user.username, "newbies": rows, "activity": s.store.all_activity(), "cache": s.cache.stats(),
            "auth": authlog.recent()}  # 로그인·권한 상승 기록(인가 서버가 남긴 파일)


@app.get("/history")
def history(user: User = Depends(require("kb:read")), s: RagService = Depends(svc)):
    return {"turns": s.store.get(user.username)}


@app.delete("/history")
def clear_history(user: User = Depends(require("kb:read")), s: RagService = Depends(svc)):
    s.store.clear(user.username)
    return {"cleared": True}


@app.get("/eval/report")
def eval_report(user: User = Depends(require("kb:read"))):
    p = ROOT / "eval" / "report.json"
    if not p.exists():
        raise HTTPException(404, "평가 리포트가 없습니다. python -m eval.run_eval 을 먼저 실행하세요")
    return json.loads(p.read_text(encoding="utf-8"))
