"""RAG 서비스: 질문 보완(멀티턴) → 거부 정책 → 계획 → 답변 → 인용 검증 → 담당자 연결 → 기록.

API·평가·테스트가 모두 이 클래스 하나를 쓴다. 계획(plan)은 ReAct(Day023)의 생각→행동→관찰을 trace.steps 에 남긴다.

  ① 도구 경로    '내' 연차·수습 종료일·과제 마감일·자격 판단 → 개인화 도구 (계산은 도구가, 근거는 규정 청크)
  ② 절차 경로    '○○ 하려면 뭐부터?' → 절차 그래프에서 선행 과제를 거슬러 올라간다 (여러 단계는 그래프가)
  ③ 담당자 경로  '누구한테 물어봐?' → 업무 담당자 안내에서 부서·담당자·내선
  ④ 검색 경로    그 밖의 질문 → 속성 권한 필터 → BM25+벡터+그래프 → RRF → 리랭킹 → LLM 답변
  근거가 없으면 지어내지 않고 '물어볼 사람'을 붙여 돌려준다(휴먼 핸드오프). 신입에게는 이게 가장 쓸모 있는 답이다.
도구·그래프 결과 줄은 '▸' 로 시작하고 결과를 만든 근거 청크 번호를 단다.
"""
from __future__ import annotations

import re
import time

from ..config import settings
from ..domain import Principal, expand_query
from ..ingest.index import Chunk, KnowledgeIndex
from ..search.retriever import search
from .llm import MockLLM, build_prompt, estimate_usage, make_llm, is_not_found, safe_error
from .memory import AnswerCache, ConversationStore, context_topic, rewrite_query
from .policy import CITE_RE, REFUSALS, detect_refusal, verify_citations
from .tools import ELIGIBLE_TOPICS, RULE_OF_TASK, annual_leave, deadline, eligibility, find, find_owner, probation

NO_EVIDENCE = "열람할 수 있는 사내 자료에서 근거를 찾지 못해 답변하지 않았어요. 추측해서 안내하지 않습니다."
FOOTER = "※ 버디는 사내 문서를 근거로 안내합니다. 개인 사정에 따라 다를 수 있으니 최종 확인은 담당 부서에 해 주세요."
STATUS_KO = {"done": "완료", "open": "지금 할 수 있음", "locked": "선행 과제 남음", "na": "해당 없음"}

LEAVE_RE = re.compile(r"(내|나|저|제)\s*(연차|휴가)|연차[^?]{0,8}(며칠|몇\s*일|몇\s*개|얼마나|남았|생겼)")
PROBATION_RE = re.compile(r"수습[^?]{0,10}(언제\s*끝|끝나|종료일|남았|언제까지)|정규직?\s*(전환)?[^?]{0,4}(언제|날짜|며칠)")
ELIGIBLE_RE = re.compile(r"(나|내가|저|제가|나도|저도)[^?]{0,15}(할\s*수|받을\s*수|신청할\s*수|가능|돼|되나|있어)"
                         r"|(할\s*수\s*있|받을\s*수\s*있|신청\s*가능|들어갈\s*수)")
DEADLINE_RE = re.compile(r"언제까지|마감|기한")
PROCEDURE_RE = re.compile(r"(하려면|받으려면|신청하려면|되려면|쓰려면|들어가려면)|(뭐부터|먼저\s*(해야|할)|선행|순서|절차)")
OWNER_RE = re.compile(r"(누구|어디|어느\s*(부서|팀))\s*(한테|에게|에|에서|로)?[^?]{0,8}(물어|문의|연락|신청|말해|가야|찾아)|담당자|담당\s*부서")

FOLLOWUPS = {
    "연차": ["경조 휴가는 며칠이야?", "연차는 언제까지 신청해?"],
    "복지포인트": ["그거 언제까지 써야 돼?", "복지포인트로 현금 전환 돼?"],
    "건강검진": ["건강검진 예약은 어디서 해?", "검진 비용은 누가 내?"],
    "법인카드": ["경비 청구는 언제까지 해야 돼?", "1회 50만 원 넘으면 어떻게 해?"],
    "재택근무": ["VPN은 어떻게 신청해?", "코어타임이 뭐야?"],
    "수습": ["수습 기간에도 급여 다 나와?", "법인카드 받으려면 뭐부터 해야 돼?"],
    "VPN": ["개발 서버 접근은 어떻게 신청해?", "비밀번호 규칙 알려줘"],
    "유연근무": ["코어타임이 뭐야?", "나 재택근무 할 수 있어?"],
    "급여": ["급여명세서는 어디서 봐?", "식대는 얼마야?"],
}


