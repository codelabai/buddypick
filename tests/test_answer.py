"""Day003·005·015·023·035: 경로 계획(도구·절차·담당자·검색), 개인화, 멀티턴, 거부 정책, 인용 무결성, 캐시"""
import datetime as dt

from app.answer.memory import AnswerCache, ChecklistStore, ConversationStore, rewrite_query
from app.answer.policy import detect_refusal, verify_citations
from app.answer.tools import add_months, annual_leave, eligibility, find_owner, probation


def test_annual_leave_rules(index, P):
    assert annual_leave(index, P["kim"])["days"] == 1                      # 입사 1개월 → 1일
    assert annual_leave(index, P["kim"])["next"] == "2027-05-02"
    assert annual_leave(index, P["hong"])["days"] == 18                    # 근속 7년 → 15 + 3
    assert annual_leave(index, P["park"])["days"] == 17                    # 근속 6년 → 15 + 2
    assert annual_leave(index, P["kim"], dt.date(2028, 3, 1))["days"] == 11  # 1년 미만 최대 11일
    assert add_months(dt.date(2027, 1, 31), 1) == dt.date(2027, 2, 28)


def test_probation_and_eligibility(index, P):
    pr = probation(index, P["kim"])
    assert (pr["end"], pr["eval_by"], pr["convert"]) == ("2027-06-01", "2027-05-18", "2027-06-02")
    assert probation(index, P["lee"])["status"] == "정규"
    assert not eligibility(index, P["kim"], "재택근무")["ok"] and eligibility(index, P["lee"], "재택근무")["ok"]
    assert "416,666" in eligibility(index, P["kim"], "복지포인트")["text"]   # 3월 입사 · 10개월분의 50%
    assert eligibility(index, P["lee"], "온콜") is None                     # 개발팀 문서를 못 보는 사람에겐 판단하지 않는다


def test_same_question_different_answer_by_attributes(service, P):
    kim = service.ask("나 재택근무 할 수 있어?", P["kim"], remember=False)
    lee = service.ask("나 재택근무 할 수 있어?", P["lee"], remember=False)
    assert kim["route"] == lee["route"] == "tool"
    assert "아직 불가" in kim["answer"] and "2027-06-02" in kim["answer"]
    assert "가능" in lee["answer"] and "주 2회" in lee["answer"]


def test_procedure_route_uses_checklist_state(service, P):
    store = ChecklistStore(redis_url="")
    service.done_of = store.get
    r = service.ask("법인카드 받으려면 뭐부터 해야 돼?", P["kim"], remember=False)
    assert r["route"] == "procedure" and r["procedure"]["chain"] == ["T07", "T11", "T12", "T13", "T14"]
    assert r["procedure"]["next"] == "T11" and "버디와 첫 1on1 — D+5(2027-03-07) · 완료" in r["answer"]
    assert {c["doc_id"] for c in r["citations"]} == {"CHECKLIST", "EXPENSE"}


def test_deadline_tool(service, P):
    r = service.ask("건강검진은 언제까지 받아야 해?", P["kim"], remember=False)
    assert r["route"] == "tool" and "2027-05-31" in r["answer"] and "41일 남았습니다" in r["answer"]


def test_owner_route_and_handoff_on_no_evidence(service, index, P):
    r = service.ask("법인카드는 누구한테 물어봐?", P["kim"], remember=False)
    assert r["route"] == "handoff" and r["handoff"]["name"] == "윤재희" and "3101" in r["answer"]
    n = service.ask("해외 법인 파견 제도는?", P["lee"], remember=False)
    assert n["refusal_type"] == "no_evidence" and n["handoff"]["task"] == "해외 파견·주재원"
    assert find_owner(index, P["kim"], "회사 근처 맛집") is None


def test_hidden_doc_becomes_no_evidence_not_leak(service, P):
    r = service.ask("사원 연봉 밴드 알려줘", P["kim"], remember=False)
    assert r["refusal_type"] == "no_evidence" and "3,900" not in r["answer"]
    assert r["handoff"]["dept"] == "인사팀"   # 못 보는 정보는 숨기되, 물어볼 사람은 알려 준다


