"""도메인 규칙: 사용자 속성(Principal) · 속성 기반 권한(ABAC) · 온보딩 주제 사전.

stockpick-rag·carpick-rag 는 '역할' 하나로 권한을 갈랐다(RBAC). 회사는 그렇게 단순하지 않다.
같은 신입이라도 개발본부와 영업본부가 보는 업무 문서가 다르고, 팀장만 보는 평가 가이드가 있고,
연봉 표는 인사팀만 본다. 그래서 buddypick 은 사용자의 '속성'(본부·부서·직급·고용 상태)으로 판단한다.

  정책 문법   본부=개발본부   부서=플랫폼개발팀   직급>=팀장   고용=정규   인사팀
             ';' 로 이은 조건은 모두 만족해야 한다(AND). 값 목록 'a,b' 는 그중 하나(OR). 빈 정책 = 전 직원.
  속성 출처   인가 서버가 access_token 클레임(division·dept·grade·status·hire_date)으로 넣어 준다.
             리소스 서버는 토큰 서명을 검증한 뒤 이 클레임만 믿는다(사용자가 고칠 수 없다).
  인사팀     온보딩 운영자라 모든 문서를 본다. 단 개인정보는 색인 전에 가려진 상태로만 본다.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

from .config import settings

GRADES = {"사원": 1, "선임": 2, "책임": 3, "팀장": 4, "본부장": 5}
HR_DEPT = "인사팀"


@dataclass(frozen=True)
class Principal:
    username: str
    name: str
    division: str          # 본부
    dept: str              # 부서
    grade: str             # 직급
    status: str            # 고용 상태: 수습 / 정규
    hire_date: str         # YYYY-MM-DD

    @property
    def is_hr(self) -> bool:
        return self.dept == HR_DEPT

    @property
    def hired(self) -> dt.date:
        return dt.date.fromisoformat(self.hire_date)

    def day_n(self, today: dt.date | None = None) -> int:
        """입사일 = D+0."""
        return ((today or settings.today) - self.hired).days

    def attrs(self) -> dict:
        return {"본부": self.division, "부서": self.dept, "직급": self.grade, "고용": self.status}

    def label(self) -> str:
        return f"{self.division} · {self.dept} · {self.grade} · {self.status}"


@dataclass(frozen=True)
class Clause:
    key: str
    op: str          # '=' 또는 '>='
    values: tuple[str, ...]

    def ok(self, p: Principal) -> bool:
        if self.key == HR_DEPT:
            return p.is_hr
        if self.key == "직급" and self.op == ">=":
            return GRADES.get(p.grade, 0) >= GRADES[self.values[0]]
        return p.attrs().get(self.key) in self.values

    def text(self) -> str:
        return self.key if self.key == HR_DEPT else f"{self.key}{self.op}{','.join(self.values)}"


CLAUSE_RE = re.compile(r"^\s*(본부|부서|직급|고용)\s*(>=|=)\s*(.+?)\s*$")


def parse_policy(spec: str | None) -> tuple[Clause, ...]:
    """'본부=개발본부; 직급>=팀장' → (Clause, Clause). 잘못된 정책은 조용히 넘기지 않고 오류를 낸다."""
    out = []
    for part in filter(None, (s.strip() for s in (spec or "").split(";"))):
        if part == HR_DEPT:
            out.append(Clause(HR_DEPT, "=", (HR_DEPT,)))
            continue
        m = CLAUSE_RE.match(part)
        if not m or (m.group(1) == "직급" and m.group(3) not in GRADES):
            raise ValueError(f"권한 정책을 해석할 수 없습니다: {part!r}")
        out.append(Clause(m.group(1), m.group(2), tuple(v.strip() for v in m.group(3).split(","))))
    return tuple(out)


def allowed(policy: tuple[Clause, ...], p: Principal) -> bool:
    return p.is_hr or all(c.ok(p) for c in policy)


def policy_text(policy: tuple[Clause, ...]) -> str:
    return " · ".join(c.text() for c in policy) or "전 직원"


# ---------------------------------------------------------------- 온보딩 주제 사전 (멀티턴 지시어 해소·담당자 연결용)
TOPICS = {
    "연차": ["연차", "휴가", "연가"],
    "경조 휴가": ["경조", "결혼", "출산", "조사"],
    "복지포인트": ["복지포인트", "복지 포인트", "포인트", "복지몰"],
    "건강검진": ["건강검진", "검진"],
    "법인카드": ["법인카드", "법카"],
    "경비": ["경비", "영수증", "출장비", "택시비"],
    "재택근무": ["재택", "원격근무"],
    "유연근무": ["출근 시간", "출근시간", "출근", "퇴근", "유연근무", "코어타임"],
    "급여": ["급여", "월급", "월급날", "급여일", "명세서"],
    "VPN": ["vpn", "브이피엔"],
    "사원증": ["사원증"],
    "보안 교육": ["보안 교육", "보안교육", "보안 서약", "서약서"],
    "수습": ["수습", "정규직 전환", "정규 전환"],
    "온콜": ["온콜", "당번"],
    "동호회": ["동호회"],
    "외부 교육": ["외부 교육", "교육비", "도서"],
    "배포": ["배포"],
    "코드 리뷰": ["코드 리뷰", "pr", "리뷰"],
    "견적": ["견적"],
    "노트북": ["노트북"],
    "비밀번호": ["비밀번호", "패스워드"],
}
# '수습 중에도?' 처럼 주제를 꾸미기만 하는 말. 이 꼴로만 쓰이면 앞 대화의 주제를 이어받는다.
MODIFIER_TOPICS = {"수습"}
MODIFIER_RE = re.compile(r"수습\s*(중에도|중에는|중인데|인데|이어도|이라도|도)")


def find_topics(text: str) -> list[str]:
    """문장에서 온보딩 주제를 찾는다. '경조휴가'처럼 별칭이 겹칠 때('경조' vs '휴가')
    더 긴 별칭으로 잡힌 주제를 우선하고, 길이가 같으면 문장에서 먼저 나온 주제를 우선한다."""
    low = text.lower()
    best: dict[str, tuple[int, int]] = {}  # 주제 -> (가장 긴 별칭 길이, 그 위치)
    for topic, aliases in TOPICS.items():
        for a in [topic.lower(), *aliases]:
            pos = low.find(a)
            if pos < 0:
                continue
            cur = best.get(topic)
            if cur is None or len(a) > cur[0] or (len(a) == cur[0] and pos < cur[1]):
                best[topic] = (len(a), pos)
    return [t for t, _ in sorted(best.items(), key=lambda kv: (-kv[1][0], kv[1][1]))]


# 질문 표현 → 문서 표현. 신입은 회사 문서와 다른 말을 쓴다('급여일' ↔ '급여는 매월 25일에 지급')
SYNONYMS = {"급여일": "급여 지급", "월급날": "급여 지급", "월급": "급여", "경조휴가": "경조 휴가", "법카": "법인카드",
            "출근시간": "출근 시간", "써야": "사용해야", "쓸 수": "사용할 수", "연가": "연차", "와이파이": "무선 네트워크", "노트북 분실": "노트북 분실 신고"}


def expand_query(text: str) -> str:
    """동의어를 문서 표현으로 바꾼 검색용 질문(Day030 쿼리 재작성). 원래 질문은 화면에 그대로 둔다."""
    out = text
    for k, v in SYNONYMS.items():
        if k in out and v not in out:
            out = out.replace(k, v)
    return out


def entities_in(text: str) -> list[str]:
    """청크 메타데이터용 엔티티 태그: 온보딩 주제 (Day029 메타데이터 설계)."""
    return find_topics(text)
