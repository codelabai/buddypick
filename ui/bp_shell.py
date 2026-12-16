"""본 화면(로그인 후) — 상단 고정 '노선 안내판' + 왼쪽 사원증·메뉴 + 가운데 작업 화면 + (버디에게 묻기) 오른쪽 도우미 레일.

채팅 렌더링(답변 경로 배지 · 근거 출처 · 반려 도장 · 담당자 명함 · 후속 질문)도 여기에 둔다. 나머지 메뉴는 bp_pages.
"""
from __future__ import annotations

import html
import re

import httpx
import streamlit as st

from bp_client import QUICK, api, glossary, health, logout, persona, ss, stream_chat, today_of
import bp_pages
from bp_components import (ASSETS, PHASES, brand, callout, card_head, empty_state, esc, fmt_badge, icon, kdate, metro_line, mini_card,
                           nav_icons, page_head, phase_index, pill, policy_tag, ring, route_badge, route_cards, show, stamp, unsplash)

BOT_AVATAR = str(ASSETS / "avatar_bot.png")
PAGES = {  # 메뉴 → (아이콘, 아이브로우, 설명)
    "버디에게 묻기": ("fa-comments", "ASK BUDDY", "회사 생활에서 막히는 것을 물어보세요. 내 권한 안의 문서로 답하고, 계산이 필요하면 내 입사일로 계산해요."),
    "내 온보딩": ("fa-train-subway", "MY JOURNEY", "입사일 기준 노선도예요. 앞 정차역(선행 과제)을 지나야 다음 과제를 체크할 수 있어요."),
    "문서함": ("fa-folder-open", "KNOWLEDGE BASE", "내 사원증 속성으로 볼 수 있는 문서만 보여요. 볼 수 없는 문서는 제목도 개수도 나오지 않아요."),
    "답변 과정": ("fa-diagram-project", "TRACE", "버디가 어떤 경로로 생각하고(생각 → 행동 → 관찰) 어떤 후보를 골라 답했는지 보여 줘요."),
    "품질·운영": ("fa-chart-line", "QUALITY & OPS", "골든셋·Ragas·유출 검사 결과와 인사팀 전용 신입 현황(step-up)."),
}


def system_popover(h: dict) -> None:
    ok = h.get("status") == "ok"
    with st.container(key="sys_ok" if ok else "sys_warn"), st.popover("시스템 정상" if ok else "점검 중", width="stretch"):
        g = h.get("graph") or {}
        rows = [("fa-server", "리소스 API", ok, f"boot: {ss.get('boot', '-')}"),
                ("fa-robot", "언어 모델", not str(h.get("model", "")).startswith("mock"), h.get("model") or "-"),
                ("fa-database", "검색 색인", bool(h.get("chunks")), f"문서 {h.get('docs', 0)}종 · 청크 {h.get('chunks', 0)}개"),
                ("fa-vector-square", "벡터 저장소", True, h.get("vector_store") or "-"),
                ("fa-diagram-project", "절차 그래프", bool(g), f"과제 {g.get('tasks', 0)} · 관계 {g.get('edges', 0)} · {h.get('graph_store', '-')}"),
                ("fa-clock-rotate-left", "대화 기록", True, h.get("memory") or "-")]
        show("<div class='bp-sys mb-2 flex items-center justify-between gap-2'><span class='text-[.95rem] font-extrabold text-ink'>시스템 상태</span>"
             "<span class='bp-sys-hint text-[.72rem] text-muted'>바깥을 누르면 닫혀요</span></div>" + "".join(
            f"<div class='flex items-center justify-between gap-3 border-0 border-b border-dashed border-line py-2'>"
            f"<div class='flex items-center gap-2.5'><span class='text-muted'>{icon(ico)}</span><div><div class='text-[.84rem] font-bold text-ink'>{label}</div>"
            f"<div class='text-[.72rem] text-sub'>{esc(sub)}</div></div></div>{pill('정상' if state else '대체 동작', 'brand' if state else 'honey')}</div>"
            for ico, label, state, sub in rows))


