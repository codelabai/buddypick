"""PostgreSQL + pgvector 벡터 저장소. (Day014 PostgreSQL + pgvector)

BUDDY_DATABASE_URL(또는 DATABASE_URL)이 있고 연결되면 벡터 채널의 유사도 계산을 Postgres 에 맡긴다.
비어 있거나 연결·질의가 실패하면 인메모리 벡터 검색으로 자동 대체한다.

왜 cafepick 의 원장과 다르게 '조용한 대체'를 허용하는가:
  여기 저장하는 것은 파일에서 다시 만들 수 있는 파생 데이터(임베딩)뿐이다. 두 저장소에 갈라져
  기록되는 원장이 아니라, 어느 쪽으로 검색해도 같은 벡터·같은 코사인 기준이라 결과가 같아야 한다.
  그래서 장애 때 인메모리로 내려가도 정답이 달라지지 않는다(느려질 뿐).

벡터 값은 `[0.1,…]` 문자열을 `::vector` 로 캐스팅해 넣는다 — 클라이언트 어댑터(pgvector-python)를 쓰지 않아도
항상 같은 경로로 동작하고 읽어 올 일이 없는 컬럼이라 의존을 하나 줄인다.

테이블은 청크 ID 와 벡터뿐이다. 권한 정책·본문은 어차피 인메모리 색인이 들고 있고,
권한 필터는 검색 때 '보이는 청크 ID 목록'을 SQL 조건으로 넘기는 방식이라 저장소에 권한 정보를 둘 필요가 없다.
"""
from __future__ import annotations

import json
import logging

from ..config import settings

log = logging.getLogger("buddypick")

TABLE = "buddy_chunks"


def json_event(event: str, **kw) -> str:
    return json.dumps({"event": event, **kw}, ensure_ascii=False)


def connect(database_url: str | None = None):
    """연결되면 psycopg Connection, 아니면 None. URL 이 없거나 2초 안에 닿지 않으면 None."""
    url = settings.database_url if database_url is None else database_url
    if not url:
        return None
    try:
        import psycopg
        conn = psycopg.connect(url, connect_timeout=2, autocommit=True)   # 자동 커밋이 아니면 SELECT 1 이 연 트랜잭션 안에서 transaction() 이 세이브포인트가 돼 싱크가 커밋되지 않는다
        conn.execute("SELECT 1")
        return conn
    except Exception as e:
        log.warning(json_event("pg_connect_failed", error=type(e).__name__))
        return None


def open_store(database_url: str | None = None, dim: int = 768) -> "PgVectorStore | None":
    """연결·확장·스키마·pgvector 어댑터 등록까지 끝난 저장소. 하나라도 실패하면 None."""
    conn = connect(database_url)
    if conn is None:
        return None
    try:
        store = PgVectorStore(conn, dim, database_url)
        store.ensure_schema()
        return store
    except Exception as e:
        log.warning(json_event("pg_setup_failed", error=type(e).__name__))
        try:
            conn.close()
        except Exception:
            pass
        return None


class PgVectorStore:
    """청크 임베딩을 pgvector 에 두고 코사인 거리로 검색한다.

    질의가 실패했는데 연결이 끊긴 것이면(Neon 은 유휴 시 컴퓨트를 멈추며 연결을 끊는다) 한 번 다시 접속해 재시도한다.
    재접속도 실패하거나 끊김이 아닌 오류면 dead 플래그를 세우고 이후에는 쓰지 않는다 — 죽은 연결로
    매 질문마다 2초씩 기다리는 것보다 인메모리로 내려가는 편이 낫다. 그다음 재접속은 서버 재시작 때.
    """

    def __init__(self, conn, dim: int, database_url: str | None = None):
        self.conn = conn
        self.dim = dim
        self.database_url = database_url
        self.dead = False

    @property
    def backend(self) -> str:
        return "postgres"

    def ensure_schema(self) -> None:
        with self.conn.transaction():
            self.conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            self.conn.execute(
                f"CREATE TABLE IF NOT EXISTS {TABLE} (chunk_id TEXT PRIMARY KEY, embedding vector({self.dim}) NOT NULL)")

    def sync(self, rows: list[tuple[str, list[float]]]) -> int:
        """색인의 (chunk_id, vector) 전체를 그대로 맞춘다. 반환값은 저장된 건수.

        내용은 색인할 때마다 같으므로 upsert + 빠진 행 삭제면 충분하다. 여러 인스턴스가 같은
        데이터베이스를 써도 같은 내용을 쓰므로 어느 쪽이 마지막에 써도 결과가 같다.
        """
        with self.conn.transaction():
            ids = [cid for cid, _ in rows]
            self.conn.execute(f"DELETE FROM {TABLE} WHERE chunk_id <> ALL(%s)", (ids,))
            with self.conn.cursor() as cur:
                for cid, vec in rows:
                    cur.execute(
                        f"INSERT INTO {TABLE} (chunk_id, embedding) VALUES (%s, %s::vector) "
                        f"ON CONFLICT (chunk_id) DO UPDATE SET embedding = EXCLUDED.embedding",
                        (cid, self._lit(vec)))
        return len(rows)

    def count(self) -> int:
        return self.conn.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]

    def search(self, query_vec: list[float], allowed_ids: list[str], limit: int) -> list[tuple[str, float]]:
        """보이는 청크(allowed_ids) 안에서 코사인 유사도 내림차순 (chunk_id, similarity) 목록.

        권한 필터를 SQL 조건으로 먼저 걸고 그 안에서만 순위를 매긴다 — 걸러지지 않은 청크의
        존재가 순위·개수로 새지 않게 하는 인메모리 경로와 같은 규칙이다.
        동률은 chunk_id 순으로 정해 항상 같은 순서가 나오게 한다.
        """
        if self.dead:
            raise RuntimeError("pgvector store is dead")
        if not allowed_ids:
            return []
        def go():
            return self.conn.execute(
                f"SELECT chunk_id, 1 - (embedding <=> %s::vector) AS sim FROM {TABLE} WHERE chunk_id = ANY(%s) "
                f"ORDER BY embedding <=> %s::vector, chunk_id LIMIT %s",
                (self._lit(query_vec), allowed_ids, self._lit(query_vec), limit)).fetchall()
        try:
            try:
                rows = go()
            except Exception:
                if not self.conn.closed:
                    raise
                conn = connect(self.database_url)
                if conn is None:
                    raise
                self.conn = conn
                log.info(json_event("pg_reconnected"))
                rows = go()
            return [(r[0], float(r[1])) for r in rows]
        except Exception as e:
            self.dead = True
            log.warning(json_event("pg_query_failed_fallback_memory", error=type(e).__name__))
            raise

    @staticmethod
    def _lit(vec: list[float]) -> str:
        return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass
