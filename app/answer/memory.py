"""대화 상태와 TTL 캐시. (Day015 Redis — 대화 세션·TTL 캐시)

REDIS_URL 이 있고 연결되면 Redis 를, 아니면 같은 인터페이스의 메모리 구현을 쓴다.
- 대화 기록: 사용자별 최근 20턴, 마지막 대화 후 30분(session_ttl)이 지나면 만료
- 답변 캐시: (사용자, 질문) 이 같으면 10분(cache_ttl) 동안 검색·생성을 건너뛴다.
  역할이 아니라 사용자를 키에 넣는 이유: buddypick 은 권한이 속성(본부·직급)으로 갈리고, 연차·마감일처럼
  사람마다 답이 다른 개인화 답변이 있어서 같은 '역할'끼리도 캐시를 나눠 쓰면 안 되기 때문이다.
- 온보딩 체크리스트: 사용자별 완료한 과제ID 집합 (화면에서 체크하면 저장)
"""
from __future__ import annotations

import hashlib
import json
import time

from ..config import settings
from ..domain import MODIFIER_RE, MODIFIER_TOPICS, find_topics
from ..search.textutil import words

REFERENCE_WORDS = ("그거", "그건", "그것", "이거", "이건", "거기", "그럼", "그러면", "그때", "그 제도", "그 신청")
MAX_TURNS = 20


def _connect(url: str):
    if not url:
        return None
    try:
        import redis
        client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2)
        client.ping()  # 연결이 안 되면 메모리로 폴백 — URL 만 있고 Redis 가 죽어 있어도 멈추지 않는다
        return client
    except Exception:
        return None


class ConversationStore:
    def __init__(self, redis_url: str | None = None, ttl: int | None = None, clock=time.time):
        self._r = _connect(settings.redis_url if redis_url is None else redis_url)
        self._mem: dict[str, list[dict]] = {}
        self.ttl = ttl or settings.session_ttl_sec
        self.clock = clock

    @property
    def backend(self) -> str:
        return "redis" if self._r else "memory"

    def add(self, user: str, turn: dict) -> None:
        turn = {**turn, "ts": self.clock()}
        if self._r:
            key = f"buddypick:hist:{user}"
            self._r.rpush(key, json.dumps(turn, ensure_ascii=False))
            self._r.ltrim(key, -MAX_TURNS, -1)
            self._r.expire(key, self.ttl)
            return
        turns = [t for t in self._mem.get(user, []) if self.clock() - t["ts"] < self.ttl]
        self._mem[user] = (turns + [turn])[-MAX_TURNS:]

    def get(self, user: str) -> list[dict]:
        if self._r:
            return [json.loads(x) for x in self._r.lrange(f"buddypick:hist:{user}", 0, -1)]
        turns = self._mem.get(user, [])
        if turns and self.clock() - turns[-1]["ts"] >= self.ttl:  # 세션 만료
            self._mem.pop(user, None)
            return []
        return list(turns)

    def clear(self, user: str) -> None:
        if self._r:
            self._r.delete(f"buddypick:hist:{user}")
        self._mem.pop(user, None)

    def all_activity(self) -> list[dict]:
        """품질감사용: 사용자별 대화 활동 요약 (audit:read scope 가 있어야 호출된다)."""
        if self._r:
            data = {k.rsplit(":", 1)[-1]: [json.loads(x) for x in self._r.lrange(k, 0, -1)]
                    for k in self._r.scan_iter("buddypick:hist:*")}
        else:
            data = self._mem
        return [{"user": u, "turns": len(ts), "refused": sum(t.get("refused", False) for t in ts),
                 "recent_questions": [t["question"] for t in ts[-5:]], "last_active": max(t["ts"] for t in ts)}
                for u, ts in sorted(data.items()) if ts]


