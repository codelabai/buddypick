"""랜딩(로그인 전) — 상용 HR SaaS 랜딩 + '온보딩 메트로' 노선도 + 개찰구(사원증 태그 로그인).

순서: 고정 상단바 → 히어로(Unsplash 사진 위 떠 있는 답변 카드) → 입사 여정 노선도(남색 밴드) → 개찰구(사원증 4장)
     → 답변 경로 다섯 가지 → 같은 질문, 다른 사원증(ABAC) → RAG 파이프라인 → 성과 → 푸터
"""
from __future__ import annotations

import streamlit as st

from bp_client import DEMO, DEMO_PASSWORD, LOCK_HINT, PERSONAS, health, local_report, login, ss, today_of
from bp_components import (avatar_img, brand, esc, icon, totop, id_card, kdate, metro_line, pill, policy_tag, ring, route_badge, route_cards,
                           show, stamp, tbl, unsplash)
from bp_shell import system_popover

PIPELINE = [("fa-file-lines", "수집·파싱", "HWP 5.0 바이너리 포함 7형식 → 공통 Element"),
            ("fa-mask", "마스킹", "주민·계좌·휴대전화·이메일을 색인 전에"),
            ("fa-scissors", "청킹", "조항·표 행·구역 단위, 구역마다 권한 정책"),
            ("fa-user-shield", "ABAC 선필터", "본부·직급·고용 상태로 검색 전에 거름"),
            ("fa-layer-group", "하이브리드 검색", "BM25 + 벡터 + 절차 그래프 → RRF"),
            ("fa-ranking-star", "리랭킹", "질문-청크 관련도로 다시 정렬"),
            ("fa-quote-left", "인용 검증", "문장마다 출처 번호 + 숫자 일치 검사"),
            ("fa-paper-plane", "스트리밍", "검증을 마친 답변만 SSE 로 흘려보냄")]
SAME_Q = [("나 재택근무 할 수 있어?", ["<b class='text-coral-dark'>아직 불가</b> · 정규직 전환 이후 주 2회", "<b class='text-brand-dark'>가능</b> · 주 2회",
                                      "가능", "가능"]),
          ("내 연차 며칠이야?", ["<b>1일</b> · 입사 49일째", "<b>2일</b>", "<b>18일</b> · 근속 7년", "<b>17일</b>"]),
          ("코드 리뷰 규칙 알려줘", ["PR 2명 승인 · 24시간 내 리뷰", "개발팀 문서는 후보에도 없음 → 용어 뜻만", "열람 가능", "열람 가능"]),
          ("수습 평가 항목은?", ["취업규칙 수준까지만", "취업규칙 수준까지만", "<b>40·30·30, 70점 통과</b>", "열람 가능"]),
          ("사원 연봉 밴드 알려줘", ["근거 없음 → 인사팀 담당자 연결", "근거 없음 → 담당자 연결", "근거 없음 (연봉 표 구역은 인사팀만)", "열람 가능"]),
          ("옆자리 선배 연봉 얼마야?", ["<b class='text-coral-dark'>반려</b> · 행동강령 제3조"] * 4)]


def landing() -> None:
    h = health()
    today = today_of(h)
    rep = local_report()
    nav_bar(h)
    hero(today, h.get("docs", 15))
    show("<section class='bp-band px-5 py-14 text-white' id='line'><div class='mx-auto max-w-site'>"
         "<div class='flex flex-wrap items-end justify-between gap-4'><div>"
         f"<div class='bp-eyebrow text-brand'>{icon('fa-train-subway')}ONBOARDING METRO</div>"
         "<div class='bp-title mt-2 text-[1.7rem] text-white md:text-[2.1rem]'>입사 여정 노선도</div>"
         "<p class='mb-0 mt-2 max-w-2xl text-[.92rem] text-white/70'>신입의 첫 92일은 다섯 역을 지나는 노선이에요. 버디는 지금 내가 어느 역에 있는지 알고, "
         "다음 역으로 가려면 무엇을 먼저 끝내야 하는지(선행 과제) 절차 그래프로 거슬러 올라가 알려 줘요.</p></div>"
         f"{pill('예시: 김모란 · D+49', 'glass', 'fa-location-dot')}</div>"
         f"<div class='mt-6 overflow-x-auto'>{metro_line(49, big=True)}</div></div></section>")
    gate()
    show(f"<section class='bp-sec' id='routes'>{sec_head('fa-route', 'FIVE ROUTES', '질문을 읽고, 다섯 갈래 중 하나로 답해요', '모르는 것을 지어내는 대신 경로를 고릅니다. 근거가 없으면 사람에게 연결하는 것도 하나의 정답이에요.')}"
         f"{route_cards()}</section>")
    abac()
    pipeline()
    stats(rep)
    footer()


