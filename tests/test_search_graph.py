"""Day031~038: 속성 기반 권한(ABAC), 하이브리드 검색·리랭킹, 절차 그래프"""
import pytest

from app.domain import Clause, allowed, parse_policy
from app.search.retriever import search


def test_policy_parse_and_evaluate(P):
    pol = parse_policy("본부=개발본부; 직급>=팀장")
    assert pol == (Clause("본부", "=", ("개발본부",)), Clause("직급", ">=", ("팀장",)))
    assert allowed(pol, P["hong"]) and not allowed(pol, P["kim"]) and not allowed(pol, P["lee"])
    assert allowed(pol, P["park"])  # 인사팀은 온보딩 운영자라 전체 열람(개인정보는 마스킹된 채로)
    assert allowed(parse_policy("본부=영업본부,개발본부"), P["kim"])
    with pytest.raises(ValueError):
        parse_policy("직급>=대표이사")


def test_visible_docs_per_person(index, P):
    vis = {k: {d.doc_id for d in index.visible_docs(p)} for k, p in P.items()}
    assert len(vis["kim"]) == 11 and "DEV-GUIDE" in vis["kim"] and "SALES-GUIDE" not in vis["kim"]
    assert len(vis["lee"]) == 11 and "SALES-GUIDE" in vis["lee"] and "DEV-GUIDE" not in vis["lee"]
    assert len(vis["hong"]) == 13 and {"MGR-PROBATION", "HR-COMP"} <= vis["hong"]
    assert len(vis["park"]) == 15


def test_section_policy_inside_visible_doc(index, P):
    """문서는 보여도 그 안의 구역은 안 보일 수 있다 — 팀장은 평가 기준은 보지만 연봉 밴드는 못 본다."""
    comp = [c for c in index.chunks if c.doc_id == "HR-COMP"]
    seen = {c.heading for c in comp if c.visible_to(P["hong"])}
    assert "제6조(수습 평가 기준)" in seen and not any(h.startswith(("제9조", "연봉 밴드")) for h in seen)


def test_filter_before_rank(index, P):
    r = search(index, "운영 DB 접근 신청", P["kim"])
    assert all(c["heading"] != "운영 DB 접근" for c in (h.to_dict() for h in r["candidates"]))
    r2 = search(index, "운영 DB 접근 신청", P["hong"])
    assert r2["hits"][0].chunk.heading == "운영 DB 접근"
    assert r["allowed"] < r2["allowed"]


def test_rerank_prefers_same_topic(index, P):
    r = search(index, "VPN 신청 방법", P["lee"], k=4)
    assert r["hits"][0].chunk.doc_id == "IT-GUIDE" and "VPN" in r["hits"][0].chunk.text


def test_graph_channel_pulls_checklist_row(index, P):
    r = search(index, "VPN 신청", P["kim"], candidates=10)
    assert any(h.graph_rank and h.chunk.doc_id == "CHECKLIST" for h in r["candidates"])


def test_prerequisite_chain(index, P):
    g = index.graph
    assert [t.id for t in g.prerequisites("T14", P["kim"])] == ["T07", "T11", "T12", "T13"]
    assert [t.id for t in g.prerequisites("T08", P["kim"])] == ["T03", "T04", "T05", "T06"]
    assert g.find_task("법카 언제 나와?").id == "T14"


def test_task_status_per_person(index, P):
    g = index.graph
    done = {"T01", "T02", "T03", "T04", "T05", "T06", "T07"}
    assert g.status(g.tasks["T11"], P["kim"], done) == "open"
    assert g.status(g.tasks["T14"], P["kim"], done) == "locked"
    assert g.status(g.tasks["T08"], P["lee"], done) == "na"           # 영업본부에는 개발 서버 과제가 없다
    assert g.status(g.tasks["T13"], P["lee"], done) == "done"         # 경력 정규직은 전환이 이미 끝난 상태
    tl = g.timeline(P["kim"], done)
    assert tl[0]["date"] == "2027-03-02" and not any(t["id"] == "T09" for t in tl)


def test_cypher_export(index):
    script = index.graph.to_cypher_script()
    assert "MERGE (:Task {id:'T14'" in script and "[:REQUIRES" in script
