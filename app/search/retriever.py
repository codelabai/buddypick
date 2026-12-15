"""하이브리드 검색 + 리랭킹 + 속성 기반 권한 필터. (Day031 Vector+BM25+Graph, Day032 리랭킹, Day033~034 권한)

순서가 핵심이다.
1) 권한 필터(본부·직급·인사팀 정책)를 '가장 먼저' 적용한다. 순위를 매긴 뒤 거르면 점수·개수로 정보가 샐 수 있다.
2) BM25(코드·약어) · 벡터(비슷한 표현) · 그래프(사실 관계) 세 채널 순위를 RRF 로 합친다.
3) 상위 후보만 리랭커로 다시 정렬한다. 리랭커는 비싸므로 후보를 줄인 뒤에 쓴다.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..domain import Principal, find_topics
from ..ingest.index import Chunk, KnowledgeIndex
from .embedding import cosine
from .textutil import bigrams, words

RRF_K = 60


@dataclass
class Hit:
    chunk: Chunk
    bm25_rank: int | None
    vector_rank: int | None
    graph_rank: int | None
    rrf: float
    rerank: float = 0.0

    def to_dict(self) -> dict:
        c = self.chunk
        return {"chunk_id": c.chunk_id, "doc_id": c.doc_id, "title": c.title, "heading": c.heading, "text": c.text,
                "category": c.category, "date": c.date, "kind": c.kind, "meta": c.meta, "restricted": c.restricted,
                "policy": c.policy_label, "bm25_rank": self.bm25_rank, "vector_rank": self.vector_rank, "graph_rank": self.graph_rank,
                "rrf": round(self.rrf, 4), "rerank": round(self.rerank, 3)}


def graph_channel(index: KnowledgeIndex, query: str, allowed: set[int], p: Principal) -> dict[int, int]:
    """질문에 나온 온보딩 과제·주제에서 절차 그래프 관계를 따라가 근거 청크를 순위로 돌려준다.

    관계의 evidence 는 벡터 인덱스와 같은 chunk_id 라 바로 연결된다(공유 ID).
    예) 'VPN 신청' → Task:T06 -REQUIRES→ T04(정보보안 교육) : 체크리스트 행, Topic:VPN -HANDLED_BY→ IT지원팀 : 담당자 행
    """
    if index.graph is None:
        return {}
    pos = {c.chunk_id: i for i, c in enumerate(index.chunks)}
    ranking: dict[int, int] = {}
    for ent in index.graph.find_entities_in(query):
        for e in index.graph.neighbors(ent, p):
            i = pos.get(e.evidence)
            if i is not None and i in allowed and i not in ranking:
                ranking[i] = len(ranking) + 1
    return ranking


def rerank_score(query: str, chunk: Chunk, vec_sim: float) -> float:
    """가벼운 교차 점수 리랭커. 실제 서비스에서는 BGE-Reranker 같은 cross-encoder 로 바꾼다.

    = 0.55 x 질문 핵심어 포함 비율 + 0.20 x 벡터 유사도 + 0.25 x 주제 일치
    주제 일치: 질문의 온보딩 주제(연차·VPN …)가 청크와 같으면 1, 다른 주제 이야기면 0, 주제가 없으면 0.5(중립)
    """
    body = f"{chunk.title} {chunk.heading} {chunk.text}"
    q_words = [w for w in words(query) if len(w) >= 2]
    q_grams, b_grams = set(bigrams(query)), set(bigrams(body))
    word_hit = sum(1 for w in q_words if w in body.lower()) / max(len(q_words), 1)
    gram_hit = len(q_grams & b_grams) / max(len(q_grams), 1)
    coverage = 0.5 * word_hit + 0.5 * gram_hit
    q_top, c_top = set(find_topics(query)), set(chunk.entities)
    topic = 0.5 if not q_top or not c_top else (1.0 if q_top & c_top else 0.0)
    return 0.55 * coverage + 0.20 * max(vec_sim, 0.0) + 0.25 * topic


def vector_channel(index: KnowledgeIndex, qv: list[float], allowed: list[int], candidates: int) -> tuple[dict, dict]:
    """벡터 채널 순위·유사도. PostgreSQL + pgvector 저장소가 살아 있으면 그쪽에서 계산하고 (Day014),
    없거나 질의가 실패하면 인메모리 코사인으로 계산한다. 어느 쪽이든 (순위 사전, 유사도 사전) 을 돌려준다."""
    store = index.vector_store
    if store is not None and not store.dead:
        try:
            id_pos = {c.chunk_id: i for i, c in enumerate(index.chunks)}
            ids = [index.chunks[i].chunk_id for i in allowed]
            rows = store.search(qv, ids, candidates)
            vec_rank = {id_pos[cid]: r for r, (cid, _) in enumerate(rows, 1) if cid in id_pos}
            vec_sim = {id_pos[cid]: sim for cid, sim in rows if cid in id_pos}
            # 벡터 후보 밖인데 BM25·그래프로 올라온 청크의 유사도는 리랭킹 때 필요하면 인메모리로 채운다
            return vec_rank, {"pg": vec_sim, "qv": qv}
        except Exception:
            pass  # 죽은 저장소 — 아래 인메모리로 (store.dead 는 search 안에서 세워진다)
    vs = sorted(((cosine(qv, index.chunks[i].vector), i) for i in allowed), reverse=True)
    vec_rank = {i: r for r, (_, i) in enumerate(vs[:candidates], 1)}
    return vec_rank, {i: s for s, i in vs}


def _sim(similarities: dict, index: KnowledgeIndex, i: int) -> float:
    """pgvector 경로에서는 후보 밖 청크의 유사도가 없을 수 있다 — 그 청크만 인메모리로 계산한다."""
    if "pg" in similarities:
        pg = similarities["pg"]
        if i not in pg:
            pg[i] = cosine(similarities["qv"], index.chunks[i].vector)
        return pg[i]
    return similarities[i]


def search(index: KnowledgeIndex, query: str, p: Principal, k: int = 4, candidates: int = 10,
           use_graph: bool = True, use_rerank: bool = True) -> dict:
    allowed = [i for i, c in enumerate(index.chunks) if c.visible_to(p)]
    if not allowed:
        return {"hits": [], "candidates": [], "allowed": 0, "before_rerank": []}
    qv = index.embedder.embed(query)
    bm = sorted(((index.bm25.score(query, i), i) for i in allowed), reverse=True)
    bm_rank = {i: r for r, (s, i) in enumerate(bm[:candidates], 1) if s > 0}
    vec_rank, vec_sim = vector_channel(index, qv, allowed, candidates)
    g_rank = graph_channel(index, query, set(allowed), p) if use_graph else {}
    g_rank = {i: r for i, r in g_rank.items() if r <= candidates}
    fused: dict[int, float] = {}
    for ranks in (bm_rank, vec_rank, g_rank):
        for i, r in ranks.items():
            fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + r)
    pool = sorted(fused, key=fused.get, reverse=True)[:candidates]
    hits = [Hit(index.chunks[i], bm_rank.get(i), vec_rank.get(i), g_rank.get(i), fused[i]) for i in pool]
    before = [h.chunk.chunk_id for h in hits]
    for h, i in zip(hits, pool):
        h.rerank = rerank_score(query, h.chunk, _sim(vec_sim, index, i))
    if use_rerank:
        hits.sort(key=lambda h: h.rerank, reverse=True)
    return {"hits": hits[:k], "candidates": hits, "before_rerank": before, "allowed": len(allowed)}