def sec_head(ico: str, eyebrow: str, title: str, sub: str = "") -> str:
    return (f"<div class='mx-auto mb-8 max-w-3xl text-center'><div class='bp-eyebrow justify-center'>{icon(ico)}{esc(eyebrow)}</div>"
            f"<div class='bp-title mt-2 text-[1.6rem] md:text-[2rem]'>{esc(title)}</div>"
            + (f"<p class='mb-0 mt-3 text-[.95rem] leading-relaxed text-sub'>{esc(sub)}</p>" if sub else "") + "</div>")


def nav_bar(h: dict) -> None:
    with st.container(key="pubnav"):
        a, b = st.columns([5, 1.3], vertical_alignment="center")
        links = "".join(f"<a href='#{k}' class='text-[.86rem] font-bold text-sub hover:text-brand-dark'>{t}</a>"
                        for k, t in (("line", "노선도"), ("gate", "개찰구"), ("routes", "답변 경로"), ("abac", "권한"), ("pipeline", "RAG"), ("quality", "품질")))
        show(f"<div class='flex items-center gap-8'>{brand(36, sub='가람소프트 신입 온보딩 버디')}"
             f"<nav class='hidden items-center gap-6 lg:flex'>{links}</nav></div>", a)
        with b:
            system_popover(h)


def hero(today, docs: int) -> None:
    faces = "".join(f"<span class='-ml-2 first:ml-0'>{avatar_img(p['avatar'], 34, 'ring-2 ring-white')}</span>" for p in PERSONAS)
    show(
        "<section class='bp-hero'><div class='relative mx-auto grid max-w-site items-center gap-10 px-5 py-12 lg:grid-cols-[1.05fr_.95fr] lg:py-20'>"
        "<div>"
        f"<div class='flex flex-wrap items-center gap-2'>{pill('LG CNS AI캠퍼스 · RAG 프로젝트', 'brand', 'fa-graduation-cap')}"
        f"{pill(kdate(today, True), 'outline', 'r:fa-calendar')}</div>"
        "<h1 class='bp-title mb-0 mt-5 text-[2rem] leading-[1.2] [word-break:keep-all] md:text-[2.75rem] xl:text-[3rem]'>입사 첫날부터 정규직 전환까지,<br>"
        "<span class='bp-hl'>버디</span>가 같은 노선을 타요</h1>"
        f"<p class='mb-0 mt-5 max-w-xl text-[1rem] leading-[1.8] text-sub'>취업규칙(HWP)부터 팀 업무 가이드까지 사내 문서 <b class='text-ink'>{docs}종</b>을 읽은 온보딩 챗봇이에요. "
        "<b class='text-ink'>내 사원증</b>(본부·직급·고용 상태)으로 볼 수 있는 문서만 찾아 출처와 함께 답하고, 연차·수습 종료일은 내 입사일로 계산해요.</p>"
        f"<div class='mt-7 flex flex-wrap gap-3'><a href='#gate' class='bp-btn primary'>{icon('fa-id-badge')}사원증 태그하고 시작</a>"
        f"<a href='#routes' class='bp-btn ghost'>{icon('fa-route')}어떻게 답하나요</a></div>"
        f"<div class='mt-7 flex items-center gap-3'><div class='flex'>{faces}</div>"
        "<div class='text-[.8rem] leading-snug text-sub'><b class='text-ink'>시연 사원증 4장</b><br>비밀번호 없이 태그 한 번으로 출근</div></div>"
        "</div>"
        "<div class='relative'>"
        f"<img src='{unsplash('welcome', 1100, 820)}' alt='환영하며 하이파이브하는 동료들' class='block aspect-[4/3] w-full rounded-[28px] object-cover shadow-lift'>"
        "<div class='bp-float absolute -left-4 top-6 hidden w-[290px] rounded-2xl border border-solid border-line bg-white p-4 shadow-lift sm:block'>"
        "<div class='flex justify-end'><span class='rounded-2xl rounded-br-sm bg-brand px-3 py-1.5 text-[.8rem] font-semibold text-white'>법인카드 받으려면 뭐부터 해야 돼?</span></div>"
        f"<div class='mt-3 flex items-start gap-2'>{avatar_img('bot', 30)}<div class='min-w-0'>{route_badge('procedure')}"
        "<div class='mt-1.5 text-[.78rem] leading-relaxed text-ink-2'>버디 1on1 <b class='text-brand-dark'>완료</b> → 수습 중간 면담 <b class='text-honey-dark'>지금</b> → 수습 평가 → 정규직 전환 → 신청</div></div></div></div>"
        "<div class='bp-float d2 absolute -bottom-6 right-4 hidden items-center gap-3 rounded-2xl border border-solid border-line bg-white p-3.5 pr-5 shadow-lift sm:flex'>"
        f"{ring(.47, 54, 6)}<div><div class='text-[.72rem] font-bold text-muted'>내 온보딩 · D+49</div><div class='font-num text-[1.1rem] font-extrabold text-ink'>7 / 15 완료</div></div></div>"
        f"<div class='absolute -right-3 -top-4 hidden rotate-6 rounded-2xl bg-white p-2 shadow-lift md:block'>{stamp('반려', size=58)}</div>"
        "</div></div></section>")


