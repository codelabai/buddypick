"""Neo4j 절차 그래프 백엔드. (Day019, Day037~038)

실제 AuraDB·Neo4j 서버는 CI 에 없으므로 드라이버를 흉내 낸 가짜로 연동을 검증한다
(실서버 왕복은 미검증 — docs/00 의 단순화 표 참고). 인메모리 대체 경로는 항상 검증한다.
"""
from app.graph.neo4jstore import Neo4jBackend, connect


# ------------------------------------------------------------------ 가짜 드라이버
class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def value(self, key):
        return [r[key] for r in self._rows]

    def __iter__(self):
        return iter(self._rows)


class FakeSession:
    def __init__(self, driver):
        self.driver = driver

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def run(self, query, **params):
        self.driver.calls.append((query, params))
        return FakeResult(self.driver.responder(query, params))

    def execute_write(self, fn, *args):
        return fn(self, *args)  # tx 역할을 세션이 대신한다(run 이 같은 방법으로 잡힌다)


class FakeDriver:
    def __init__(self, responder=None):
        self.calls = []
        self.responder = responder or (lambda query, params: [])
        self.closed = False

    def session(self):
        return FakeSession(self)

    def close(self):
        self.closed = True


# ------------------------------------------------------------------ 연결 대체
def test_connect_without_settings_returns_none():
    assert connect("", "", "") is None
    assert connect(None, None, None) is None  # settings 도 비어 있다(conftest)


def test_connect_refused_returns_none_not_exception():
    assert connect("bolt://127.0.0.1:1", "neo4j", "x") is None


# ------------------------------------------------------------------ 동기화
def test_sync_writes_schema_and_all_rows(index):
    driver = FakeDriver()
    backend = Neo4jBackend(driver)
    counts = backend.sync(index.graph)
    queries = [q for q, _ in driver.calls]
    # 삭제는 자기 scope 안에서만 — 공유 AuraDB 의 다른 프로젝트 그래프를 지우지 않는다
    assert queries[0].strip() == "MATCH ()-[r]->() WHERE r.scope = $scope DELETE r"
    assert queries[1].strip() == "MATCH (n) WHERE n.scope = $scope DELETE n"
    assert not any("DETACH DELETE" in q for q in queries)
    assert all(p.get("scope") == "buddypick" for _, p in driver.calls)  # 모든 동기화 질의에 scope 매개변수
    task_merge = next((q, p) for q, p in driver.calls if "MERGE (t:Task" in q)
    assert len(task_merge[1]["rows"]) == len(index.graph.tasks)       # 과제 노드 전부
    assert "scope: $scope" in task_merge[0]                           # 노드 MERGE 키에 scope 포함
    rel_rows = sum(len(p["rows"]) for q, p in driver.calls if "MERGE (a)-[r:" in q)
    assert rel_rows == len(index.graph.edges)                         # 관계 전부
    assert counts["tasks"] == len(index.graph.tasks)
    assert counts["edges"] == len(index.graph.edges)
    # 근거 청크 ID 가 관계 속성으로 따라간다 — 이것이 권한 필터의 재료다
    rel_params = [p for q, p in driver.calls if "MERGE (a)-[r:" in q]
    assert all(row["evidence"] for p in rel_params for row in p["rows"])


# ------------------------------------------------------------------ 질의
def test_prerequisite_ids_passes_evidence_filter():
    seen = {}

    def responder(query, params):
        if "REQUIRES*1.." in query:
            seen.update(params)
            return [{"id": "T12"}, {"id": "T07"}, {"id": "T11"}]
        return []

    backend = Neo4jBackend(FakeDriver(responder))
    ids = backend.prerequisite_ids("T14", ["CHECKLIST#13.0", "CHECKLIST#6.0"])
    assert ids == ["T12", "T07", "T11"]
    assert seen["id"] == "T14"
    assert seen["eids"] == ["CHECKLIST#13.0", "CHECKLIST#6.0"]  # 보이는 근거만 경로에 허용
    assert seen["scope"] == "buddypick"                          # 공유 AuraDB 분리 scope 도 매개변수로


def test_graph_prerequisites_match_memory_order(index, P):
    """Neo4j 가 도달 집합을 계산해도 나열 순서는 인메모리 위상 순서와 같아야 한다."""
    g = index.graph
    memory = [t.id for t in g.prerequisites("T14", P["kim"])]
    assert memory, "시연 데이터에서 법인카드는 선행 과제 사슬이 있다"

    # 순서를 뒤섞어 돌려줘도 결과는 메모리 순서대로 정렬된다
    scrambled = list(reversed(memory))

    def responder(query, params):
        return [{"id": t} for t in scrambled] if "REQUIRES*1.." in query else []

    g.backend = Neo4jBackend(FakeDriver(responder))
    try:
        assert [t.id for t in g.prerequisites("T14", P["kim"])] == memory
    finally:
        g.backend = None


def test_graph_prerequisites_fall_back_when_backend_raises(index, P):
    g = index.graph
    memory = [t.id for t in g.prerequisites("T14", P["kim"])]

    def exploding(query, params):
        raise ConnectionError("down")

    backend = Neo4jBackend(FakeDriver(exploding))
    g.backend = backend
    try:
        assert [t.id for t in g.prerequisites("T14", P["kim"])] == memory   # 질의 실패는 메모리로
        assert backend.dead                                                 # 죽은 표시가 남는다
        assert [t.id for t in g.prerequisites("T14", P["kim"])] == memory   # 이후에는 시도조차 않고 메모리로
    finally:
        g.backend = None


def test_neighbors_via_backend_match_memory(index, P):
    g = index.graph
    memory = g.neighbors("Task:T06", P["kim"])
    assert memory, "VPN 과제에는 관계가 있다"

    def responder(query, params):
        if "MATCH (n)-[r]-(m)" in query:
            return [{"sl": e.src.split(":")[0], "src": e.src.split(":")[1], "type": e.type,
                     "dl": e.dst.split(":")[0], "dst": e.dst.split(":")[1], "evidence": e.evidence}
                    for e in memory]
        return []

    g.backend = Neo4jBackend(FakeDriver(responder))
    try:
        via_neo4j = g.neighbors("Task:T06", P["kim"])
        assert [(e.src, e.type, e.dst) for e in via_neo4j] == [(e.src, e.type, e.dst) for e in memory]
    finally:
        g.backend = None


def test_health_reports_memory_backends(client, auth):
    h = client.get("/health").json()
    assert h["vector_store"] == "memory"   # conftest 가 외부 저장소를 끈다
    assert h["graph_store"] == "memory"
    assert h["memory"] == "memory"