def chunk_cite(n: int, c: Chunk, via: str, rerank: float | None = None) -> dict:
    return {"n": n, "chunk_id": c.chunk_id, "doc_id": c.doc_id, "title": c.title, "heading": c.heading, "text": c.text,
            "category": c.category, "date": c.date, "kind": c.kind, "meta": c.meta, "restricted": c.restricted,
            "policy": c.policy_label, "via": via, "rerank": rerank}


class RagService:
    def __init__(self, index: KnowledgeIndex, llm=None, store: ConversationStore | None = None,
                 cache: AnswerCache | None = None):
        self.index = index
        self.llm = llm or make_llm()
        self.fallback = MockLLM()
        self.store = store or ConversationStore()
        self.cache = cache or AnswerCache(redis_url="" if store is not None and store.backend == "memory" else None)
        self.done_of = lambda user: set()   # 체크리스트 완료 상태 조회 (API 가 ChecklistStore 로 바꿔 끼운다)

    # ---------------------------------------------------------------- 공통
    def _sources(self, chunks: list[Chunk]) -> list[str]:
        return [f"{c.title} > {c.heading}: {c.text}" for c in chunks]

    def _finish(self, result: dict, lines: list[str], chunks: list[Chunk], via: str, head: str,
                support: bool = False) -> None:
        """'▸' 결과 줄 + (선택) 근거 원문 문장을 합치고, 실제로 인용된 출처만 남겨 번호를 다시 매긴다."""
        sources = self._sources(chunks)
        bullets = []
        if support:  # 결과 아래 근거 원문 문장을 덧붙여 사람이 바로 대조할 수 있게 한다
            text = self.fallback.answer(result["rewritten"] or result["question"], sources)
            bullets = [l for l in text.splitlines() if l.startswith("- ")][:2]
        answer = "\n".join([head, *lines, *bullets])
        result["issues"] += verify_citations(answer, sources)
        answer, used = self._renumber(answer, chunks)
        result["answer"] = answer + "\n\n" + FOOTER
        result["citations"] = [chunk_cite(i, c, via) for i, c in enumerate(used, 1)]
        result["usage"] = estimate_usage(self.fallback.name, build_prompt(result["question"], sources), answer)
        result["route"] = via

    @staticmethod
    def _renumber(answer: str, chunks: list) -> tuple[str, list]:
        used = []
        for m in CITE_RE.finditer(answer):
            n = int(m.group(1))
            if n not in used and 1 <= n <= len(chunks):
                used.append(n)
        mapping = {old: new for new, old in enumerate(used, 1)}
        return CITE_RE.sub(lambda m: f"[{mapping.get(int(m.group(1)), m.group(1))}]", answer), [chunks[n - 1] for n in used]

    def _cite_builder(self):
        order: list[str] = []

        def cite(ids: list[str]) -> str:
            for i in ids:
                if i not in order:
                    order.append(i)
            return "".join(f"[{order.index(i) + 1}]" for i in ids)
        return order, cite

    def _step(self, result: dict, thought: str, action: str, observation: str = "") -> None:
        result["trace"]["steps"].append({"thought": thought, "action": action, "observation": observation})

    def _refuse(self, result: dict, kind: str, matched: str, p: Principal) -> None:
        info = REFUSALS[kind]
        arts = [c for c in self.index.chunks if c.doc_id == "ETHICS" and c.heading.startswith(info["articles"]) and c.visible_to(p)]
        result.update(refused=True, refusal_type=kind, matched=matched, refusal_title=info["title"],
                      answer=f"{info['message']}\n{info['tip']}",
                      citations=[chunk_cite(i, c, "policy") for i, c in enumerate(arts, 1)])
        if info["handoff"]:
            result["handoff"] = find_owner(self.index, p, info["handoff"])
        self._step(result, f"'{matched}' 표현은 {info['kind']}에 해당한다",
                   "거부 정책 적용 — 검색하지 않음", f"행동강령 {', '.join(info['articles'])} 인용")

    # ---------------------------------------------------------------- ① 도구 경로
    def _tool_route(self, result: dict, q: str, p: Principal) -> bool:
        by_id = self.index.by_id()
        order, cite = self._cite_builder()
        lines: list[str] = []
        topics = [t for t in ELIGIBLE_TOPICS if t in (result.get("context_topic") or "") or t in q] or \
                 [t for t in ELIGIBLE_TOPICS if t.replace(" ", "") in q.replace(" ", "")]
        task = self.index.graph.find_task(q)
        if LEAVE_RE.search(q) and not re.search(r"신청|규정|기준|경조", q):
            out = annual_leave(self.index, p)
            if out.get("error"):
                return False
            self._step(result, "내 연차 일수를 묻는다. 입사일로 계산해야 하므로 도구를 쓴다", "annual_leave(hire_date)",
                       f"{out['days']}일")
            head = f"{p.name}님의 연차를 입사일({p.hire_date}) 기준으로 계산했어요."
            lines = [f"▸ 오늘({settings.today.isoformat()}) 기준 발생한 연차는 {out['days']}일입니다 — {out['basis']} {cite(out['evidence'])}",
                     f"▸ {out['next_text']} {cite(out['evidence'][:1])}"]
            result["tool"] = {"name": "annual_leave", **out}
        elif PROBATION_RE.search(q):
            out = probation(self.index, p)
            if out.get("error"):
                return False
            self._step(result, "수습 종료일을 묻는다. 입사일 + 3개월을 계산한다", "probation(hire_date)", out.get("end", out["status"]))
            head = f"{p.name}님의 수습 일정을 입사일({p.hire_date}) 기준으로 계산했어요."
            if out["status"] != "수습":
                lines = [f"▸ {p.name}님은 이미 {out['status']}직이라 수습 기간이 없습니다 {cite(out['evidence'])}"]
            else:
                lines = [f"▸ 수습 기간은 {out['end']}까지이며 {out['days_left']}일 남았습니다 {cite(out['evidence'])}",
                         f"▸ 팀장의 수습 평가는 {out['eval_by']}까지 진행됩니다 {cite(out['evidence'])}",
                         f"▸ 평가를 통과하면 {out['convert']}에 정규직으로 전환됩니다 {cite(out['evidence'])}"]
            result["tool"] = {"name": "probation", **out}
        elif topics and ELIGIBLE_RE.search(q):
            out = eligibility(self.index, p, topics[0])
            if not out:
                return False
            self._step(result, f"'{topics[0]}'을(를) 지금 쓸 수 있는지 묻는다. 내 고용 상태({p.status})로 판단한다",
                       f"eligibility(topic='{topics[0]}', status='{p.status}')", "가능" if out["ok"] else "아직 불가")
            head = f"{p.name}님({p.status} · {p.division})의 {topics[0]} 이용 여부를 확인했어요."
            lines = [f"▸ {'가능' if out['ok'] else '아직 불가'} — {out['text']} {cite(out['evidence'])}"]
            result["tool"] = {"name": "eligibility", **out}
        elif task and DEADLINE_RE.search(q):
            out = deadline(self.index, p, task.id)
            if out.get("error"):
                return False
            self._step(result, f"'{task.name}' 마감일을 묻는다. 체크리스트의 D+N 을 내 입사일에 더한다",
                       f"deadline(task='{task.id}')", out["due"] or out["recommended"])
            head = f"{p.name}님의 '{task.name}' 일정을 입사일({p.hire_date}) 기준으로 계산했어요."
            if out["due"]:
                left = out["days_left"]
                left_text = f"{left}일 남았습니다" if left >= 0 else f"{-left}일 지났습니다"
                lines.append(f"▸ 입사 후 {out['deadline_d']}일 이내, 즉 {out['due']}까지 해야 하며 오늘 기준 {left_text} {cite(out['evidence'])}")
            lines.append(f"▸ 권장 시점은 D+{out['d_plus']}({out['recommended']})입니다 {cite(out['evidence'][:1])}")
            result["tool"] = {"name": "deadline", **out}
        else:
            return False
        self._finish(result, lines, [by_id[i] for i in order], "tool", head)
        return True

    # ---------------------------------------------------------------- ② 절차 경로
    def _procedure_route(self, result: dict, q: str, p: Principal) -> bool:
        if not PROCEDURE_RE.search(q):
            return False
        g = self.index.graph
        target = g.find_task(q)
        if not target or not g._ok(target.evidence, p) or not (target.applies_to(p) or target.id == "T13"):
            return False
        done = self.done_of(p.username)
        chain = g.prerequisites(target.id, p) + [target]
        by_id = self.index.by_id()
        order, cite = self._cite_builder()
        self._step(result, f"'{target.name}'까지 여러 단계의 선행 과제가 있다. 문서 한 곳에 답이 없어 절차 그래프를 거슬러 올라간다",
                   "Cypher: (t:Task)-[:REQUIRES*1..]->(pre:Task)", f"선행 과제 {len(chain) - 1}개")
        lines = []
        for i, t in enumerate(chain, 1):
            st = g.status(t, p, done)
            lines.append(f"▸ {i}. {t.name} — D+{t.d_plus}({t.due(p).isoformat()}) · {STATUS_KO[st]} {cite([t.evidence])}")
        if target.id in RULE_OF_TASK and (rule := find(self.index, p, *RULE_OF_TASK[target.id])):
            lines.append(f"▸ 근거 규정: {rule.title} {rule.heading} {cite([rule.chunk_id])}")
        nxt = next((t for t in chain if g.status(t, p, done) == "open"), None)
        head = (f"'{target.name}'까지 가는 순서예요. 입사일({p.hire_date}) 기준 날짜와 지금 상태를 함께 표시했어요."
                + (f" 지금 할 일은 '{nxt.name}'입니다." if nxt else ""))
        result["procedure"] = {"target": target.id, "chain": [t.id for t in chain], "cypher": g.chain_cypher(target.id),
                               "next": nxt.id if nxt else None}
        self._finish(result, lines, [by_id[i] for i in order], "procedure", head)
        return True

    # ---------------------------------------------------------------- ③ 담당자 경로
    def _owner_route(self, result: dict, q: str, p: Principal) -> bool:
        if not OWNER_RE.search(q):
            return False
        owner = find_owner(self.index, p, q)
        if not owner:
            return False
        chunk = self.index.by_id()[owner["chunk_id"]]
        self._step(result, "물어볼 사람을 찾는다. 업무 담당자 안내에서 키워드가 가장 많이 겹치는 행을 고른다",
                   "find_owner(question)", f"{owner['dept']} {owner['name']}")
        result["handoff"] = owner
        self._finish(result, [f"▸ '{owner['task']}' 업무는 {owner['dept']} {owner['name']}님 담당이며 내선 {owner['ext']}번으로 연락하면 됩니다 [1]"],
                     [chunk], "handoff", "이 업무를 맡은 담당자를 찾았어요.")
        return True

    # ---------------------------------------------------------------- ④ 검색 경로
    def _search_route(self, result: dict, q: str, p: Principal) -> None:
        if (expanded := expand_query(q)) != q:
            self._step(result, "회사 문서에서 쓰는 표현으로 바꿔 찾는다", "동의어 확장", expanded)
            q = expanded
        found = search(self.index, q, p, k=settings.top_k)
        # 담당자 명단은 '무엇'에 대한 근거가 아니라 '누구'에게 물을지에 쓰인다 — 검색 답변의 근거에서는 뺀다
        hits = [h for h in found["hits"] if h.rerank >= settings.min_evidence and h.chunk.doc_id != "CONTACTS"]
        result["trace"].update(allowed_chunks=found["allowed"], before_rerank=found["before_rerank"],
                               candidates=[h.to_dict() for h in found["candidates"]])
        self._step(result, "문서 내용을 묻는 질문이다. 내 속성으로 볼 수 있는 범위 안에서 검색한다",
                   "search(권한 필터 → BM25+벡터+그래프 → RRF → 리랭킹)", f"열람 가능 {found['allowed']}청크 중 근거 {len(hits)}개")
        result["route"] = "search"
        if not hits:
            self._no_evidence(result, q, p)
            return
        sources = self._sources([h.chunk for h in hits])
        try:
            answer = self.llm.answer(q, sources)
        except Exception as e:  # 외부 LLM 장애가 나도 서비스는 계속된다
            answer, result["issues"] = self.fallback.answer(q, sources), [f"LLM 오류: {safe_error(e)}"]
            result["model"] = f"{self.fallback.name} (LLM 장애로 대체)"
        issues = [] if is_not_found(answer) else verify_citations(answer, sources)
        if issues and self.llm is not self.fallback:
            result["issues"] += issues
            answer = self.fallback.answer(q, sources)
            result["model"] = f"{self.fallback.name} (인용 검증 실패로 대체)"
            issues = verify_citations(answer, sources)
        result["issues"] += issues
        if is_not_found(answer):
            self._no_evidence(result, q, p)
            return
        answer, used = self._renumber(answer, hits)
        result["answer"] = answer + "\n\n" + FOOTER
        result["citations"] = [chunk_cite(i, h.chunk, "search", round(h.rerank, 3)) for i, h in enumerate(used, 1)]
        result["usage"] = estimate_usage(result["model"].split(" ")[0], build_prompt(q, sources), answer)

    def _no_evidence(self, result: dict, q: str, p: Principal) -> None:
        """근거 없음 → 추측하지 않고, 물어볼 담당자를 찾아 붙인다(휴먼 핸드오프)."""
        owner = find_owner(self.index, p, q)
        answer = NO_EVIDENCE
        if owner:
            answer += f"\n이 내용은 {owner['dept']} {owner['name']}님(내선 {owner['ext']})께 문의해 보세요. '{owner['task']}' 담당입니다."
            self._step(result, "근거가 없으니 지어내지 않고 사람에게 연결한다", "find_owner(question)", f"{owner['dept']} {owner['name']}")
        else:
            answer += "\n버디(같은 팀 선배)나 인사팀(내선 2101)에 물어보세요."
        result.update(refused=True, refusal_type="no_evidence", answer=answer, handoff=owner)

    # ---------------------------------------------------------------- 진입점
    def ask(self, question: str, p: Principal, remember: bool = True, use_cache: bool = True) -> dict:
        t0 = time.perf_counter()
        history = self.store.get(p.username) if remember else []
        rewritten = rewrite_query(question.strip(), history)
        q = rewritten
        cached = self.cache.get(p.username, q) if use_cache else None
        if cached:
            result = {**cached, "question": question, "cached": True}
        else:
            topic = context_topic(q)
            result = {"question": question, "rewritten": rewritten if rewritten != question.strip() else None,
                      "refused": False, "refusal_type": None, "model": self.llm.name, "citations": [], "issues": [],
                      "route": None, "cached": False, "handoff": None, "context_topic": topic,
                      "followups": FOLLOWUPS.get(topic or "", [])[:2], "trace": {"steps": []}}
            if result["rewritten"]:
                self._step(result, "앞 대화의 주제를 이어 묻는 질문이다", "질문 보완(멀티턴)", rewritten)
            if refusal := detect_refusal(q):
                self._refuse(result, *refusal, p)
            elif not (self._tool_route(result, q, p) or self._procedure_route(result, q, p) or self._owner_route(result, q, p)):
                self._search_route(result, q, p)
            if use_cache and not result["issues"] and not result.get("procedure"):  # 절차 상태는 체크할 때마다 바뀐다
                self.cache.put(p.username, q, {k: v for k, v in result.items() if k not in ("question", "cached")})
        result["ms"] = round((time.perf_counter() - t0) * 1000, 1)
        if remember:
            self.store.add(p.username, {"question": question, "rewritten": result["rewritten"], "answer": result["answer"],
                                        "refused": result["refused"], "route": result.get("route"),
                                        "topic": result.get("context_topic")})
        return result