# ======================================================================= 셸
def app_shell() -> None:
    h = health()
    try:
        o = api("GET", "/onboarding").json()
    except (httpx.HTTPError, ValueError):
        show(empty_state("fa-plug-circle-xmark", "API 서버에 연결하지 못했어요", "잠시 후 새로고침해 주세요. 로컬이라면 run.bat 으로 서버를 띄웠는지 확인하세요."))
        return
    ss.setdefault("menu", "버디에게 묻기")
    topbar(o, h)
    page = ss.menu
    with st.container(key="shell"):
        if page == "버디에게 묻기":
            left, center, right = st.columns([1.05, 3.6, 1.3], gap="medium")
            with right, st.container(key="rail"):  # 추천 질문 클릭이 같은 실행에서 반영되도록 레일을 가운데보다 먼저 그린다
                rail(o)
        else:
            left, center = st.columns([1.05, 4.9], gap="medium")
        with left, st.container(key="side"):
            sidebar(h)
        with center, st.container(key="main"):
            ico, eyebrow, desc = PAGES[page]
            show(page_head(page, desc, eyebrow, ico, pill(kdate(today_of(h)), "outline", "r:fa-calendar")))
            {"버디에게 묻기": chat_page, "내 온보딩": lambda: bp_pages.onboarding_page(o), "문서함": bp_pages.docs_page,
             "답변 과정": bp_pages.trace_page, "품질·운영": bp_pages.ops_page}[page]()


def topbar(o: dict, h: dict) -> None:
    u = ss.user
    newbie = o["day_n"] <= 365
    with st.container(key="topbar"):
        a, b, c = st.columns([1.25, 5, 1.55], vertical_alignment="center")
        show(brand(34), a)
        with b, st.container(key="tb_metro"):
            if newbie:
                show(f"<div class='flex items-center gap-4'><div class='hidden flex-none leading-tight xl:block'>"
                     f"<div class='text-[.66rem] font-bold uppercase tracking-widest text-muted'>지금 역</div>"
                     f"<div class='text-[.9rem] font-extrabold text-ink'>{PHASES[phase_index(o['day_n'], o['status'])][2]}</div></div>"
                     f"{metro_line(o['day_n'], status=o['status'])}</div>")
            else:
                show(f"<div class='flex items-center gap-4'><div class='hidden flex-none leading-tight xl:block'>"
                     f"<div class='text-[.66rem] font-bold uppercase tracking-widest text-muted'>노선</div>"
                     f"<div class='text-[.9rem] font-extrabold text-ink'>근속 {o['day_n'] // 365}년 차</div></div>{metro_line(o['day_n'], done_all=True)}</div>")
        with c, st.popover(f"{u['name']} · {u['grade']}", icon=":material/account_circle:", width="stretch"):
            account_menu()


def account_menu() -> None:
    u = ss.user
    p = persona()
    claims = "".join(policy_tag(f"{k}={u[v]}") for k, v in (("본부", "division"), ("부서", "dept"), ("직급", "grade"), ("고용", "status")))
    scopes = "".join(pill(s, "grape" if s == "hr:admin" else "cobalt", "fa-key") for s in ss.oauth["scope"].split() if s != "openid")
    show(f"<div class='bp-acct'>{mini_card(p, u)}<div class='mt-3 text-[.72rem] font-bold uppercase tracking-widest text-muted'>토큰 클레임 = 권한</div>"
         f"<div class='mt-1.5 flex flex-wrap gap-1'>{claims}</div><div class='mt-2 flex flex-wrap gap-1'>{scopes}</div></div>")
    with st.expander("로그인 경로 · PKCE · OIDC", icon=":material/route:"):
        show("<div class='bp-acct-steps'>" + "".join(f"<div class='flex gap-2 py-1 text-[.78rem] leading-relaxed text-ink-2'><span class='font-num font-extrabold text-brand'>{i}</span>"
                     f"<div><b>{esc(name)}</b> — {esc(detail)}</div></div>" for i, (name, detail) in enumerate(ss.oauth["steps"], 1)) + "</div>")
    a, b = st.columns(2)
    if a.button("대화 지우기", width="stretch", icon=":material/ink_eraser:"):
        api("DELETE", "/history")
        ss.messages, ss.last = [], None
        st.rerun()
    if b.button("퇴근하기", type="primary", width="stretch", icon=":material/logout:"):
        logout()
        st.rerun()