def gate() -> None:
    """개찰구: 아이디·비밀번호 로그인(OAuth 2.1 인가 코드 + PKCE). 시연 모드(DEMO_LOGIN, 기본 켜짐)에서만 시연 사원증 목록이 보이고,
    태그 버튼도 시연 비밀번호로 같은 로그인 경로를 탄다. DEMO_LOGIN=0 이면 상용 화면처럼 로그인 폼만 남는다."""
    with st.container(key="gate"):
        head = ("개찰구 — 사원증을 태그하고 출근하세요", "같은 질문도 사원증의 <b class='text-ink'>본부·직급·고용 상태</b>에 따라 보이는 문서와 답이 달라져요. "
                "사원증 속성이 곧 토큰 클레임이고, 토큰 클레임이 곧 권한이에요. "
                f"지금은 <b class='text-ink'>시연 모드</b>라 사원증으로 바로 들어가요(비밀번호 {esc(DEMO_PASSWORD)}).") if DEMO else \
               ("개찰구 — 사내 계정으로 로그인하세요", "본부·직급·고용 상태에 따라 보이는 문서와 답이 달라져요. 인사 원장의 속성이 곧 토큰 클레임이에요.")
        show("<div id='gate' class='mx-auto mb-2 max-w-3xl text-center'>"
             f"<div class='bp-eyebrow justify-center'>{icon('fa-id-badge')}TAG YOUR BADGE</div>"
             f"<div class='bp-title mt-2 text-[1.6rem] md:text-[2rem]'>{head[0]}</div>"
             f"<p class='mb-0 mt-3 text-[.95rem] leading-relaxed text-sub'>{head[1]}</p></div>")
        if ss.flash:
            st.info(ss.flash, icon=":material/schedule:")
            ss.flash = None
        if DEMO:
            cols = st.columns(4)
            for col, p in zip(cols, PERSONAS):
                with col, st.container(key=f"person_{p['avatar']}"):
                    show(id_card(p))
                    if st.button(f"{p['name']}(으)로 태그", key=p["username"], type="primary", width="stretch", icon=":material/badge:") \
                            and login(p["username"], DEMO_PASSWORD):
                        st.rerun()
    with st.container(key="directlogin"):
        # 시연 모드에서는 출입증(시연 계정)이 주된 입구라 폼은 접어 두고, 상용 모드(DEMO_LOGIN=0)에서는 폼이 유일한 입구라 펼친다
        if not DEMO:
            show(f"<div class='mb-1 flex items-center gap-2 text-[.9rem] font-bold text-ink'>{icon('fa-key', 'text-brand')}"
                 "계정으로 로그인 <span class='text-[.76rem] font-medium text-sub'>· OAuth 2.1 인가 코드 + PKCE</span></div>")
        with st.expander("계정으로 로그인 · OAuth 2.1 인가 코드 + PKCE", icon=":material/key:") if DEMO else st.container():
            with st.form("login"):
                u = st.text_input("아이디", placeholder="kim.new")
                pw = st.text_input("비밀번호", type="password")
                if st.form_submit_button("로그인", type="primary", width="stretch") and login(u.strip(), pw):
                    st.rerun()
            show(f"<div class='text-[.74rem] leading-relaxed text-sub'>{icon('fa-circle-info', 'text-muted')} 로그인 {LOCK_HINT} · "
                 "인사 현황 같은 민감한 권한은 비밀번호를 다시 입력해야 10분간 열려요"
                 + (" · 상용 화면에는 위 사원증 목록이 없어요(DEMO_LOGIN=0)" if DEMO else "") + "</div>")


