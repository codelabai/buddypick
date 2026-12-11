"""개인화 도구 5종. (Day003 tool use, Day023 ReAct, Day049 Tool 연동)

신입사원의 질문은 '내' 질문이 많다. '내 연차 며칠이야?', '나 재택근무 돼?', '건강검진 언제까지야?'
규정 문장만 찾아 주면 날짜 계산과 자격 판단은 신입이 직접 해야 한다. 그래서 계산은 도구가 한다.
도구는 사용자 속성(입사일·고용 상태·본부)을 토큰 클레임에서 받고, 계산 근거가 된 규정 청크를 함께 돌려준다.
근거 청크도 권한을 지킨다: 사용자에게 보이지 않는 문서는 근거로 쓰지 않는다(그러면 계산도 하지 않는다).

- annual_leave(p)        : 취업규칙 제9조로 지금까지 발생한 연차와 다음 발생일
- probation(p)           : 수습 종료일·수습 평가 마감일·정규직 전환일 (제3조)
- deadline(p, task)      : 온보딩 과제의 내 마감일(입사일 + D+N)과 남은 날
- eligibility(p, topic)  : 재택근무·법인카드·외부 교육·온콜·복지포인트·동호회를 지금 할 수 있는지
- find_owner(text)       : 업무 담당자 안내(XLSX)에서 물어볼 사람·내선 찾기
"""
from __future__ import annotations

import calendar
import datetime as dt
import re

from ..config import settings
from ..domain import Principal
from ..ingest.index import Chunk, KnowledgeIndex
from ..search.textutil import bigrams

TOOL_SPECS = {  # LLM 에 tool 정의로 넘기는 형태(JSON Schema 축약). 모의 모드에서는 규칙 플래너가 고른다.
    "annual_leave": {"description": "내 입사일 기준으로 발생한 연차 일수와 다음 발생일을 계산한다", "parameters": {}},
    "probation": {"description": "내 수습 종료일·수습 평가 마감일·정규직 전환일을 계산한다", "parameters": {}},
    "deadline": {"description": "온보딩 과제의 내 마감일을 계산한다", "parameters": {"task": "과제 이름"}},
    "eligibility": {"description": "제도를 지금 이용할 수 있는지 판단한다", "parameters": {"topic": "재택근무·법인카드 …"}},
    "find_owner": {"description": "업무 담당 부서·담당자·내선을 찾는다", "parameters": {"text": "질문"}},
}


def add_months(d: dt.date, n: int) -> dt.date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def find(index: KnowledgeIndex, p: Principal, doc_id: str, heading: str) -> Chunk | None:
    return next((c for c in index.chunks if c.doc_id == doc_id and c.heading.startswith(heading) and c.visible_to(p)), None)


def find_all(index: KnowledgeIndex, p: Principal, doc_id: str, heading: str) -> list[Chunk]:
    return [c for c in index.chunks if c.doc_id == doc_id and c.heading.startswith(heading) and c.visible_to(p)]


def won(n: int) -> str:
    return f"{n:,}"


