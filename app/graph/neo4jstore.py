"""Neo4j 절차 그래프 백엔드. (Day019 Neo4j, Day037~038 GraphRAG 그래프 질의)

NEO4J_URI·NEO4J_USER·NEO4J_PASSWORD 가 모두 있고 연결되면, 색인할 때 만든 절차 그래프를
Neo4j(AuraDB 등)에 MERGE 로 맞춰 넣고 사슬 탐색·이웃 조회를 Cypher 로 실행한다.
비어 있거나 연결·질의가 실패하면 인메모리 탐색으로 자동 대체한다 — 모델은 같고 저장소만 갈아 끼운다.

권한 규칙은 저장소가 바뀌어도 같다: 관계를 따라갈 때는 그 관계의 근거 청크(evidence)가
질문한 사람에게 보일 때만 따라간다. 보이는 근거 ID 목록을 질의 매개변수로 넘겨 Neo4j 안에서 걸러,
보이지 않는 관계는 경로에서 아예 빠진다(그래프로 권한을 우회하지 못하게).

무료 AuraDB 인스턴스는 DB 가 하나라 여러 예시 프로젝트가 나눠 쓴다. 그래서 모든 노드·관계에
scope 속성(프로젝트명)을 달고, 동기화는 자기 scope 안에서만 지우고 다시 쓰며, 질의에는 항상
scope 조건을 붙인다. 다른 프로젝트의 그래프는 절대 건드리지 않는다.
"""
from __future__ import annotations

import json
import logging

from ..config import settings

log = logging.getLogger("buddypick")


def json_event(event: str, **kw) -> str:
    return json.dumps({"event": event, **kw}, ensure_ascii=False)


def connect(uri: str | None = None, user: str | None = None, password: str | None = None):
    """연결되면 neo4j Driver, 아니면 None. 세 값이 모두 있어야 시도한다."""
    uri = settings.neo4j_uri if uri is None else uri
    user = settings.neo4j_user if user is None else user
    password = settings.neo4j_password if password is None else password
    if not (uri and user and password):
        return None
    try:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(uri, auth=(user, password), connection_timeout=2, max_connection_lifetime=300)
        driver.verify_connectivity()
        return driver
    except Exception as e:
        log.warning(json_event("neo4j_connect_failed", error=type(e).__name__))
        return None


