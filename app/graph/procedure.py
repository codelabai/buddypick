"""온보딩 절차 그래프. (Day036 지식 그래프 모델링, Day037 GraphRAG, Day038 그래프 질의, Day019 Neo4j)

'법인카드 받으려면 뭐부터 해야 돼?' 는 문서 한 곳에 답이 없다. 체크리스트의 '선행 과제' 열을 따라
법인카드 신청 ← 정규직 전환 ← 수습 평가 ← 수습 중간 면담 ← 버디 1on1 처럼 여러 단계를 거슬러 올라가야 한다.
검색(비슷한 문장 찾기)으로는 이 사슬을 만들 수 없어서 그래프로 푼다.

  노드  Task(과제ID·이름·권장 D+·마감 D+·대상)  Dept(담당 부서)  Topic(업무 주제)
  관계  (Task)-[:REQUIRES]->(Task)    체크리스트 '선행 과제' 열
        (Task)-[:OWNED_BY]->(Dept)    체크리스트 '담당' 열
        (Topic)-[:HANDLED_BY]->(Dept) 업무 담당자 안내(XLSX) 행
  모든 관계는 근거 청크 ID(evidence)를 가진다 — 벡터 색인과 같은 ID 라서 답변의 출처 번호로 바로 이어진다.
  관계를 따라갈 때도 근거 청크가 그 사용자에게 보일 때만 따라간다(그래프로 권한을 우회하지 못하게).
Neo4j 에 넣을 때는 to_cypher_script() 의 MERGE 문을 그대로 붙여 넣는다. 데모는 같은 모델을 메모리에서 탐색한다.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from ..config import settings
from ..domain import Principal, find_topics

# 질문 표현 → 과제ID (과제 이름이 문장 속에서 조금씩 다르게 불리기 때문)
TASK_KEYS = [
    ("T14", ["법인카드", "법카"]), ("T15", ["재택"]), ("T16", ["온콜"]), ("T13", ["정규직 전환", "정규 전환", "정규직"]),
    ("T12", ["수습 평가"]), ("T11", ["중간 면담"]), ("T10", ["건강검진", "검진"]), ("T08", ["개발 서버"]),
    ("T09", ["crm"]), ("T06", ["vpn"]), ("T05", ["보안 서약", "서약서"]), ("T04", ["보안 교육", "보안교육"]),
    ("T07", ["1on1", "버디"]), ("T03", ["노트북", "계정"]), ("T02", ["사원증"]), ("T01", ["근로계약"]),
]


@dataclass
class Task:
    id: str
    name: str
    d_plus: int
    deadline: int          # 0 이면 마감 없음
    audience: str          # 전체 / 개발본부 / 영업본부 / 수습
    owner: str
    desc: str
    requires: list[str]
    evidence: str          # 체크리스트 행 청크 ID

    def applies_to(self, p: Principal) -> bool:
        if self.audience == "전체":
            return True
        if self.audience == "수습":
            return p.status == "수습"
        return p.division == self.audience

    def due(self, p: Principal) -> dt.date:
        return p.hired + dt.timedelta(days=self.d_plus)


@dataclass
class Edge:
    src: str
    type: str
    dst: str
    evidence: str


@dataclass
class ProcedureGraph:
    tasks: dict[str, Task] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    visible: dict[str, object] = field(default_factory=dict)   # 청크 ID → Chunk (권한 확인용)
    backend: object = None   # graph.neo4jstore.Neo4jBackend — 있으면 탐색·이웃 질의를 Neo4j 에서 실행

    # ------------------------------------------------------------ 조회
    def find_task(self, text: str) -> Task | None:
        low = text.lower()
        for tid, keys in TASK_KEYS:
            if tid in self.tasks and any(k in low for k in keys):
                return self.tasks[tid]
        return None

    def _ok(self, evidence: str, p: Principal) -> bool:
        c = self.visible.get(evidence)
        return c is not None and c.visible_to(p)

    def _visible_evidence(self, p: Principal) -> list[str]:
        return [cid for cid, c in self.visible.items() if c.visible_to(p)]

    def _prereq_order_memory(self, tid: str, p: Principal) -> list[str]:
        """인메모리 탐색의 위상 순서(먼저 할 것부터). Neo4j 를 쓸 때도 결과를 이 순서에 맞춰 정렬한다."""
        order: list[str] = []

        def visit(t: str) -> None:
            for e in self.edges:
                if e.src == f"Task:{t}" and e.type == "REQUIRES" and self._ok(e.evidence, p):
                    pre = e.dst.split(":", 1)[1]
                    if pre not in order:
                        visit(pre)
                        if pre not in order:
                            order.append(pre)
        visit(tid)
        return order

    def prerequisites(self, tid: str, p: Principal) -> list[Task]:
        """선행 과제 전체를 위상 순서(먼저 할 것부터)로. (Cypher: (t)-[:REQUIRES*1..]->(pre))

        Neo4j 백엔드가 있으면 도달 가능 집합은 Cypher 가 계산하고, 나열 순서만 인메모리 위상 순서에 맞춘다 —
        두 경로의 권한 규칙(보이는 근거만 따라감)이 같으므로 결과는 같아야 하고, 실패하면 인메모리로 내려간다.
        """
        order = self._prereq_order_memory(tid, p)
        if self.backend is not None and not self.backend.dead:
            try:
                reachable = set(self.backend.prerequisite_ids(tid, self._visible_evidence(p)))
                order = [t for t in order if t in reachable]
            except Exception:
                pass  # 인메모리 결과를 그대로 쓴다
        return [self.tasks[t] for t in order if self.tasks[t].applies_to(p) or t == "T13"]

    def status(self, t: Task, p: Principal, done: set[str]) -> str:
        """done(완료) · open(지금 할 수 있음) · locked(선행 과제가 남음) · na(해당 없음)"""
        if not t.applies_to(p):
            return "done" if t.id == "T13" and p.status == "정규" else "na"
        if t.id in done or (t.id == "T13" and p.status == "정규"):
            return "done"
        pres = [self.tasks[r] for r in t.requires if r in self.tasks]
        if any(self.status(r, p, done) not in ("done", "na") for r in pres):
            return "locked"
        return "open"

    def timeline(self, p: Principal, done: set[str]) -> list[dict]:
        today = settings.today
        out = []
        for t in sorted(self.tasks.values(), key=lambda x: (x.d_plus, x.id)):
            st = self.status(t, p, done)
            if st == "na":
                continue
            due = p.hired + dt.timedelta(days=t.deadline) if t.deadline else None
            out.append({"id": t.id, "name": t.name, "d_plus": t.d_plus, "date": t.due(p).isoformat(),
                        "deadline": due.isoformat() if due else None, "owner": t.owner, "desc": t.desc,
                        "requires": t.requires, "status": st, "evidence": t.evidence,
                        "overdue": bool(due and st != "done" and due < today)})
        return out

    def neighbors(self, entity: str, p: Principal) -> list[Edge]:
        memory = [e for e in self.edges if entity in (e.src, e.dst) and self._ok(e.evidence, p)]
        if self.backend is None or self.backend.dead:
            return memory
        try:
            rows = self.backend.neighbor_rows(entity.split(":", 1)[1], self._visible_evidence(p))
        except Exception:
            return memory
        # Neo4j 가 돌려준 관계를 인메모리 관계 순서에 맞춘다 — 복사본이라 같은 관계가 인메모리에 있다
        pos = {(e.src, e.type, e.dst, e.evidence): e for e in memory}
        out = []
        for r in rows:
            key = (f"{r['sl']}:{r['src']}", r["type"], f"{r['dl']}:{r['dst']}", r["evidence"])
            if key in pos:
                out.append(pos[key])
        return out if out or not memory else memory  # 복사본이 비면(동기화 실패) 인메모리로

    def find_entities_in(self, text: str) -> list[str]:
        ents = [f"Topic:{t}" for t in find_topics(text)]
        if t := self.find_task(text):
            ents.append(f"Task:{t.id}")
        return ents

    def stats(self) -> dict:
        nodes = {e.src for e in self.edges} | {e.dst for e in self.edges} | {f"Task:{t}" for t in self.tasks}
        return {"nodes": len(nodes), "edges": len(self.edges), "tasks": len(self.tasks)}

    # ------------------------------------------------------------ 표현
    @staticmethod
    def chain_cypher(tid: str) -> str:
        return ("MATCH (t:Task {id: $id})-[:REQUIRES*1..]->(pre:Task)\n"
                "WHERE pre.audience IN $my_audiences\n"
                "RETURN DISTINCT pre.id, pre.name, pre.d_plus ORDER BY pre.d_plus")

    def to_dot(self, p: Principal, done: set[str], highlight: set[str] | None = None) -> str:
        colors = {"done": ("#e7f6ef", "#1f9d6c"), "open": ("#fff4d6", "#e0a100"), "locked": ("#f1f1f4", "#a0a3ad")}
        lines = ['digraph G { rankdir=LR; bgcolor="transparent"; nodesep=0.25; ranksep=0.45;',
                 'node [shape=box style="rounded,filled" fontname="Pretendard,Malgun Gothic" fontsize=11 penwidth=1.4];',
                 'edge [color="#b9bcc6" arrowsize=0.6];']
        shown = set()
        for t in self.tasks.values():
            st = self.status(t, p, done)
            if st == "na":
                continue
            fill, line = colors[st]
            pen = 3 if highlight and t.id in highlight else 1.4
            mark = {"done": "완료", "open": "진행", "locked": "대기"}[st]
            lines.append(f'"{t.id}" [label="{t.name}\\nD+{t.d_plus} · {mark}" fillcolor="{fill}" color="{line}" penwidth={pen}];')
            shown.add(t.id)
        for t in self.tasks.values():
            for r in t.requires:
                if t.id in shown and r in shown:
                    lines.append(f'"{r}" -> "{t.id}";')
        return "\n".join(lines + ["}"])

    def to_cypher_script(self) -> str:
        out = ["// buddypick 온보딩 절차 그래프 — Neo4j 에 붙여 넣기 (Day019)"]
        for t in self.tasks.values():
            out.append(f"MERGE (:Task {{id:'{t.id}', name:'{t.name}', d_plus:{t.d_plus}, deadline:{t.deadline}, "
                       f"audience:'{t.audience}'}});")
        for e in self.edges:
            sl, sv = e.src.split(":", 1)
            dl, dv = e.dst.split(":", 1)
            key = "id" if sl == "Task" else "name"
            dkey = "id" if dl == "Task" else "name"
            out.append(f"MERGE (a:{sl} {{{key}:'{sv}'}}) MERGE (b:{dl} {{{dkey}:'{dv}'}}) "
                       f"MERGE (a)-[:{e.type} {{evidence:'{e.evidence}'}}]->(b);")
        return "\n".join(out)


def _cells(text: str) -> dict:
    return dict(p.split(": ", 1) for p in text.split(" / ") if ": " in p)


def build_graph(chunks: list) -> ProcedureGraph:
    g = ProcedureGraph(visible={c.chunk_id: c for c in chunks})
    for c in chunks:
        if c.doc_id == "CHECKLIST" and c.kind == "table_row":
            x = _cells(c.text)
            reqs = [r.strip() for r in x.get("선행 과제", "").split(",") if r.strip()]
            t = Task(x["과제ID"], x["과제"], int(x["권장 시점(D+)"]), int(x.get("마감(D+)", 0) or 0), x["대상"], x["담당"],
                     x.get("설명", ""), reqs, c.chunk_id)
            g.tasks[t.id] = t
            for r in reqs:
                g.edges.append(Edge(f"Task:{t.id}", "REQUIRES", f"Task:{r}", c.chunk_id))
            g.edges.append(Edge(f"Task:{t.id}", "OWNED_BY", f"Dept:{t.owner}", c.chunk_id))
        elif c.doc_id == "CONTACTS" and c.kind == "table_row":
            x = _cells(c.text)
            for topic in find_topics(x.get("업무", "") + " " + x.get("키워드", "")):
                g.edges.append(Edge(f"Topic:{topic}", "HANDLED_BY", f"Dept:{x['담당 부서']}", c.chunk_id))
    return g
