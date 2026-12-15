"""PostgreSQL + pgvector 벡터 저장소. (Day014)

연결 실패 시 인메모리로 자동 대체되는 경로는 항상 검증하고,
실제 Postgres 왕복은 pgserver 가 설치돼 있을 때만 돌린다(Docker 없이 임시 Postgres — cafepick 과 같은 방식).
pgserver 가 없으면 실DB 테스트는 skip 된다: pip install pgserver==0.1.4
"""
import pytest

from app.search.pgstore import connect, open_store
from app.search.retriever import search


def test_connect_without_url_returns_none():
    assert connect("") is None  # URL 자체가 없으면 시도도 하지 않는다


def test_connect_refused_returns_none_not_exception():
    # 아무것도 듣지 않는 포트 — 예외가 아니라 None 으로, 인메모리 대체로 이어진다
    assert connect("postgresql://postgres:x@127.0.0.1:1/buddy") is None
    assert open_store("postgresql://postgres:x@127.0.0.1:1/buddy", dim=8) is None


def test_memory_mode_when_no_database(index):
    # conftest 가 DATABASE_URL 을 비워 두므로 세션 색인은 인메모리 경로다
    assert index.vector_store is None
    assert index.vector_backend == "memory"


@pytest.fixture(scope="session")
def pg_uri(tmp_path_factory):
    pgserver = pytest.importorskip("pgserver", reason="pgserver 없음 — pip install pgserver==0.1.4")
    pgdata = tmp_path_factory.mktemp("pgserver") / "data"
    srv = pgserver.get_server(pgdata, cleanup_mode="delete")
    yield srv.get_uri("postgres")
    srv.cleanup()


@pytest.fixture()
def store(pg_uri):
    s = open_store(pg_uri, dim=768)
    assert s is not None, "임시 Postgres 에 연결해야 한다"
    yield s
    s.close()


def test_sync_and_permission_filtered_search(store):
    rows = [("A", [1.0] + [0.0] * 767), ("B", [0.9, 0.1] + [0.0] * 766), ("C", [0.0, 1.0] + [0.0] * 766)]
    assert store.sync(rows) == 3
    assert store.count() == 3
    hit = store.search([1.0] + [0.0] * 767, ["A", "B", "C"], 10)
    assert [c for c, _ in hit] == ["A", "B", "C"]          # 코사인 유사도 순
    assert hit[0][1] == pytest.approx(1.0, abs=1e-4)       # 자기 자신과의 유사도는 1
    filtered = store.search([1.0] + [0.0] * 767, ["B", "C"], 10)
    assert [c for c, _ in filtered] == ["B", "C"]          # 권한에 없는 A 는 순위에 아예 없다
    assert [c for c, _ in store.search([1.0] + [0.0] * 767, ["A", "B", "C"], 1)] == ["A"]  # limit
    store.sync(rows[:2])                                   # 색인에서 빠진 C 는 저장소에서도 지워진다
    assert store.count() == 2


def test_index_search_matches_memory_mode(pg_uri, index, P):
    """실제 126청크 색인에서 pgvector 경로와 인메모리 경로의 상위 hits 가 같아야 한다."""
    store = open_store(pg_uri, dim=index.embedder.dim)
    store.sync([(c.chunk_id, c.vector) for c in index.chunks])
    index.vector_store = store
    try:
        for q in ("법인카드 받으려면 뭐부터 해야 돼?", "연차는 며칠이야?", "VPN 신청 방법 알려줘", "수습 평가 기준은?"):
            pg_hits = [h.chunk.chunk_id for h in search(index, q, P["kim"])["hits"]]
            store.dead = True                              # 인메모리 경로를 강제한다
            mem_hits = [h.chunk.chunk_id for h in search(index, q, P["kim"])["hits"]]
            store.dead = False
            assert pg_hits == mem_hits, q
    finally:
        index.vector_store = None
        store.close()


def test_dead_store_falls_back_to_memory(index, P):
    """질의 중 저장소가 죽으면(또는 dead 플래그) 그 질문부터 인메모리로 대체되고 예외는 밖으로 나가지 않는다."""

    class BrokenStore:
        dead = False
        backend = "postgres"

        def search(self, qv, ids, limit):
            raise ConnectionError("down")

    index.vector_store = BrokenStore()
    try:
        r = search(index, "연차는 며칠이야?", P["kim"])
        assert len(r["hits"]) > 0  # 인메모리로 계산되어 답은 나온다
    finally:
        index.vector_store = None


def test_auto_wiring_with_database_url(pg_uri, index):
    """BUDDY_DATABASE_URL(DATABASE_URL)이 설정된 상태에서 색인을 만들면 자동으로 postgres 백엔드가 된다."""
    from app.config import settings
    object.__setattr__(settings, "database_url", pg_uri)   # frozen dataclass — 테스트에서만 우회
    try:
        index.vector_store = None
        index._connect_stores()
        assert index.vector_backend == "postgres"
        assert index.vector_store.count() == len(index.chunks)
    finally:
        object.__setattr__(settings, "database_url", "")
        if index.vector_store is not None:
            index.vector_store.close()
        index.vector_store = None


def test_auto_wiring_failure_keeps_memory(index):
    """URL 은 있는데 연결할 수 없으면 색인은 완성되고 백엔드는 memory 로 남는다."""
    from app.config import settings
    object.__setattr__(settings, "database_url", "postgresql://postgres:x@127.0.0.1:1/buddy")
    try:
        index._connect_stores()
        assert index.vector_backend == "memory"
        assert index.vector_store is None
    finally:
        object.__setattr__(settings, "database_url", "")


def test_search_reconnects_after_server_drops_connection(store, pg_uri):
    """Neon 이 유휴 컴퓨트를 멈추며 연결을 끊어도 한 번 다시 접속해 pgvector 검색을 이어 간다(영구 메모리 강등 방지)."""
    import psycopg
    store.sync([("A", [1.0] + [0.0] * 767), ("B", [0.0, 1.0] + [0.0] * 766)])
    with psycopg.connect(pg_uri, autocommit=True) as c:
        c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE pid <> pg_backend_pid() AND datname = current_database()")
    assert [cid for cid, _ in store.search([1.0] + [0.0] * 767, ["A", "B"], 10)] == ["A", "B"]
    assert store.dead is False
