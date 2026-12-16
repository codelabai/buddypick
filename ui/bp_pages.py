"""본 화면의 메뉴 페이지 — ② 내 온보딩(세로 노선도) · ③ 문서함 · ④ 답변 과정 · ⑤ 품질·운영."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from bp_client import DEMO, DEMO_PASSWORD, api, persona, ss, step_up
from bp_components import (PHASES, ROUTES, avatar_img, callout, card_head, empty_state, esc, fmt_badge, gauge, icon, kpi, kpis,
                           phase_index, pill, policy_tag, ring, route_badge, show, stamp, tbl)

STATUS_KO = {"done": "완료", "open": "할 차례", "locked": "대기"}


# ======================================================================= ② 내 온보딩
def onboarding_page(o: dict) -> None:
    if o["day_n"] > 365:
        team_view(o)
        return
    tl, pr, lv = o["timeline"], o["probation"], o["leave"]
    show(kpis([
        kpi("fa-calendar-day", "입사", f"D+{o['day_n']}", f"{o['hire_date']} 입사", "coral"),
        kpi("", "온보딩 진행", f"{o['done']} / {o['total']}", f"남은 과제 {o['total'] - o['done']}개", visual=ring(o["progress"], 52, 6)),
        kpi("fa-umbrella-beach", "내 연차", f"{lv.get('days', '-')}일", f"다음 발생 {esc(lv.get('next', '-'))}", "honey"),
        kpi("fa-user-clock", "수습 종료", f"D-{pr['days_left']}", f"{pr['end']} · 전환 {pr['convert']}", "cobalt") if pr.get("status") == "수습" else
        kpi("fa-flag-checkered", "고용 상태", "정규직", "재택·법인카드 바로 가능", "grape")]))
    overdue = [t for t in tl if t["overdue"]]
    if overdue:
        show(callout("lock", "마감이 지난 과제가 있어요", " · ".join(f"<b>{esc(t['name'])}</b> (마감 {t['deadline']} · {esc(t['owner'])})" for t in overdue)))
    for i, (lo, hi, name, _color, ico, _desc) in enumerate(PHASES):
        items = [t for t in tl if lo <= t["d_plus"] <= hi]
        if not items:
            continue
        done = sum(t["status"] == "done" for t in items)
        here = i == phase_index(o["day_n"], o["status"])
        with st.container(key=f"phase_{i}"):
            show(f"<div class='bp-station'><span class='sdot'>{icon(ico)}</span>"
                 f"<div class='font-display text-[1.1rem] font-extrabold text-ink'>{esc(name)}</div>"
                 f"<span class='font-num text-[.78rem] font-bold text-muted'>D+{lo}{'' if hi == lo else ' ~ ' + (str(hi) if hi < 10_000 else '')}</span>"
                 f"{pill(f'{done}/{len(items)}', 'brand' if done == len(items) else 'gray')}"
                 + (pill(f"지금 여기 · D+{o['day_n']}", "honey", "fa-location-dot") if here else "") + "</div>")
            for t in items:
                task_row(t, tl)
    with st.container(key="card_dag"):
        show(card_head("온보딩 절차 그래프", "fa-diagram-project",
                       pill("완료", "brand", dot=True) + pill("지금 할 수 있음", "honey", dot=True) + pill("선행 과제 남음", "gray", dot=True)))
        st.graphviz_chart(o["dot"], width="content")


def task_row(t: dict, tl: list[dict]) -> None:
    with st.container(key=f"task_{t['status']}_{t['id']}"):
        c1, c2 = st.columns([0.06, 1], vertical_alignment="center")
        checked = c1.checkbox(t["name"], value=t["status"] == "done", key=f"cb-{t['id']}",
                              disabled=t["status"] == "locked" or t["id"] == "T13", label_visibility="collapsed")
        if checked != (t["status"] == "done"):
            r = api("PUT", f"/onboarding/tasks/{t['id']}", json={"done": checked})
            if r.status_code == 409:
                st.toast("선행 과제를 먼저 끝내야 해요", icon=":material/lock:")
            st.rerun()
        reqs = ", ".join(x["name"] for x in tl if x["id"] in t["requires"])
        sub = f"D+{t['d_plus']} · {t['date']} · {t['owner']}" + (f" · 마감 {t['deadline']}" if t["deadline"] else "")
        right = (stamp("완료", "#12A594", 46, -12) if t["status"] == "done" else pill("지연", "coral", "fa-triangle-exclamation") if t["overdue"] else
                 pill("대기", "gray", "fa-lock") if t["status"] == "locked" else pill("할 차례", "honey", "fa-location-dot"))
        name_cls = "text-sub line-through decoration-ink/30" if t["status"] == "done" else "text-muted" if t["status"] == "locked" else "text-ink"
        show(f"<div class='flex items-center gap-3'><div class='min-w-0 flex-1'><div class='text-[.92rem] font-bold {name_cls}'>{esc(t['name'])}</div>"
             f"<div class='font-num text-[.74rem] text-muted'>{esc(sub)}</div>"
             f"<div class='mt-0.5 text-[.76rem] leading-relaxed text-sub'>{esc(t['desc'])}"
             + (f" <span class='font-bold text-ink-2'>· 먼저: {esc(reqs)}</span>" if t["status"] == "locked" and reqs else "")
             + f"</div></div><div class='flex-none'>{right}</div></div>", c2)


def team_view(o: dict) -> None:
    lead = ss.user["grade"] in ("팀장", "본부장")
    show(kpis([kpi("fa-building", "근속", f"{o['day_n'] // 365}년", f"{o['hire_date']} 입사", "cobalt"),
               kpi("fa-umbrella-beach", "내 연차", f"{o['leave'].get('days', '-')}일", esc(o["leave"].get("basis", "")), "honey"),
               kpi("fa-users", "온보딩 대상이 아니에요", "버디 매니저" if lead else "온보딩 운영",
                   "팀장은 우리 팀 신입의 진행 상황을 봐요" if lead else "인사팀은 '품질·운영'에서 전체 신입을 봐요 (step-up)", "grape")],
              "grid-cols-1 md:grid-cols-3"))
    if not lead:
        show(empty_state("fa-train-subway", "온보딩 노선을 모두 지났어요", "신입이 아니라 개인 체크리스트가 없어요. '품질·운영'에서 전체 신입 현황을 열 수 있어요."))
        return
    team = api("GET", "/onboarding/team").json()["team"]
    with st.container(key="card_team"):
        show(card_head("우리 팀 신입 온보딩", "fa-users", policy_tag("직급>=팀장 · 같은 부서")))
        for m in team:
            p = persona(m["user"])
            overdue = [t["name"] for t in m["timeline"] if t["overdue"]]
            nxt = next((t["name"] for t in m["timeline"] if t["status"] == "open"), "-")
            show(f"<div class='flex items-center gap-4 rounded-2xl bg-paper p-4'>{avatar_img(p['avatar'], 52)}<div class='min-w-0 flex-1'>"
                 f"<div class='flex flex-wrap items-center gap-2'><b class='text-[1rem] text-ink'>{esc(m['name'])}</b>{pill(m['status'], 'honey', dot=True)}"
                 f"<span class='font-num text-[.76rem] text-muted'>입사 D+{m['day_n']} · 수습 종료 {esc(m['probation'].get('end', '-'))}</span></div>"
                 f"<div class='mt-1 text-[.8rem] text-sub'>다음 과제 <b class='text-ink'>{esc(nxt)}</b>"
                 + (f" {pill('지연 ' + ', '.join(overdue), 'coral', 'fa-triangle-exclamation')}" if overdue else "") + "</div></div>"
                 f"{ring(m['progress'], 58, 6)}</div>")
        show("<p class='mb-0 mt-2 text-[.78rem] text-sub'>수습 평가 마감은 수습 종료 2주 전이에요. 평가 기준은 '수습 평가 가이드(팀장용)'에 있어요.</p>")
    for m in team:
        with st.container(key=f"card_member_{m['user']}"):
            show(card_head(f"{m['name']}님 체크리스트", "fa-list-check", pill("팀장은 읽기만 할 수 있어요", "outline", "fa-eye")))
            rows = [[esc(t["name"]), f"<span class='font-num'>{t['date']}</span>", f"<span class='font-num'>{t['deadline'] or '-'}</span>", esc(t["owner"]),
                     pill(STATUS_KO[t["status"]], {"done": "brand", "open": "honey", "locked": "gray"}[t["status"]], dot=True)
                     + (pill("지연", "coral") if t["overdue"] else "")] for t in m["timeline"]]
            show(tbl(["과제", "날짜", "마감", "담당", "상태"], rows))


# ======================================================================= ③ 문서함
def docs_page() -> None:
    d = api("GET", "/documents").json()
    p = persona()
    attrs = "".join(f"<div class='rounded-xl bg-paper px-3 py-2'><div class='text-[.66rem] font-bold text-muted'>{esc(k)}</div>"
                    f"<div class='text-[.88rem] font-extrabold text-ink'>{esc(v)}</div></div>" for k, v in d["attributes"].items())
    show(f"<div class='bp-card mb-4 flex flex-wrap items-center gap-4'>{avatar_img(p['avatar'], 52)}<div class='min-w-0 flex-1'>"
         f"<div class='text-[.95rem] font-extrabold text-ink'>내 사원증 속성으로 보이는 문서 <span class='font-num text-brand-dark'>{d['visible']}</span>종</div>"
         f"<div class='mt-2 flex flex-wrap gap-2'>{attrs}</div></div>"
         f"<div class='flex flex-wrap gap-1'>{''.join(fmt_badge(f) for f in ('HWP', 'HWPX', 'DOCX', 'MD', 'XLSX', 'CSV', 'HTML'))}</div></div>")
    cats = sorted({doc["category"] for doc in d["documents"]})
    a, b = st.columns([3, 1.4], vertical_alignment="bottom")
    with a:
        pick = st.pills("분류", ["전체", *cats], default="전체", key="doc_cat", label_visibility="collapsed")
    with b:
        kw = st.text_input("문서 검색", placeholder="제목으로 찾기", key="doc_kw", label_visibility="collapsed", icon=":material/search:")
    docs = [doc for doc in d["documents"] if (pick in (None, "전체") or doc["category"] == pick) and (kw or "").strip().lower() in doc["title"].lower()]
    if not docs:
        show(empty_state("fa-folder-open", "조건에 맞는 문서가 없어요", "분류나 검색어를 바꿔 보세요."))
        return
    cards = []
    for doc in docs:
        pm = doc.get("parse_meta") or {}
        masked = ", ".join(f"{k} {v}" for k, v in doc["masked"].items())
        tags = [policy_tag(doc["policy"])] + [policy_tag(f"구역: {x}") for x in doc["section_policies"]]
        if doc["hidden_sections"]:
            tags.append(pill(f"내 권한 밖 구역 {doc['hidden_sections']}개", "gray", "fa-lock"))
        if masked:
            tags.append(pill(f"가린 개인정보 {masked}", "honey", "fa-mask"))
        hwp = f" · HWP {pm['hwp_version']} · 레코드 {pm['hwp_records']}개 · {pm['hwp_source']}" if pm else ""
        cards.append(f"<div class='bp-card flex flex-col p-4 transition hover:-translate-y-0.5 hover:shadow-lift'>"
                     f"<div class='flex items-center justify-between gap-2'>{fmt_badge(doc['format'])}{pill(doc['category'], 'outline')}</div>"
                     f"<div class='mt-3 text-[1rem] font-extrabold leading-snug text-ink'>{esc(doc['title'])}</div>"
                     f"<div class='mt-1 font-num text-[.74rem] text-muted'>{esc(doc['date'])} · 청크 {doc['visible_chunks']}개{esc(hwp)}</div>"
                     f"<p class='mb-0 mt-2 line-clamp-2 text-[.8rem] leading-relaxed text-sub'>{esc(doc['preview'][:140])}</p>"
                     f"<div class='mt-auto flex flex-wrap gap-1 pt-3'>{''.join(tags)}</div></div>")
    show(f"<div class='grid grid-cols-1 gap-3 md:grid-cols-2 2xl:grid-cols-3'>{''.join(cards)}</div>")


# ======================================================================= ④ 답변 과정
def trace_page() -> None:
    meta = ss.last
    if not meta:
        show(empty_state("fa-diagram-project", "아직 질문이 없어요", "'버디에게 묻기'에서 질문하면 버디의 생각 순서와 검색 후보가 여기에 보여요."))
        show("<div class='mt-4'>" + "".join(
            f"<div class='mb-2 flex items-start gap-3 rounded-xl bg-white p-3 ring-1 ring-inset ring-line'>{route_badge(k)}<span class='text-[.8rem] text-sub'>{esc(dsc)}</span></div>"
            for k, dsc in ROUTES) + "</div>")
        return
    steps = meta["trace"]["steps"]
    route = meta.get("route") or "policy"
    node = "flex gap-4 pb-4"
    out = [f"<div class='{node}'><span class='bp-ico h-9 w-9 bg-brand text-white'>Q</span><div class='bp-card flex-1 p-3.5'>"
           f"<div class='text-[.7rem] font-bold uppercase tracking-widest text-muted'>질문</div><div class='font-bold text-ink'>{esc(meta['question'])}</div></div></div>"]
    out += [f"<div class='{node}'><span class='bp-ico h-9 w-9 bg-white font-num text-[.85rem] font-extrabold text-ink ring-1 ring-inset ring-line'>{i}</span>"
            f"<div class='bp-card flex-1 p-3.5 text-[.84rem] leading-relaxed text-ink-2'><div class='text-[.7rem] font-bold uppercase tracking-widest text-muted'>단계 {i} / {len(steps)}</div>"
            f"<div><b class='mr-1.5 text-[.72rem] text-brand-dark'>생각</b>{esc(s['thought'])}</div>"
            f"<div><b class='mr-1.5 text-[.72rem] text-cobalt-dark'>행동</b><code>{esc(s['action'])}</code></div>"
            f"<div><b class='mr-1.5 text-[.72rem] text-grape-dark'>관찰</b>{esc(s['observation'])}</div></div></div>" for i, s in enumerate(steps, 1)]
    out.append(f"<div class='flex gap-4'><span class='bp-ico h-9 w-9 bg-night text-white'>A</span><div class='bp-card flex flex-1 flex-wrap items-center gap-2 p-3.5'>"
               f"<span class='text-[.7rem] font-bold uppercase tracking-widest text-muted'>답변</span>{route_badge(route)}"
               f"<span class='font-num text-[.76rem] text-muted'>{meta.get('ms', '')}ms</span></div></div>")
    show("".join(out))
    cands = meta["trace"].get("candidates")
    if cands:
        with st.container(key="card_cands"):
            show(card_head(f"검색 후보 {len(cands)}개", "fa-ranking-star",
                           pill(f"권한 필터 후 {meta['trace']['allowed_chunks']}청크 → 3채널 RRF → 리랭킹", "outline", "fa-filter"), "cobalt"))
            before = {cid: i for i, cid in enumerate(meta["trace"]["before_rerank"], 1)}

            def dash(x):
                return "–" if x is None else x
            st.dataframe(pd.DataFrame([{"최종": i, "RRF": dash(before.get(c["chunk_id"])), "BM25": dash(c["bm25_rank"]), "벡터": dash(c["vector_rank"]),
                                        "그래프": dash(c["graph_rank"]), "리랭크": c["rerank"], "권한": c.get("policy", ""), "제목": c["heading"][:22]}
                                       for i, c in enumerate(cands, 1)]), hide_index=True, width="stretch", height=390)
            st.caption("빈 칸은 그 채널 상위 10위 밖이라는 뜻이에요. 그래프 칸만 채워진 청크는 절차 그래프 관계(선행 과제·담당 부서)로 찾은 것이에요.")
    if meta.get("procedure"):
        with st.container(key="card_proc"):
            show(card_head("절차 그래프 경로", "fa-route"))
            st.code(meta["procedure"]["cypher"], language="cypher")
            show("<div class='flex flex-wrap items-center gap-1.5 text-[.8rem]'><span class='font-bold text-sub'>선행 과제 사슬</span>"
                 + f"<span class='text-muted'>{icon('fa-arrow-right')}</span>".join(pill(x, "brand") for x in meta["procedure"]["chain"]) + "</div>")
    if meta.get("tool"):
        with st.container(key="card_tool"):
            show(card_head("개인화 도구 결과", "fa-calculator", pill("입사일·고용 상태는 토큰 클레임에서", "outline"), "honey"))
            st.json(meta["tool"], expanded=2)
    if meta.get("issues"):
        show(callout("info", "인용 검증 이슈", esc(" / ".join(meta["issues"]))))


# ======================================================================= ⑤ 품질·운영
def ops_page() -> None:
    r = api("GET", "/eval/report")
    if r.status_code == 200:
        rep = r.json()
        s, c = rep["summary"], rep["compare"]
        gate_ok = s["quality_gate"]["all_pass"]
        show(kpis([kpi("fa-bullseye", "골든셋", f"{s['passed']} / {s['golden_size']}", "정상·다단계·근거없음·권한·형식", "brand"),
                   kpi("", "품질 게이트", "전체 통과" if gate_ok else "미달 있음", "Ragas 4지표 0.85 이상",
                       visual=stamp("통과" if gate_ok else "미달", "#12A594" if gate_ok else "#E5484D", 50, -10)),
                   kpi("fa-eye-slash", "권한 밖 유출", f"{s['leak_count']}건", "속성별 탐침 8 + 골든셋", "coral"),
                   kpi("fa-bolt", "응답 p95", f"{s['latency_ms']['p95']}ms", "모의 모델 · 기준일 고정 평가", "cobalt")]))
        show("<div class='mb-4 grid grid-cols-2 gap-3 xl:grid-cols-4'>" + "".join(
            gauge(lbl, s[k]) for k, lbl in (("faithfulness", "Faithfulness"), ("answer_relevancy", "Answer relevancy"),
                                            ("context_precision", "Context precision"), ("context_recall", "Context recall"))) + "</div>")
        with st.container(key="card_cmp"):
            show(card_head("비교 실험", "fa-flask", pill("Day028 · 030 · 032 · 038 · 042", "outline"), "grape"))
            t1, t2, t3, t4 = st.tabs(["검색 방식", "임베딩·리랭킹", "청킹", "절차 그래프 판단"])
            t1.dataframe(pd.DataFrame(c["retrieval"]).T, width="stretch")
            t2.dataframe(pd.DataFrame(c["embedding"]).T, width="stretch")
            t2.caption(f"리랭킹 MRR {c['rerank']['before']} → {c['rerank']['after']}")
            t3.dataframe(pd.DataFrame(c["chunking"]).T, width="stretch")
            gr = c["graphrag"]
            t4.dataframe(pd.DataFrame(gr["chain"]).rename(columns={"question": "질문", "search_only": "검색만", "procedure_graph": "절차 그래프", "route": "경로"}),
                         hide_index=True, width="stretch")
            t4.caption(("도입 권장 · " if gr["decision"]["use"] else "보류 · ") + " / ".join(gr["decision"]["reasons"]))
        cal = rep["calibration"]
        with st.container(key="card_cost"):
            show(card_head("비용과 평가자 보정", "fa-coins", pill("Day039 · Day042", "outline"), "honey")
                 + f"<p class='mb-3 mt-0 text-[.8rem] leading-relaxed text-sub'>사람 평가자 2명 kappa {cal['human_kappa']} · 모의 judge 기준값 "
                 f"{cal['best_threshold']}에서 사람 라벨과 kappa <b class='text-ink'>{cal['judge_kappa']}</b> · 평가 질문의 프롬프트 예시 중복 "
                 f"{len(rep['eval_leakage'])}건 · 질문당 원가와 월 3,000건 추정(원)</p>")
            st.dataframe(pd.DataFrame(c["cost"]).T.rename(columns={"per_q": "질문당", "monthly": "월", "monthly_cached": "캐시 30% 적중"}), width="stretch")
            with st.expander("문항별 결과", icon=":material/table_rows:"):
                st.dataframe(pd.DataFrame([{k: row.get(k) for k in ("id", "category", "user", "question", "route", "refused", "pass")}
                                           for row in rep["rows"]]), hide_index=True, width="stretch")
    else:
        show(callout("info", "평가 리포트가 없어요", "<code>python -m eval.run_eval</code> 을 실행하면 생겨요."))
    hr_card()


def hr_card() -> None:
    with st.container(key="card_hr"):
        show(card_head("전체 신입 온보딩 현황 · 대화 감사", "fa-user-shield", pill("hr:admin", "grape", "fa-key"), "grape")
             + "<p class='mb-3 mt-0 text-[.8rem] leading-relaxed text-sub'>최소 권한 원칙: 로그인 때는 받지 않은 권한이에요. 필요할 때 인가 서버에 다시 요청해요(step-up). "
             "인사팀이 아니면 인가 서버가 발급하지 않아요.</p>")
        if st.button("신입 현황 열기", icon=":material/lock_open:"):
            ss.audit_try = True
        if not ss.audit_try:
            return
        r = api("GET", "/hr/onboarding")
        if r.status_code == 200:
            d = r.json()
            show(callout("ok", "열람 허용", "hr:admin 권한으로 조회했어요."))
            rows = [[f"<b class='text-ink'>{esc(n['name'])}</b>", esc(n["dept"]), pill(n["status"], "honey" if n["status"] == "수습" else "brand", dot=True),
                     f"<span class='font-num'>D+{n['day_n']}</span>",
                     f"<div class='flex items-center gap-2'>{ring(n['progress'], 30, 4, label='')}<span class='font-num'>{n['done']}/{n['total']}</span></div>",
                     esc(n["next"] or "-"), pill(", ".join(n["overdue"]), "coral") if n["overdue"] else "-"] for n in d["newbies"]]
            show(tbl(["이름", "부서", "상태", "입사", "진행", "다음 과제", "지연"], rows))
            act = pd.DataFrame(d["activity"])
            if not act.empty:
                act["last_active"] = (pd.to_datetime(act["last_active"], unit="s", utc=True).dt.tz_convert("Asia/Seoul")
                                      .dt.strftime("%m-%d %H:%M:%S"))
                st.dataframe(act.rename(columns={"user": "사용자", "turns": "대화 수", "refused": "거절", "recent_questions": "최근 질문",
                                                 "last_active": "마지막 활동(KST)"}), hide_index=True, width="stretch")
            auth_table(d.get("auth", []))
        elif r.status_code == 403:
            need = (r.json().get("detail") or {}).get("scope") or "hr:admin"
            show(callout("lock", "권한이 더 필요해요 · 403 insufficient_scope",
                         f"필요한 scope: <code>{esc(need)}</code><div class='mt-1 break-all font-mono text-[.7rem] text-sub'>"
                         f"WWW-Authenticate: {esc(r.headers.get('www-authenticate', '')[:150])}…</div>"))
            extra = " ".join(sorted(set(need.split()) - set(ss.oauth["scope"].split()))) or need   # 이번에 더 받는 scope
            with st.form("stepup"):
                pw = st.text_input(f"비밀번호 다시 입력 — {extra} 권한 상승(10분 유효)", type="password",
                                   placeholder=f"시연 모드 비밀번호 {DEMO_PASSWORD}" if DEMO else "")
                sent = st.form_submit_button(f"권한 상승 ({extra})", type="primary", icon=":material/verified_user:")
            if sent and step_up(need, pw):
                st.rerun()
        else:
            show(callout("info", f"조회 실패 · {r.status_code}", esc(r.text[:200])))


AUTH_EVENT = {"login": ("로그인", "brand"), "step_up": ("권한 상승", "grape"), "login_failed": ("실패", "honey"), "login_locked": ("잠금 중 시도", "coral")}


def auth_table(rows: list[dict]) -> None:
    """인가 서버가 남긴 로그인·권한 상승 기록(비밀번호·토큰은 남기지 않는다)."""
    show("<div class='mt-4 mb-1 text-[.86rem] font-bold text-ink'>로그인 · 권한 상승 기록 <span class='text-[.74rem] font-medium text-sub'>· 인가 서버</span></div>")
    if not rows:
        show("<div class='text-[.8rem] text-sub'>아직 기록이 없어요.</div>")
        return
    show(tbl(["시각", "아이디", "이벤트", "내용"], [
        [esc(x["ts"]), esc(x["user"]), pill(*AUTH_EVENT.get(x["event"], (x["event"], "gray"))),
         esc(x.get("scope", "")) + (pill("이번 실패로 잠김", "coral") if x.get("locked") else "")] for x in rows[:60]]))
