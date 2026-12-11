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
    redis_url: str = field(default_factory=lambda: _env("REDIS_URL"))
    as_url: str = field(default_factory=lambda: _env("AS_URL", "http://127.0.0.1:8021"))      # 인가 서버
    resource_uri: str = field(default_factory=lambda: _env("RESOURCE_URI", "https://buddypick.local/api"))
    # 시연 기준일. 입사일 기준 D+N·연차·수습 종료일이 이 날짜로 계산된다(테스트·평가가 날짜에 흔들리지 않게 고정)
    today: dt.date = field(default_factory=lambda: dt.date.fromisoformat(_env("BUDDY_TODAY", "2027-04-20")))
    # 토큰 버킷 (Day010): 순간 10회까지 허용, 이후 초당 0.5회씩 충전
    bucket_capacity: int = 10
    bucket_refill_per_sec: float = 0.5
    chunk_max_chars: int = 200
    top_k: int = 4
    min_evidence: float = 0.30
    cache_ttl_sec: int = 600          # 같은 질문 답변 캐시 (Day015 TTL 캐시)
    session_ttl_sec: int = 1800       # 대화 기록 보관 시간


settings = Settings()