def sidebar(h: dict) -> None:
    u = ss.user
    with st.container(key="sidecard"):
        show(mini_card(persona(), u))
        with st.container(key="nav"):
            st.radio("메뉴", list(PAGES), key="menu", label_visibility="collapsed")
        nav_icons("nav", [v[0] for v in PAGES.values()])
    show("<div class='rounded-2xl border border-solid border-line bg-white p-3.5'>"
         "<div class='text-[.7rem] font-bold uppercase tracking-widest text-muted'>내 속성으로 보이는 범위</div>"
         f"<div class='mt-2 flex flex-wrap gap-1'>{''.join(policy_tag(f'{k}={u[v]}') for k, v in (('본부', 'division'), ('직급', 'grade'), ('고용', 'status')))}</div>"
         "<p class='mb-0 mt-2 text-[.72rem] leading-relaxed text-sub'>문서·구역 정책은 검색 <b>전에</b> 평가돼요. 인사 이동·정규직 전환은 다음 토큰부터 바로 반영돼요.</p></div>")
    system_popover(h)


def rail(o: dict) -> None:
    newbie = o["day_n"] <= 365
    nxt = next((t for t in o["timeline"] if t["status"] == "open"), None) if newbie else None
    if newbie:
        pr = o["probation"]
        show(f"<div class='bp-card p-4'><div class='flex items-center gap-3'>{ring(o['progress'], 56, 6)}<div class='min-w-0'>"
             f"<div class='text-[.72rem] font-bold text-muted'>내 온보딩 · D+{o['day_n']}</div>"
             f"<div class='font-num text-[1.15rem] font-extrabold text-ink'>{o['done']} / {o['total']} 완료</div>"
             f"<div class='text-[.74rem] text-sub'>{'수습 종료 D-' + str(pr['days_left']) if pr.get('days_left') is not None else '정규직 · 수습 없음'}"
             f" · 연차 {o['leave'].get('days', '-')}일</div></div></div>"
             + (f"<div class='mt-3 rounded-xl bg-honey-soft p-3'><div class='text-[.68rem] font-extrabold uppercase tracking-widest text-honey-dark'>{icon('fa-location-dot')} 다음 정차역</div>"
                f"<div class='mt-1 text-[.9rem] font-extrabold text-ink'>{esc(nxt['name'])}</div>"
                f"<div class='text-[.74rem] text-ink-2'>{'마감 ' + nxt['deadline'] if nxt['deadline'] else '권장 ' + nxt['date']} · {esc(nxt['owner'])}</div></div>" if nxt else "")
             + "</div>")
    with st.container(key="suggest"):
        show(card_head("이렇게 물어보세요", "fa-lightbulb", tone="honey"))
        for q in QUICK[ss.user["username"]]:
            if st.button(q, key=f"q-{q}", width="stretch"):
                ss.pending = q
    topic = (ss.last or {}).get("context_topic")
    show("<div class='rounded-2xl bg-brand-soft p-4 ring-1 ring-inset ring-brand/20'>"
         f"<div class='flex items-center gap-2 text-[.86rem] font-extrabold text-brand-deep'>{icon('fa-comments')}대화 맥락</div>"
         + (f"<div class='mt-1.5 text-[.82rem] text-ink-2'>지금 <b class='text-brand-dark'>{esc(topic)}</b> 이야기 중이에요.</div>"
            "<div class='mt-1 text-[.74rem] text-sub'>'그거 언제까지야?', '수습 중에도 돼?'처럼 이어서 물어보세요.</div>"
            if topic else "<div class='mt-1.5 text-[.78rem] leading-relaxed text-ink-2'>주제를 기억해서 '그거', '수습 중에도?' 같은 후속 질문을 이해해요.</div>")
         + "</div>")
    g = glossary()
    if g:
        show("<div class='bp-card p-4'>" + card_head("사내 용어 · 마우스를 올려 보세요", "fa-book", tone="cobalt")
             + "<div class='flex flex-wrap gap-x-3 gap-y-2 text-[.82rem]'>"
             + "".join(f"<abbr class='term' title='{esc(v)}'>{esc(k)}</abbr>" for k, v in list(g.items())[:12]) + "</div></div>")


# ======================================================================= ① 버디에게 묻기
CITE_SUP = re.compile(r"\[(\d+)\]")


def annotate(escaped: str) -> str:
    """사내 용어(1on1·코어타임·배포 프리즈 …)에 점선 밑줄 + 마우스를 올리면 뜻이 보이는 툴팁을 단다(처음 한 번씩만)."""
    for term, meaning in sorted(glossary().items(), key=lambda x: -len(x[0])):
        t = html.escape(term)
        if t in escaped and f">{t}<" not in escaped:
            escaped = escaped.replace(t, f"<abbr class='term' title='{html.escape(meaning, quote=True)}'>{t}</abbr>", 1)
    return escaped


