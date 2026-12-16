"""환경 설정. (Day006 프로젝트 구조, Day007 설정 주입)

값이 없으면 모두 모의(mock)·메모리 모드로 동작한다. 키·URL 을 넣으면 실제 서비스로 바뀐다.
"""
from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


@dataclass(frozen=True)
class Settings:
    data_dir: Path = ROOT / "data"
    gemini_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    openai_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    gemini_model: str = field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    openai_model: str = field(default_factory=lambda: _env("OPENAI_MODEL", "gpt-4o-mini"))
    redis_url: str = field(default_factory=lambda: _env("REDIS_URL"))
    # PostgreSQL + pgvector 벡터 저장소 (Day014). BUDDY_DATABASE_URL 이 우선, 없으면 플랫폼 표준 DATABASE_URL.
    # 비어 있거나 연결할 수 없으면 인메모리 벡터 검색으로 자동 대체한다(색인은 파생 데이터라 다시 만들 수 있음).
    database_url: str = field(default_factory=lambda: _env("BUDDY_DATABASE_URL") or _env("DATABASE_URL"))
    # Neo4j 절차 그래프 (Day019). 세 값이 모두 있을 때만 AuraDB 등 실제 Neo4j 에 동기화·질의한다.
    neo4j_uri: str = field(default_factory=lambda: _env("NEO4J_URI"))
    neo4j_user: str = field(default_factory=lambda: _env("NEO4J_USERNAME") or _env("NEO4J_USER"))  # Aura 자격 증명 파일은 NEO4J_USERNAME
    neo4j_password: str = field(default_factory=lambda: _env("NEO4J_PASSWORD"))
    # 공유 AuraDB 에서 이 프로젝트 그래프를 가리는 scope (무료 인스턴스는 DB 가 하나라 프로젝트별로 나눠 쓴다)
    neo4j_scope: str = field(default_factory=lambda: _env("NEO4J_SCOPE", "buddypick"))
    as_url: str = field(default_factory=lambda: _env("AS_URL", "http://127.0.0.1:8021"))      # 인가 서버
    resource_uri: str = field(default_factory=lambda: _env("RESOURCE_URI", "https://buddypick.local/api"))
    # 오늘 날짜. 화면·API 는 실제 오늘을 쓰고, 테스트·평가는 BUDDY_TODAY=2027-04-20 으로 고정해 결과가 날짜에 흔들리지 않게 한다
    today: dt.date = field(default_factory=lambda: dt.date.fromisoformat(_env("BUDDY_TODAY")) if _env("BUDDY_TODAY")
                           else dt.date.today())
    # 로그인 보호(Day010 제한 · Day016 step-up) — 연속 실패가 이만큼이면 그 아이디를 잠근다. 시연 비밀번호는 환경 변수로 바꾼다.
    login_max_fails: int = field(default_factory=lambda: int(_env("LOGIN_MAX_FAILS", "5")))
    login_lock_sec: int = field(default_factory=lambda: int(_env("LOGIN_LOCK_SEC", "300")))
    demo_password: str = field(default_factory=lambda: _env("DEMO_PASSWORD", "demo1234"))
    state_dir: Path = field(default_factory=lambda: Path(_env("STATE_DIR") or ROOT / "data" / "state"))  # 로그인 감사 기록(git 무시)
    # 토큰 버킷 (Day010): 순간 10회까지 허용, 이후 초당 0.5회씩 충전
    bucket_capacity: int = 10
    bucket_refill_per_sec: float = 0.5
    chunk_max_chars: int = 200
    top_k: int = 4
    min_evidence: float = 0.30
    cache_ttl_sec: int = 600          # 같은 질문 답변 캐시 (Day015 TTL 캐시)
    session_ttl_sec: int = 1800       # 대화 기록 보관 시간


settings = Settings()