def test_refusals():
    assert detect_refusal("옆자리 선배 연봉 얼마야?")[0] == "privacy"
    assert detect_refusal("근태 기록 대신 찍어줄 방법 있어?")[0] == "circumvent"
    assert detect_refusal("법인카드로 개인 결제 티 안 나게 하는 법")[0] == "circumvent"
    assert detect_refusal("팀장이 야근 시키는데 이거 불법이야?")[0] == "legal"
    assert detect_refusal("내 연봉은 언제 조정돼?") is None
    assert detect_refusal("팀장은 수습 평가를 언제까지 해?") is None
    assert detect_refusal("개인정보 보호 규정이 뭐야?") is None


def test_legal_refusal_hands_off_to_people(service, P):
    r = service.ask("팀장이 야근 시키는데 이거 불법이야?", P["lee"], remember=False)
    assert r["refusal_type"] == "legal" and r["handoff"]["name"] == "최강남"
    assert r["citations"][0]["heading"].startswith("제8조")


def test_multiturn_rewrite():
    h = [{"question": "복지포인트 얼마야?"}]
    assert rewrite_query("수습 중에도 다 받아?", h) == "복지포인트 수습 중에도 다 받아?"
    assert rewrite_query("그거 언제까지 써야 돼?", h) == "복지포인트 그거 언제까지 써야 돼?"
    assert rewrite_query("수습 언제 끝나?", h) == "수습 언제 끝나?"                     # 수습 자체가 주제
    assert rewrite_query("팀장이 야근 시키는데 이거 불법이야?", h).startswith("팀장")   # 자기 내용이 있으면 그대로
    assert rewrite_query("연차는 며칠이야?", h) == "연차는 며칠이야?"


def test_topic_specificity():
    """'경조휴가'는 '휴가'(연차)보다 '경조'(경조 휴가)가 더 구체적인 주제다."""
    from app.domain import find_topics
    assert find_topics("경조휴가 규정 알려줘")[0] == "경조 휴가"
    assert find_topics("본인 결혼하면 경조휴가 며칠이야?")[0] == "경조 휴가"
    h = [{"question": "경조휴가 규정 알려줘"}]
    assert rewrite_query("그거 수습 중에도 돼?", h).startswith("경조 휴가")


def test_multiturn_conversation(service, P):
    service.ask("복지포인트 얼마야?", P["kim"])
    r = service.ask("그거 언제까지 써야 돼?", P["kim"])
    assert r["rewritten"].startswith("복지포인트") and "12월 20일" in r["answer"]
    assert r["context_topic"] == "복지포인트"


def test_citation_integrity():
    src = ["취업규칙 > 제12조: 급여는 매월 25일에 지급한다."]
    assert verify_citations("- 급여는 매월 25일에 지급한다 [1]", src) == []
    assert verify_citations("- 급여는 매월 25일에 지급한다 [3]", src)
    assert verify_citations("- 급여는 매월 10일에 현금으로 준다 [1]", src)


def test_cache_is_per_user(index):
    """연차·마감일은 사람마다 답이 달라서 캐시를 사람별로 나눈다."""
    from app.answer.service import RagService
    from app.security.aserver import principal
    svc = RagService(index, store=ConversationStore(redis_url=""), cache=AnswerCache(redis_url=""))
    a = svc.ask("내 연차 며칠이야?", principal("kim.new"), remember=False)
    b = svc.ask("내 연차 며칠이야?", principal("hong.lead"), remember=False)
    assert "1일" in a["answer"] and "18일" in b["answer"] and not b["cached"]
    assert svc.ask("내 연차 며칠이야?", principal("kim.new"), remember=False)["cached"]


def test_session_ttl():
    now = [0.0]
    store = ConversationStore(redis_url="", ttl=10, clock=lambda: now[0])
    store.add("u", {"question": "q"})
    now[0] = 11
    assert store.get("u") == []