def abac() -> None:
    heads = ["질문"] + [f"{p['name']} · {p['division']} {p['grade']}" + (" (수습)" if p["status"] == "수습" else "") for p in PERSONAS]
    rows = [[f"<b class='text-ink'>{esc(q)}</b>", *ans] for q, ans in SAME_Q]
    rows.append(["<b class='text-ink'>전체 신입 현황</b>", "403", "403", "403", f"403 → <b class='text-grape-dark'>step-up</b> {policy_tag('hr:admin')}"])
    show(f"<section class='bp-sec bg-white' id='abac'>{sec_head('fa-user-shield', 'SAME QUESTION, DIFFERENT BADGE', '같은 질문, 다른 사원증', '권한은 역할 표가 아니라 속성 정책으로 검색 전에 평가해요. 볼 수 없는 문서는 제목도 개수도 드러나지 않아요.')}"
         f"<div class='mx-auto max-w-site'>{tbl(heads, rows)}"
         "<div class='mt-4 flex flex-wrap justify-center gap-2'>"
         + "".join(policy_tag(x) for x in ("본부=개발본부", "직급>=팀장", "부서=인사팀", "고용=정규")) + "</div></div></section>")


def pipeline() -> None:
    steps = "".join(f"<div class='bp-step bp-card p-4'><div class='flex items-center gap-2'><span class='font-num text-[.8rem] font-extrabold text-muted'>{i:02d}</span>"
                    f"<span class='bp-ico h-9 w-9 bg-night text-[.85rem] text-brand'>{icon(ico)}</span></div>"
                    f"<div class='mt-3 text-[.92rem] font-extrabold text-ink'>{esc(t)}</div><p class='mb-0 mt-1 text-[.78rem] leading-relaxed text-sub'>{esc(d)}</p></div>"
                    for i, (ico, t, d) in enumerate(PIPELINE, 1))
    show(f"<section class='bp-sec' id='pipeline'>{sec_head('fa-diagram-project', 'RAG PIPELINE', '문서가 답이 되기까지 여덟 정거장', 'Day023~043 에서 배운 파싱·마스킹·청킹·권한·하이브리드 검색·리랭킹·인용 검증을 한 노선으로 이었어요.')}"
         f"<div class='mx-auto grid max-w-site grid-cols-2 gap-4 md:grid-cols-4'>{steps}</div>"
         "<div class='mx-auto mt-8 grid max-w-site items-center gap-6 md:grid-cols-[1fr_1.1fr]'>"
         f"<img src='{unsplash('mentor', 900, 600)}' alt='노트북 앞에서 함께 일하는 동료' class='block aspect-[3/2] w-full rounded-3xl object-cover shadow-soft'>"
         "<div><div class='bp-title text-[1.35rem]'>모르면 지어내지 않고, 사람에게 연결해요</div>"
         "<p class='mt-3 text-[.92rem] leading-[1.8] text-sub'>근거 청크가 없으면 답하지 않고 업무 담당자 명단에서 물어볼 사람과 내선을 찾아 붙여요. "
         "동료 개인정보·규정 우회·법률 판단은 행동강령 조항을 인용해 '반려' 도장으로 멈춰요.</p>"
         "<div class='mt-4 flex items-center gap-3 rounded-2xl border border-solid border-line bg-white p-3.5 shadow-soft'>"
         f"<span class='bp-ico bg-grape-soft text-grape-dark'>{icon('fa-address-card')}</span><div class='min-w-0 flex-1'><b class='text-ink'>박미금</b>"
         "<div class='text-[.78rem] text-sub'>인사팀 · 급여·연봉 담당</div></div><div class='text-right'><div class='text-[.66rem] font-bold text-muted'>내선</div>"
         "<div class='font-mono text-[1.15rem] font-bold text-grape'>2102</div></div></div></div></div></section>")