class AnswerCache:
    def __init__(self, redis_url: str | None = None, ttl: int | None = None, clock=time.time):
        self._r = _connect(settings.redis_url if redis_url is None else redis_url)
        self._mem: dict[str, tuple[float, dict]] = {}
        self.ttl = ttl or settings.cache_ttl_sec
        self.clock = clock
        self.hits = self.misses = 0

    @staticmethod
    def key(user: str, question: str) -> str:
        norm = " ".join(question.split()).lower()
        return "buddypick:ans:" + hashlib.sha256(f"{user}|{norm}".encode()).hexdigest()[:24]

    def get(self, user: str, question: str) -> dict | None:
        k = self.key(user, question)
        if self._r:
            raw = self._r.get(k)
            val = json.loads(raw) if raw else None
        else:
            item = self._mem.get(k)
            val = item[1] if item and self.clock() - item[0] < self.ttl else None
        self.hits += val is not None
        self.misses += val is None
        return val

    def put(self, user: str, question: str, value: dict) -> None:
        k = self.key(user, question)
        if self._r:
            self._r.setex(k, self.ttl, json.dumps(value, ensure_ascii=False))
        else:
            self._mem[k] = (self.clock(), value)

    def stats(self) -> dict:
        total = self.hits + self.misses
        return {"hits": self.hits, "misses": self.misses, "hit_rate": round(self.hits / total, 3) if total else 0.0}


# 시연 계정의 시작 상태(김모란 입사 49일째·이오리 78일째에 이미 끝낸 과제)
SEED_DONE = {"kim.new": {"T01", "T02", "T03", "T04", "T05", "T06", "T07"},
             "lee.sales": {"T01", "T02", "T03", "T04", "T05", "T06", "T07", "T09"}}


class ChecklistStore:
    """사용자별 완료 과제. Redis 가 있으면 SET, 없으면 메모리."""

    def __init__(self, redis_url: str | None = None):
        self._r = _connect(settings.redis_url if redis_url is None else redis_url)
        self._mem: dict[str, set[str]] = {u: set(v) for u, v in SEED_DONE.items()}
        if self._r:
            for u, v in SEED_DONE.items():
                if not self._r.exists(f"buddypick:done:{u}"):
                    self._r.sadd(f"buddypick:done:{u}", *v)

    def get(self, user: str) -> set[str]:
        if self._r:
            return set(self._r.smembers(f"buddypick:done:{user}"))
        return set(self._mem.get(user, set()))

    def set(self, user: str, task: str, done: bool) -> set[str]:
        if self._r:
            (self._r.sadd if done else self._r.srem)(f"buddypick:done:{user}", task)
        else:
            cur = self._mem.setdefault(user, set())
            cur.add(task) if done else cur.discard(task)
        return self.get(user)


# 주제어 없이 이런 말로만 된 짧은 질문은 앞 대화의 후속 질문이다('언제까지야?', '얼마나 돼?', '신청은 어떻게 해?')
FOLLOW_PREFIX = ("언제", "얼마", "며칠", "몇", "어디", "어떻게", "누구", "신청", "방법", "기간", "다", "나", "저", "해", "돼",
                 "되", "받", "써", "쓸", "가능", "할", "그", "이", "있", "없", "마감", "끝", "시작", "중", "도", "수")


def rewrite_query(question: str, history: list[dict]) -> str:
    """온보딩 대화는 주제를 이어 가며 묻는다. 앞 대화의 주제를 채워 질문을 완성한다.

    - '그거 언제까지 써야 돼?'          → '복지포인트 그거 언제까지 써야 돼?'  (지시어)
    - '수습 중에도 다 받아?'            → '복지포인트 수습 중에도 다 받아?'    (주제를 꾸미기만 하는 말)
    - '언제까지야?'                     → '건강검진 언제까지야?'               (짧은 생략형 질문)
    질문에 자기 내용어('팀장이 야근 시키는데…')나 새 주제가 있으면 바꾸지 않는다.
    """
    modifier = bool(MODIFIER_RE.search(question))
    if [t for t in find_topics(question) if not (modifier and t in MODIFIER_TOPICS)]:
        return question
    refs = tuple(r.replace(" ", "") for r in REFERENCE_WORDS)
    content = [w for w in words(question)
               if not w.startswith(FOLLOW_PREFIX) and not w.startswith(refs) and not (modifier and w.startswith("수습"))]
    if content:
        return question
    for turn in reversed(history):
        prev = [t for t in find_topics(turn.get("rewritten") or turn.get("question", "")) if t not in MODIFIER_TOPICS]
        if prev:
            return f"{prev[0]} {question}"
    return question


def context_topic(question: str) -> str | None:
    topics = [t for t in find_topics(question) if t not in MODIFIER_TOPICS] or find_topics(question)
    return topics[0] if topics else None