def line_html(line: str) -> str:
    return CITE_SUP.sub(lambda m: f"<sup>{m.group(1)}</sup>", annotate(html.escape(line)))


def fmt_answer(answer: str) -> str:
    """'- ' 근거 문장 · '▸' 도구/절차 결과 줄 · 첫 문장(요약) · ※ 꼬리말을 구분해 그린다."""
    out, foot = [], ""
    for i, line in enumerate(x.strip() for x in answer.splitlines() if x.strip()):
        if line.startswith("※"):
            foot = html.escape(line)
        elif line.startswith("▸"):
            text = line[1:].strip()
            cls = ("done" if "· 완료" in text else "open" if "지금 할 수 있음" in text else "locked" if "선행 과제 남음" in text else "plain")
            ico = {"done": "fa-circle-check", "open": "fa-location-dot", "locked": "fa-lock"}.get(cls, "fa-angle-right")
            out.append(f"<div class='res {cls}'>{icon(ico)}<div>{line_html(text)}</div></div>")
        elif line.startswith("- "):
            out.append(f"<div class='li'><div>{line_html(line[2:])}</div></div>")
        else:
            out.append(f"<div class='{'lead' if i == 0 else ''}'>{line_html(line)}</div>")
    return f"<div class='ans'>{''.join(out)}{f'<div class=foot2>{foot}</div>' if foot else ''}</div>"


def contact_card(h: dict) -> str:
    return (f"<div class='mt-3 flex max-w-md items-center gap-3 rounded-2xl border border-solid border-line bg-white p-3.5 shadow-soft'>"
            f"<span class='bp-ico bg-grape-soft text-grape-dark'>{icon('fa-address-card')}</span><div class='min-w-0 flex-1'>"
            f"<b class='text-ink'>{esc(h['name'])}</b><div class='text-[.78rem] text-sub'>{esc(h['dept'])} · {esc(h['task'])} 담당</div></div>"
            f"<div class='text-right'><div class='text-[.66rem] font-bold text-muted'>내선</div>"
            f"<div class='font-mono text-[1.15rem] font-bold text-grape'>{esc(h['ext'])}</div></div></div>")


def sources_html(cites: list[dict]) -> str:
    rows = []
    for c in cites:
        m = c.get("meta") or {}
        fmt = m.get("format", "MD")
        where = (f"{m['table']} {m['row']}행" if "table" in m else f"{m['sheet']} {m['row']}행" if "sheet" in m else c["heading"])
        if m.get("hwp_version"):
            where += f" · HWP {m['hwp_version']} 레코드 {m['hwp_records']}개"
        via = {"procedure": "절차 그래프", "tool": "계산 근거", "policy": "행동강령", "handoff": "담당자 안내",
               "search": f"관련도 {c.get('rerank')}"}.get(c.get("via"), "")
        lock = policy_tag(c["policy"]) if c.get("restricted") else ""
        rows.append(f"<div class='flex gap-3 border-0 border-b border-dashed border-line py-3 last:border-b-0'>"
                    f"<span class='flex h-6 w-6 flex-none items-center justify-center rounded-lg bg-brand-soft font-num text-[.75rem] font-extrabold text-brand-dark'>{c['n']}</span>"
                    f"<div class='min-w-0 flex-1'><div class='flex flex-wrap items-center gap-1.5 text-[.86rem] font-extrabold text-ink'>{fmt_badge(fmt)}{esc(c['title'])}{lock}</div>"
                    f"<div class='mt-0.5 text-[.72rem] text-muted'>{esc(where)} · <span class='font-mono'>{esc(c['chunk_id'])}</span> · {esc(via)}</div>"
                    f"<div class='mt-1 text-[.8rem] leading-relaxed text-ink-2'>{esc(c['text'][:240])}</div></div></div>")
    return "".join(rows)


