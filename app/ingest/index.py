"""지식 색인: 파일 → Element → 권한 정책 → 마스킹 → 청킹 → 메타데이터 → 임베딩·BM25·절차 그래프. (Day002, Day024~031)

문서 15종을 asyncio.gather + to_thread 로 병렬 파싱한다(파일 I/O 가 서로를 기다리지 않게).

권한(ABAC)은 청크마다 '정책'으로 붙는다.
  청크 정책 = 문서 정책(manifest.acl) + 구역 정책(Markdown 주석 또는 manifest.section_acl)
  구역 정책이 있으면 문서 정책에 '더해서' 둘 다 만족해야 보인다 — 구역 권한이 문서 권한을 넓힐 수는 없다.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path

from ..config import settings
from ..domain import Clause, Principal, allowed, entities_in, parse_policy, policy_text
from ..search.bm25 import BM25
from ..search.embedding import HashEmbedder
from .chunking import recursive
from .masking import mask_pii
from .parsers import parse_file


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    heading: str
    text: str
    category: str
    date: str
    policy: tuple[Clause, ...]
    kind: str = "section"
    meta: dict = field(default_factory=dict)
    entities: list[str] = field(default_factory=list)
    restricted: bool = False  # 문서 정책보다 좁은 구역 정책이 붙은 청크인가
    vector: list[float] = field(default_factory=list, repr=False)

    def visible_to(self, p: Principal) -> bool:
        return allowed(self.policy, p)

    @property
    def policy_label(self) -> str:
        return policy_text(self.policy)


@dataclass
class DocInfo:
    doc_id: str
    title: str
    category: str
    date: str
    path: str
    policy: tuple[Clause, ...]
    format: str = ""
    chunks: int = 0
    restricted_chunks: int = 0
    masked: dict = field(default_factory=dict)
    parse_meta: dict = field(default_factory=dict)   # HWP 버전·레코드 수·읽은 경로(BodyText/PrvText)

    def visible_to(self, p: Principal) -> bool:
        return allowed(self.policy, p)

    def public(self) -> dict:
        return {"doc_id": self.doc_id, "title": self.title, "category": self.category, "date": self.date,
                "path": self.path, "format": self.format, "chunks": self.chunks, "restricted_chunks": self.restricted_chunks,
                "masked": self.masked, "parse_meta": self.parse_meta, "policy": policy_text(self.policy)}


def section_policy(heading: str, section_acl: dict[str, str]) -> str | None:
    for key, spec in section_acl.items():
        if heading.startswith(key) or key in heading:
            return spec
    return None


class KnowledgeIndex:
    def __init__(self, data_dir: Path | None = None, embedder: HashEmbedder | None = None):
        self.data_dir = data_dir or settings.data_dir
        self.embedder = embedder or HashEmbedder()
        self.chunks: list[Chunk] = []
        self.docs: dict[str, DocInfo] = {}
        self.bm25: BM25 | None = None
        self.graph = None  # graph.procedure.ProcedureGraph — build 후 채워진다
        self.vector_store = None   # search.pgstore.PgVectorStore — BUDDY_DATABASE_URL 이 있고 연결됐을 때만

    @property
    def vector_backend(self) -> str:
        return self.vector_store.backend if self.vector_store and not self.vector_store.dead else "memory"

    @property
    def graph_backend(self) -> str:
        b = getattr(self.graph, "backend", None)
        return b.backend if b is not None and not b.dead else "memory"

    async def _load_doc(self, m: dict) -> tuple[DocInfo, list[Chunk]]:
        path = self.data_dir / "raw" / m["path"]
        elements = await asyncio.to_thread(parse_file, path)
        doc_policy = parse_policy(m.get("acl", ""))
        info = DocInfo(m["doc_id"], m["title"], m["category"], m["date"], m["path"], doc_policy, path.suffix[1:].upper())
        if elements and "hwp_version" in elements[0].meta:
            info.parse_meta = {k: elements[0].meta[k] for k in ("hwp_version", "hwp_source", "hwp_records")}
        chunks: list[Chunk] = []
        for e_i, el in enumerate(elements):
            body, counts = mask_pii(el.text)  # 색인 '전'에 가린다: 이후 어떤 단계도 원문을 보지 못한다
            for k, v in counts.items():
                info.masked[k] = info.masked.get(k, 0) + v
            sec = el.acl or section_policy(el.heading, m.get("section_acl", {}))
            policy = doc_policy + parse_policy(sec) if sec else doc_policy
            pieces = [body] if el.kind == "table_row" else recursive(body, settings.chunk_max_chars)
            for c_i, piece in enumerate(pieces):
                ents = entities_in(f"{m['title']} {el.heading} {piece}")
                chunks.append(Chunk(f"{m['doc_id']}#{e_i}.{c_i}", m["doc_id"], m["title"], el.heading, piece,
                                    m["category"], m["date"], policy, el.kind, el.meta, ents, bool(sec)))
                info.restricted_chunks += bool(sec)
        info.chunks = len(chunks)
        return info, chunks

    async def build_async(self) -> "KnowledgeIndex":
        manifest = json.loads((self.data_dir / "manifest.json").read_text(encoding="utf-8"))
        results = await asyncio.gather(*(self._load_doc(m) for m in manifest["documents"]))
        self.docs, self.chunks = {}, []
        for info, chunks in results:
            self.docs[info.doc_id] = info
            self.chunks.extend(chunks)
        for c in self.chunks:
            c.vector = self.embedder.embed(f"{c.title} {c.heading} {c.text}")
        self.bm25 = BM25([f"{c.title} {c.heading} {c.text}" for c in self.chunks])
        from ..graph.procedure import build_graph  # 절차 그래프는 체크리스트·담당자 청크(같은 chunk_id)를 근거로 만든다
        self.graph = build_graph(self.chunks)
        await asyncio.to_thread(self._connect_stores)
        return self

    def _connect_stores(self) -> None:
        """설정된 외부 저장소에 맞춰 넣는다. 실패해도 인메모리로 동작하므로 색인은 항상 완성된다.

        벡터는 PostgreSQL + pgvector (Day014), 절차 그래프는 Neo4j (Day019). 둘 다 파일에서 다시 만든
        파생 데이터라 동기화가 깨져도 원본 색인이 남는다.
        """
        import logging

        log = logging.getLogger("buddypick")
        if settings.database_url:
            from ..search.pgstore import json_event, open_store
            store = open_store(dim=self.embedder.dim)
            if store is not None:
                try:
                    n = store.sync([(c.chunk_id, c.vector) for c in self.chunks])
                    self.vector_store = store
                    log.info(json_event("pg_vector_synced", rows=n))
                except Exception as e:
                    log.warning(json_event("pg_sync_failed", error=type(e).__name__))
                    store.close()
        if settings.neo4j_uri and settings.neo4j_user and settings.neo4j_password:
            from ..graph.neo4jstore import connect, json_event, Neo4jBackend
            driver = connect()
            if driver is not None:
                backend = Neo4jBackend(driver, settings.neo4j_scope)
                try:
                    counts = backend.sync(self.graph)
                    self.graph.backend = backend
                    log.info(json_event("neo4j_graph_synced", **counts))
                except Exception as e:
                    log.warning(json_event("neo4j_sync_failed", error=type(e).__name__))
                    backend.close()

    def build(self) -> "KnowledgeIndex":
        return asyncio.run(self.build_async())

    def visible_docs(self, p: Principal) -> list[DocInfo]:
        return [d for d in self.docs.values() if d.visible_to(p)]

    def by_id(self) -> dict[str, Chunk]:
        return {c.chunk_id: c for c in self.chunks}