class Neo4jBackend:
    """절차 그래프의 Neo4j 복사본에 대한 질의.

    인메모리 그래프가 원본(단일 출처)이고, 이 백엔드는 기동 때 그 내용을 통째로 맞춰 넣는다.
    질의가 한 번이라도 실패하면 dead 플래그를 세우고 이후 질의는 인메모리로 내려간다.
    """

    def __init__(self, driver, scope: str = "buddypick"):
        self.driver = driver
        self.scope = scope
        self.dead = False

    @property
    def backend(self) -> str:
        return "neo4j"

    # ------------------------------------------------------------ 동기화
    def sync(self, graph) -> dict:
        """인메모리 그래프를 자기 scope 안에 그대로 맞춘다. 그래프는 작으므로 scope 안에서 지우고 다시 넣는다.

        다른 프로젝트(scope 가 다른 노드·관계)는 절대 지우지 않는다 — 무료 AuraDB 를 나눠 쓰기 때문이다.
        """
        tasks = [{"id": t.id, "name": t.name, "d_plus": t.d_plus, "deadline": t.deadline,
                  "audience": t.audience, "owner": t.owner} for t in graph.tasks.values()]
        edges = []
        for e in graph.edges:
            sl, sv = e.src.split(":", 1)
            dl, dv = e.dst.split(":", 1)
            edges.append({"sl": sl, "sv": sv, "type": e.type, "dl": dl, "dv": dv, "evidence": e.evidence})
        with self.driver.session() as s:
            s.execute_write(self._sync_tx, tasks, edges, self.scope)
        non_task = {(e["sl"], e["sv"]) for e in edges if e["sl"] != "Task"} | {(e["dl"], e["dv"]) for e in edges if e["dl"] != "Task"}
        return {"tasks": len(tasks), "edges": len(edges), "nodes": len(tasks) + len(non_task)}

    LABELS = ("Task", "Dept", "Topic")

    @staticmethod
    def _sync_tx(tx, tasks: list[dict], edges: list[dict], scope: str) -> None:
        tx.run("MATCH ()-[r]->() WHERE r.scope = $scope DELETE r", scope=scope)
        tx.run("MATCH (n) WHERE n.scope = $scope DELETE n", scope=scope)
        tx.run("UNWIND $rows AS row MERGE (t:Task {id: row.id, scope: $scope}) "
               "SET t.name = row.name, t.d_plus = row.d_plus, t.deadline = row.deadline, "
               "t.audience = row.audience, t.owner = row.owner", rows=tasks, scope=scope)
        for label in ("Dept", "Topic"):
            names = sorted({e["sv"] for e in edges if e["sl"] == label} | {e["dv"] for e in edges if e["dl"] == label})
            if names:
                tx.run(f"UNWIND $names AS name MERGE (n:{label} {{name: name, scope: $scope}})", names=names, scope=scope)
        # 관계는 (출발 레이블, 종류, 도착 레이블) 조합별로 묶는다. 레이블·종류는 코드 안에서 정해진 값뿐이고
        # Cypher 에 매개변수로 못 넣으므로, 화이트리스트 확인 뒤 문자열에 넣는다.
        groups: dict[tuple[str, str, str], list[dict]] = {}
        for e in edges:
            assert e["sl"] in Neo4jBackend.LABELS and e["dl"] in Neo4jBackend.LABELS and e["type"].isupper(), e
            groups.setdefault((e["sl"], e["dl"], e["type"]), []).append(e)
        for (sl, dl, rel), rows in sorted(groups.items()):
            skey = "id" if sl == "Task" else "name"
            dkey = "id" if dl == "Task" else "name"
            tx.run(
                f"UNWIND $rows AS row MATCH (a:{sl} {{{skey}: row.sv, scope: $scope}}) MATCH (b:{dl} {{{dkey}: row.dv, scope: $scope}}) "
                f"MERGE (a)-[r:{rel} {{scope: $scope}}]->(b) SET r.evidence = row.evidence", rows=rows, scope=scope)

    # ------------------------------------------------------------ 질의
    def prerequisite_ids(self, tid: str, evidence_ids: list[str]) -> list[str]:
        """tid 에서 거슬러 올라가 도달 가능한 모든 선행 과제 ID. (Cypher REQUIRES*1..)

        경로의 모든 관계가 보이는 근거를 가질 때만 그 경로를 인정한다 — 인메모리 visit() 과 같은 규칙.
        반환은 집합이며, '먼저 할 것부터' 정렬은 인메모리 쪽이 Task 메타데이터로 한다.
        """
        if self.dead:
            raise RuntimeError("neo4j backend is dead")
        try:
            with self.driver.session() as s:
                rows = s.run(
                    "MATCH path = (t:Task {id: $id, scope: $scope})-[:REQUIRES*1..]->(pre:Task) "
                    "WHERE all(r IN relationships(path) WHERE r.scope = $scope AND r.evidence IN $eids) "
                    "RETURN DISTINCT pre.id AS id", id=tid, eids=evidence_ids, scope=self.scope).value("id")
            return rows
        except Exception as e:
            self.dead = True
            log.warning(json_event("neo4j_query_failed_fallback_memory", error=type(e).__name__))
            raise

    def neighbor_rows(self, key: str, evidence_ids: list[str]) -> list[dict]:
        """한 노드에 닿는 모든 관계(방향 무관). key 는 'T06'·'VPN' 같은 맨 값 — 레이블은 호출부가 붙인다."""
        if self.dead:
            raise RuntimeError("neo4j backend is dead")
        try:
            with self.driver.session() as s:
                result = s.run(
                    "MATCH (n)-[r]-(m) "
                    "WHERE coalesce(n.id, n.name) = $key AND n.scope = $scope AND r.scope = $scope AND r.evidence IN $eids "
                    "RETURN coalesce(startNode(r).id, startNode(r).name) AS src, type(r) AS type, "
                    "       coalesce(endNode(r).id, endNode(r).name) AS dst, r.evidence AS evidence, "
                    "       labels(startNode(r))[0] AS sl, labels(endNode(r))[0] AS dl",
                    key=key, eids=evidence_ids, scope=self.scope)
                return [dict(rec) for rec in result]
        except Exception as e:
            self.dead = True
            log.warning(json_event("neo4j_query_failed_fallback_memory", error=type(e).__name__))
            raise

    def stats(self) -> dict | None:
        try:
            with self.driver.session() as s:
                n = s.run("MATCH (n) WHERE n.scope = $scope RETURN count(n) AS c", scope=self.scope).value("c")[0]
                e = s.run("MATCH ()-[r]->() WHERE r.scope = $scope RETURN count(r) AS c", scope=self.scope).value("c")[0]
            return {"nodes": n, "edges": e}
        except Exception:
            return None

    def close(self) -> None:
        try:
            self.driver.close()
        except Exception:
            pass