def render_result(meta: dict, answer: str, followups: bool = False) -> None:
    route = meta.get("route") or "policy"
    head = route_badge(route) + (route_badge("cache") if meta.get("cached") else "")
    show(f"<div class='mb-2 flex flex-wrap items-center gap-2'>{head}"
         f"<span class='font-num text-[.74rem] text-muted'>{meta.get('ms', '')}ms · {esc(meta.get('model', ''))}</span></div>")
    if meta.get("rewritten"):
        show(f"<div class='mb-2 inline-flex flex-wrap items-center gap-1.5 rounded-full border border-dashed border-line bg-white px-3 py-1 text-[.76rem] text-sub'>"
             f"{icon('fa-link', 'text-brand')}앞 대화에 이어서 <b class='text-brand-dark'>{esc(meta.get('context_topic') or '')}</b> 이야기로 이해했어요 · "
             f"<code>{esc(meta['rewritten'])}</code></div>")
    rt = meta.get("refusal_type")
    body = "".join(f"<p>{line_html(x)}</p>" for x in answer.splitlines() if x.strip())
    if rt in ("privacy", "circumvent", "legal"):
        show(f"<div class='refuse'>{stamp('반려', size=62)}<div class='ttl'>{esc(meta.get('refusal_title', ''))}</div>{body}</div>")
    elif rt == "no_evidence":
        show(f"<div class='note'><div class='ttl'>자료에 없는 내용이에요</div>{body}</div>")
    else:
        show(fmt_answer(answer))
    if meta.get("handoff"):
        show(contact_card(meta["handoff"]))
    if meta.get("citations"):
        with st.expander(f"근거 출처 {len(meta['citations'])}건", icon=":material/format_quote:"):
            show(sources_html(meta["citations"]))
    if meta.get("procedure"):
        with st.expander("절차 그래프 질의 (Cypher)", icon=":material/account_tree:"):
            st.code(meta["procedure"]["cypher"], language="cypher")
    if followups and meta.get("followups"):
        with st.container(key=f"fu_{len(ss.messages)}", horizontal=True):
            for i, f in enumerate(meta["followups"]):
                if st.button(f, key=f"fu-{len(ss.messages)}-{i}"):
                    ss.pending = f
                    st.rerun()


def chat_page() -> None:
    board = st.container()
    q = st.chat_input("예: 법인카드 받으려면 뭐부터 해야 돼?")
    if ss.pending:
        q, ss.pending = ss.pending, None
    with board:
        if not ss.messages and not q:
            show("<div class='relative mb-4 overflow-hidden rounded-3xl bg-night'>"
                 f"<img src='{unsplash('mentor', 1400, 520)}' alt='' class='absolute inset-0 block h-full w-full object-cover opacity-35'>"
                 "<div class='relative p-7 md:p-9'>"
                 f"{pill('버디 · 온보딩 도우미', 'glass', 'fa-robot')}"
                 f"<div class='bp-title mt-3 text-[1.5rem] text-white md:text-[1.9rem]'>{esc(ss.user['name'])}님, 무엇이든 물어보세요</div>"
                 "<p class='mb-0 mt-2 max-w-xl text-[.9rem] leading-relaxed text-white/75'>오른쪽 '이렇게 물어보세요'를 눌러도 돼요. "
                 "질문 유형에 따라 다섯 가지 경로 중 하나로 답하고, 모든 문장에 출처 번호를 달아요.</p></div></div>"
                 + route_cards("grid-cols-1 sm:grid-cols-2 2xl:grid-cols-5"))
        for i, m in enumerate(ss.messages):
            with st.chat_message(m["role"], avatar=BOT_AVATAR if m["role"] == "assistant" else None):
                if m["role"] == "user":
                    st.markdown(m["content"])
                else:
                    render_result(m["meta"], m["content"], followups=(i == len(ss.messages) - 1 and not q))
        if q:
            ask(q)


def ask(q: str) -> None:
    ss.messages.append({"role": "user", "content": q})
    with st.chat_message("user"):
        st.markdown(q)
    with st.chat_message("assistant", avatar=BOT_AVATAR):
        gen, holder = stream_chat(q)
        box = st.empty()
        text = ""
        with st.spinner("버디가 권한 안의 문서를 찾는 중…"):
            for piece in gen():
                text += piece
                box.markdown(f"<div class='ans'>{html.escape(text)}</div>", unsafe_allow_html=True)
        box.empty()
        if "error" in holder:
            ss.messages.pop()
            code, detail = holder["error"]
            show(callout("lock", f"답변을 받지 못했어요{f' · {code}' if code else ''}", esc(detail[:300])))
            return
        meta = holder.get("meta", {})
        ss.messages.append({"role": "assistant", "content": text, "meta": meta})
        render_result(meta, text, followups=True)
    ss.last = meta

