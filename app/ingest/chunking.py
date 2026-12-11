"""청킹 전략 4종. (Day028 fixed · recursive · semantic · parent-child)

운영 색인은 recursive(구역 경계를 지키는 문장 단위 분할)를 쓴다. 나머지 셋은
eval/compare.py 의 비교 리포트에서 같은 질문으로 성능을 재기 위해 함께 둔다.

- fixed      : 글자 수로만 자른다. 문장·숫자가 중간에서 잘리는 문제를 보여 주는 대조군
- recursive  : 문단 → 문장 → 공백 순으로 큰 구분자부터 시도해 max_chars 이하로 맞춘다
- semantic   : 이웃 문장의 임베딩 유사도가 떨어지는 곳(주제가 바뀌는 곳)에서 자른다
- parent_child: 검색은 작은 child 로 정확히, 답변 생성에는 child 가 속한 parent 를 넘긴다
"""
from __future__ import annotations

import re
from typing import Callable

SENT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_RE.split(text) if s and s.strip()]


def fixed(text: str, size: int = 200, overlap: int = 30) -> list[str]:
    if overlap >= size:
        raise ValueError("overlap 은 size 보다 작아야 합니다")
    flat = " ".join(text.split())
    step = size - overlap
    return [flat[i:i + size] for i in range(0, max(len(flat) - overlap, 1), step)]


def recursive(text: str, max_chars: int = 200) -> list[str]:
    """문장을 모아 max_chars 를 넘기 직전에 끊는다. 한 문장이 너무 길면 공백에서 한 번 더 나눈다."""
    chunks, cur = [], ""
    for s in split_sentences(text):
        pieces = [s] if len(s) <= max_chars else _split_long(s, max_chars)
        for piece in pieces:
            if cur and len(cur) + len(piece) + 1 > max_chars:
                chunks.append(cur)
                cur = piece
            else:
                cur = f"{cur} {piece}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def _split_long(s: str, max_chars: int) -> list[str]:
    out, cur = [], ""
    for w in s.split(" "):
        if cur and len(cur) + len(w) + 1 > max_chars:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return out + ([cur] if cur else [])


def semantic(text: str, embed: Callable[[str], list[float]], threshold: float = 0.12) -> list[str]:
    sents = split_sentences(text)
    if not sents:
        return []
    groups = [[sents[0]]]
    for prev, cur in zip(sents, sents[1:]):
        sim = sum(a * b for a, b in zip(embed(prev), embed(cur)))
        (groups.append([cur]) if sim < threshold else groups[-1].append(cur))
    return [" ".join(g) for g in groups]


def parent_child(text: str, parent_chars: int = 400, child_chars: int = 90) -> list[tuple[str, list[str]]]:
    """[(parent, [child, ...]), ...]"""
    return [(p, recursive(p, child_chars)) for p in recursive(text, parent_chars)]