# ---------------------------------------------------------------- 연차
def annual_leave(index: KnowledgeIndex, p: Principal, today: dt.date | None = None) -> dict:
    today = today or settings.today
    rule = find_all(index, p, "HR-RULES", "제9조")
    if not rule:
        return {"error": "permission"}
    months = 0
    while add_months(p.hired, months + 1) <= today:
        months += 1
    years = months // 12
    if years < 1:
        days, basis = min(months, 11), f"입사 1년 미만 · 개근한 달 {months}개 × 1일 (최대 11일)"
        nxt = add_months(p.hired, months + 1) if months < 11 else add_months(p.hired, 12)
        next_text = f"다음 연차는 {nxt.isoformat()}에 1일 발생합니다" if months < 11 else \
            f"입사 1주년({nxt.isoformat()})에 15일이 발생합니다"
    else:
        days = min(15 + (years - 1) // 2, 25)
        basis = f"근속 {years}년 · 15일 + 가산 {(years - 1) // 2}일 (최대 25일)"
        nxt = add_months(p.hired, (years + 1) * 12)
        next_text = f"다음 연차는 입사 {years + 1}주년({nxt.isoformat()})에 새로 계산됩니다"
    return {"days": days, "basis": basis, "months": months, "years": years, "next": nxt.isoformat(), "next_text": next_text,
            "evidence": [c.chunk_id for c in rule]}


# ---------------------------------------------------------------- 수습
def probation(index: KnowledgeIndex, p: Principal) -> dict:
    rule = find(index, p, "HR-RULES", "제3조")
    if not rule:
        return {"error": "permission"}
    if p.status != "수습":
        return {"status": p.status, "evidence": [rule.chunk_id]}
    end = add_months(p.hired, 3) - dt.timedelta(days=1)
    return {"status": "수습", "end": end.isoformat(), "eval_by": (end - dt.timedelta(days=14)).isoformat(),
            "convert": (end + dt.timedelta(days=1)).isoformat(), "days_left": (end - settings.today).days,
            "evidence": [rule.chunk_id]}


# ---------------------------------------------------------------- 과제 마감일
RULE_OF_TASK = {"T10": ("WELFARE", "제2조"), "T14": ("EXPENSE", "법인카드"), "T15": ("HR-RULES", "제7조"),
                "T06": ("IT-GUIDE", "VPN"), "T08": ("IT-GUIDE", "개발 서버"), "T12": ("HR-RULES", "제3조"),
                "T13": ("HR-RULES", "제3조"), "T16": ("DEV-GUIDE", "온콜"), "T02": ("ONBOARD-GUIDE", "사원증"),
                "T04": ("ONBOARD-GUIDE", "첫 주"), "T05": ("ONBOARD-GUIDE", "첫 주"), "T07": ("ONBOARD-GUIDE", "버디")}


def deadline(index: KnowledgeIndex, p: Principal, task_id: str) -> dict:
    g = index.graph
    t = g.tasks.get(task_id)
    if not t or not g._ok(t.evidence, p) or not t.applies_to(p):
        return {"error": "not_applicable"}
    evidence = [t.evidence]
    if task_id in RULE_OF_TASK and (rule := find(index, p, *RULE_OF_TASK[task_id])):
        evidence.append(rule.chunk_id)
    rec = p.hired + dt.timedelta(days=t.d_plus)
    due = p.hired + dt.timedelta(days=t.deadline) if t.deadline else None
    return {"task": t.name, "id": t.id, "recommended": rec.isoformat(), "d_plus": t.d_plus, "deadline_d": t.deadline,
            "due": due.isoformat() if due else None, "days_left": (due - settings.today).days if due else None,
            "evidence": evidence}


# ---------------------------------------------------------------- 자격 판단
def eligibility(index: KnowledgeIndex, p: Principal, topic: str) -> dict | None:
    prob = probation(index, p)
    convert = prob.get("convert")
    regular = p.status == "정규"

    def res(ok: bool, text: str, doc: str, heading: str) -> dict | None:
        rule = find(index, p, doc, heading)
        if not rule:
            return None  # 근거 문서를 볼 수 없는 사용자에게는 판단하지 않는다(그 제도 자체가 해당 없음)
        return {"topic": topic, "ok": ok, "text": text, "evidence": [rule.chunk_id]}

    if topic == "재택근무":
        return res(regular, "정규직이라 주 2회까지 재택근무를 신청할 수 있습니다. 신청은 전날 오후 6시까지 그룹웨어 근태 메뉴에서 합니다"
                   if regular else f"수습 기간에는 재택근무를 신청할 수 없습니다. 정규직 전환일({convert}) 이후 주 2회까지 신청할 수 있습니다",
                   "HR-RULES", "제7조")
    if topic == "법인카드":
        return res(regular, "정규직이라 그룹웨어에서 법인카드를 신청할 수 있고 재무팀이 5영업일 안에 발급합니다" if regular else
                   f"법인카드는 정규직 전환 후 신청합니다. 전환일({convert}) 이후 그룹웨어에서 신청하면 5영업일 안에 발급됩니다",
                   "EXPENSE", "법인카드")
    if topic == "외부 교육":
        return res(regular, "팀장 승인 후 외부 교육비를 연 200만 원까지 지원받을 수 있습니다" if regular else
                   f"수습 기간에는 외부 교육비를 지원하지 않습니다. 도서 구입비(연 30만 원)는 지금도 지원됩니다. 외부 교육은 {convert} 이후 가능합니다",
                   "WELFARE", "제5조")
    if topic == "온콜":
        return res(regular, "정규직이라 플랫폼개발팀 온콜 순번에 참여합니다" if regular else
                   f"온콜은 정규직 전환 후부터 참여합니다. 전환일({convert}) 이후 순번에 들어갑니다", "DEV-GUIDE", "온콜")
    if topic == "동호회":
        d = p.day_n()
        ok = d >= 30
        when = (p.hired + dt.timedelta(days=30)).isoformat()
        return res(ok, f"입사 {d}일째라 동호회에 가입할 수 있고 활동비는 월 3만 원입니다" if ok else
                   f"동호회 가입은 입사 1개월 후({when})부터 할 수 있습니다", "WELFARE", "제4조")
    if topic == "복지포인트":
        start = 1 if p.hired.year < settings.today.year else p.hired.month
        months = 12 - start + 1
        total = round(1_000_000 * months / 12)
        if regular:
            text = f"올해 복지포인트는 {months}개월분 {won(total)}포인트이며 전액 지급됩니다. 12월 20일까지 써야 합니다"
        else:
            text = (f"올해 복지포인트는 {months}개월분 {won(total)}포인트입니다. 수습 기간이라 50%인 {won(total // 2)}포인트를 먼저 받고, "
                    f"정규직 전환({convert}) 후 나머지를 받습니다")
        return res(True, text, "WELFARE", "제1조")
    return None


ELIGIBLE_TOPICS = ("재택근무", "법인카드", "외부 교육", "온콜", "동호회", "복지포인트")


# ---------------------------------------------------------------- 담당자 찾기
def _cells(text: str) -> dict:
    return dict(x.split(": ", 1) for x in text.split(" / ") if ": " in x)


def find_owner(index: KnowledgeIndex, p: Principal, text: str, min_score: float = 0.2) -> dict | None:
    """질문과 '업무·키워드' 열이 가장 많이 겹치는 담당자 행. 2-gram 겹침 비율로 고른다."""
    q = set(bigrams(text)) | {w for w in re.findall(r"[a-z]+", text.lower())}
    best, best_score = None, 0.0
    for c in index.chunks:
        if c.doc_id != "CONTACTS" or not c.visible_to(p):
            continue
        x = _cells(c.text)
        keys = [k.strip() for k in (x.get("업무", "") + ", " + x.get("키워드", "")).replace("·", ", ").split(",") if k.strip()]
        hits = sum(1 for k in keys if k.lower().replace(" ", "") in text.lower().replace(" ", ""))
        grams = set(bigrams(" ".join(keys))) | {k.lower() for k in keys if k.isascii()}
        score = hits + len(q & grams) / max(len(q), 1)
        if score > best_score:
            best, best_score = (c, x), score
    if not best or best_score < min_score:
        return None
    c, x = best
    return {"task": x.get("업무"), "dept": x.get("담당 부서"), "name": x.get("담당자"), "ext": x.get("내선"),
            "chunk_id": c.chunk_id, "score": round(best_score, 2)}