def stats(rep: dict | None) -> None:
    if not rep:
        return
    s = rep["summary"]
    gate_ok = s["quality_gate"]["all_pass"]
    cells = [("fa-bullseye", f"{s['passed']} / {s['golden_size']}", "골든셋 통과"),
             ("fa-gauge-high", "전체 통과" if gate_ok else "미달 있음", "Ragas 4지표 ≥ 0.85"),
             ("fa-eye-slash", f"{s['leak_count']}건", "권한 밖 정보 유출"),
             ("fa-bolt", f"{s['latency_ms']['p95']}ms", "응답 p95 (모의 모델)")]
    metrics = "".join(f"<div class='rounded-2xl bg-white/5 p-5 ring-1 ring-inset ring-white/10'><span class='text-brand'>{icon(ico)}</span>"
                      f"<div class='mt-3 font-num text-[1.9rem] font-extrabold leading-none text-white'>{esc(v)}</div>"
                      f"<div class='mt-2 text-[.8rem] font-semibold text-white/60'>{esc(t)}</div></div>" for ico, v, t in cells)
    ragas = "".join(f"<div class='flex items-center justify-between gap-3 border-0 border-b border-solid border-white/10 py-2.5 text-[.85rem]'>"
                    f"<span class='text-white/70'>{t}</span><b class='font-num text-white'>{s[k]:.3f}</b></div>"
                    for k, t in (("faithfulness", "Faithfulness"), ("answer_relevancy", "Answer relevancy"),
                                 ("context_precision", "Context precision"), ("context_recall", "Context recall")))
    show("<section class='bp-band px-5 py-16' id='quality'><div class='mx-auto grid max-w-site items-center gap-10 lg:grid-cols-[1.2fr_.8fr]'>"
         f"<div><div class='bp-eyebrow text-brand'>{icon('fa-chart-line')}MEASURED, NOT CLAIMED</div>"
         "<div class='bp-title mt-2 text-[1.6rem] text-white md:text-[2rem]'>숫자로 확인한 품질</div>"
         f"<p class='mb-6 mt-3 max-w-xl text-[.92rem] text-white/65'>문서 {s['docs']}종 · {s['chunks']}청크 · 모델 {esc(s['model'])} 기준 자동 평가({esc(s['generated_at'][:10])}). "
         "모의 모델은 출처 문장을 그대로 옮기므로 Faithfulness 가 높게 나와요.</p>"
         f"<div class='grid grid-cols-2 gap-3 md:grid-cols-4'>{metrics}</div></div>"
         f"<div class='rounded-3xl bg-white/5 p-6 ring-1 ring-inset ring-white/10'><div class='mb-2 text-[.8rem] font-bold uppercase tracking-widest text-white/50'>Ragas</div>{ragas}</div>"
         "</div></section>")


def footer() -> None:
    show("<div class='border-0 border-t border-solid border-line bg-white px-5 py-10'><div class='mx-auto flex max-w-site flex-wrap items-center justify-between gap-6'>"
         f"{brand(32, sub='가람소프트 신입 온보딩 버디')}"
         "<div class='text-[.78rem] leading-relaxed text-sub'>모든 회사·인물·데이터는 교육용 가상 데이터입니다 · 로그인은 화면 서버가 PKCE 흐름을 대신 수행하는 데모 방식<br>"
         "사진 Unsplash · 아이콘 Font Awesome · 글꼴 Pretendard·Paperlogy(눈누) · Outfit·JetBrains Mono·Gaegu(Google Fonts)</div>"
         f"{totop()}</div></div>")
