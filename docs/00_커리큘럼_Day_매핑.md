# 커리큘럼 Day 매핑 — buddypick

RAG 프로젝트(Day044~055) 전에 배운 Day002~043 기술을 이 프로젝트의 어느 코드에서 쓰는지 정리했습니다.
"검증" 열은 그 동작을 확인하는 테스트·평가 위치입니다. LangGraph·MCP 는 RAG 프로젝트 범위 밖이라 쓰지 않습니다.
buddypick 이 앞의 두 예시(stockpick-rag·carpick-rag)보다 깊게 다룬 Day 는 **굵게** 표시했습니다.

## 백엔드 · 인증 (Day002~022)

| Day | 주제 | buddypick 적용 | 코드 | 검증 |
|---|---|---|---|---|
| 002 | 비동기 Python | 문서 15종을 `asyncio.gather` + `to_thread` 로 병렬 파싱(HWP 압축 해제 포함) | `app/ingest/index.py` `build_async()` | 서버 기동 로그 `index_ready` |
| 003 | LLM API·tool use·캐싱 | 모의/실제 겸용 LLM, 개인화 도구 5종 정의(`TOOL_SPECS`)와 호출, 답변 캐시 | `app/answer/llm.py` `app/answer/tools.py` | `test_annual_leave_rules` `test_probation_and_eligibility` |
| 004 | 골든셋·비용 계산 | 답변마다 토큰·원화 비용, 골든셋 자동 채점 | `estimate_usage()` `eval/run_eval.py` | `eval/report.md` |
| 005 | AI 거버넌스·OWASP LLM | 동료 개인정보·규정 우회·법률 판단 거부, 토큰 버킷 | `app/answer/policy.py` | `test_refusals` |
| 006 | FastAPI 구조 | 단계별 패키지 `ingest/ search/ graph/ answer/ security/` | `app/` | - |
| 007 | DI·Pydantic v2 | `require(*scopes)` 의존성, 요청 스키마(질문·체크리스트 완료) 검증 | `app/main.py` | `test_validation_error` |
| 008 | SSE·WebSocket | `/chat/stream` SSE + `/ws/chat` WebSocket(첫 메시지 토큰 인증) | `app/main.py` | `test_sse_order` `test_websocket_chat` |
| 009 | OAuth 2.1 + PKCE | 미니 인가 서버: 인가 코드만, S256 필수, 코드 1회용 60초, redirect_uri 정확히 일치 | `app/security/aserver.py` `pkce.py` | `test_oauth.py` |
| 010 | OIDC·Rate Limit·구조화 로그 | id_token(nonce) 발급·검증, 사용자별 토큰 버킷, JSON 접근 로그 | `oidc.py` `ratelimit.py` `access_log` | `test_id_token_nonce_and_audience` `test_token_bucket_429` |
| 011 | PRM (RFC 9728) | `/.well-known/oauth-protected-resource`, 401 `WWW-Authenticate: resource_metadata=` | `app/main.py` | `test_prm_discovery_chain` |
| 012 | Resource Indicator (RFC 8707) | `resource=` → access_token `aud` 바인딩, 미등록 리소스 `invalid_target` | `aserver.py` | `test_authorize_rejections` |
| 013 | Confused Deputy 차단 | 다른 API용 토큰(aud 불일치)·id_token 을 access_token 자리에 넣기 거절 | `tokens.py` `oidc.py` | `test_auth_failures_six` |
| 014 | PostgreSQL + pgvector | `BUDDY_DATABASE_URL` 설정 시 청크 임베딩을 pgvector 에 맞춰 넣고 벡터 채널 순위를 SQL(코사인 거리)로 계산. 권한 필터는 '보이는 청크 ID' SQL 조건. 미설정·장애 시 인메모리 코사인으로 자동 대체(두 경로 결과 동일 — 검증됨) | `app/search/pgstore.py` `retriever.vector_channel()` | `test_pgstore.py` — pgserver 임시 Postgres 로 실DB 왕복, Neon 등 실서비스 연결은 미검증 |
| 015 | Redis 대화·캐시 | 대화 기록 30분 TTL, **(사용자, 질문)** 답변 캐시(개인화 답변 분리), 체크리스트 완료 SET. URL 없거나 연결 실패면 메모리 | `app/answer/memory.py` | `test_session_ttl` `test_cache_is_per_user` |
| 016 | Scope challenge·Step-up | 인사팀은 로그인 때 `hr:admin` 을 받지 않고, 전체 신입 현황을 열 때 403 힌트로 권한 상승. 인사팀이 아니면 인가 서버가 거절 | `/hr/onboarding`, 화면 `bp_pages.hr_card()` · `bp_client.step_up()` | `test_stepup_hr_admin` `test_stepup_scope_is_issued_only_to_hr` |
| 017 | OBO | **해당 없음** — 하위 서비스 호출이 없음 | - | - |
| 019 | Neo4j·compose healthcheck | 절차 그래프 모델(Task·Dept·Topic). `NEO4J_URI·USER·PASSWORD` 설정 시 AuraDB 등에 MERGE 로 동기화하고 선행 사슬(`REQUIRES*1..`)·이웃 조회를 Cypher 로 실행, 미설정·장애 시 인메모리 탐색으로 자동 대체. MERGE 스크립트 내보내기, compose healthcheck | `app/graph/procedure.py` `app/graph/neo4jstore.py` `docker-compose.yml` | `test_neo4jstore.py`(가짜 드라이버 연동·대체 경로) `test_cypher_export` — 실서버 왕복·Docker 실행은 미검증 |
| 020 | Streamlit 채팅 UI | '온보딩 메트로' 레이아웃: 랜딩(개찰구 사원증 로그인), 상단 고정 노선 안내판, 사이드바 메뉴 = `st.radio`(Font Awesome 아이콘), 채팅·도우미 레일, 세로 노선도 체크리스트. Tailwind 반응형 | `ui/app.py` `ui/bp_*.py` | 화면 캡처 12장 (1600×1000) |
| 021 | 백엔드 통합 | 인가 서버 + 리소스 API + 화면을 한 컨테이너에서 자식 프로세스로 기동 | `boot_api()` | 클라우드 배포 |
| 022 | 인증 실패 6종 | 없음·형식 오류·서명 위조·만료·aud 불일치·iss 불일치 → 401 | `tests/test_api.py` | `test_auth_failures_six` |

## 문서 인입 (Day023~029)

| Day | 주제 | buddypick 적용 | 코드 | 검증 |
|---|---|---|---|---|
| 023 | 프롬프트 CoT·Few-shot·ReAct | 시스템 프롬프트(버디 페르소나) + Few-shot + CoT 지시, 계획 단계의 생각→행동→관찰 기록('답변 과정' 탭) | `llm.py` `service.py` | 화면 '답변 과정' |
| 024 | 공통 Element 스키마 | 7개 파서가 같은 `Element(kind, heading, text, acl, meta)` 를 돌려줌 | `app/ingest/parsers.py` | `test_hwpx_docx_csv` |
| **025** | **HWP·HWPX** | **HWP 5.0 바이너리**: OLE → FileHeader(서명·버전·암호/배포용 비트) → raw deflate → 레코드(TagID·Level·Size, 0xFFF 확장) → 제어 문자(1/8 WCHAR) → 'tbl ' 아래 셀 주소로 표 복원 → PrvText 대체. HWP 3.0 감지. 작성기(CFB v3)로 왕복 테스트. HWPX 는 '제n조' + 표 | `app/ingest/hwp.py` `data/hwp_writer.py` `parse_hwpx()` | `test_hwp_*` 4개 (+ 실제 HWP 6개로 구조 확인) |
| 026 | DOCX·XLSX·CSV·HTML | DOCX 제목 스타일=구역·표=행, XLSX 시트·행, CSV(BOM 처리), FAQ 게시판 HTML | `parse_docx/xlsx/csv/html()` | `test_hwpx_docx_csv` |
| 027 | 스캔 OCR | **해당 없음** — 온보딩 문서는 원본 전자 문서. OCR 폴백은 carpick-rag 에서 다룸 | - | - |
| 028 | 청킹 4종 | fixed·recursive·semantic·parent-child 구현과 hit@1 비교 | `app/ingest/chunking.py` `eval/compare.py` | 리포트 '청킹 전략 비교' |
| 029 | 개인정보 마스킹·메타데이터 | 주민번호·계좌·휴대전화·이메일 마스킹(조사 앞에서도), 내선은 보존, 청크 메타데이터(주제·정책·원본 위치·HWP 버전) | `masking.py` `Chunk` | `test_mask_pii_with_trailing_particle` `test_no_raw_pii_in_index` |

## 검색 · 권한 · 그래프 (Day030~038)

| Day | 주제 | buddypick 적용 | 코드 | 검증 |
|---|---|---|---|---|
| 030 | 임베딩 비교·쿼리 재작성 | 해시 임베딩 3종(word·bigram·사내 동의어), 바꿔 말한 질문 8개로 recall@k. 질문 표현 → 문서 표현 동의어 확장('급여일' → '급여 지급') | `embedding.py` `domain.expand_query()` | 리포트 '임베딩 비교' |
| 031 | 하이브리드 Vector+BM25+Graph | 세 채널 순위를 RRF 로 결합, 그래프 채널은 절차 그래프의 과제·주제 관계 | `app/search/retriever.py` | `test_graph_channel_pulls_checklist_row` |
| 032 | 리랭킹 | 교차 점수 리랭커(핵심어·벡터·주제 일치), 전후 MRR | `rerank_score()` | `test_rerank_prefers_same_topic`, 리포트 MRR |
| **033** | **문서 단위 권한** | 역할 대신 **속성 정책**(`본부=개발본부`, `직급>=팀장`, `인사팀`)을 매니페스트에 | `app/domain.py` `data/manifest.json` | `test_policy_parse_and_evaluate` `test_visible_docs_per_person` |
| **034** | **구역 단위 권한** | MD 는 `<!-- acl: -->`, HWP·DOCX 는 매니페스트 `section_acl`. 구역 정책은 문서 정책에 AND — 구역이 문서보다 넓어질 수 없음 | `index.py` `section_policy()` | `test_section_policy_inside_visible_doc` `test_section_acl_from_manifest` |
| 035 | 거부 정책·인용 무결성 | 근거 없음(+담당자 연결)·개인정보·우회·법률 거부, 위조 번호·미지지 문장·**출처에 없는 숫자** 검출 | `policy.py` `service._no_evidence()` | `test_citation_integrity` `test_owner_route_and_handoff_on_no_evidence` |
| 036 | GraphRAG 1 — 그래프 모델링 | 체크리스트 '선행 과제'·'담당' 열과 담당자 명단에서 Task·Dept·Topic 과 REQUIRES·OWNED_BY·HANDLED_BY 관계 추출, 관계마다 근거 청크 | `app/graph/procedure.py` `build_graph()` | `test_prerequisite_chain` |
| 037 | GraphRAG 2 — 그래프 질의·공유 ID | 선행 과제 사슬 탐색(`REQUIRES*1..`)을 답변 경로로, 근거 청크 ID 를 출처 번호로. 보이는 근거 관계만 따라감 | `prerequisites()` `service._procedure_route()` | `test_procedure_route_uses_checklist_state` |
| 038 | GraphRAG 평가·사용 판단 | 사슬 질문을 검색만 쓸 때 vs 절차 그래프로 풀 때 핵심어 포함률 비교 + 도입 판단표 | `graphrag_compare()` | 리포트 '절차 그래프 도입 판단' |

## 평가 (Day039~043)

| Day | 주제 | buddypick 적용 | 코드 | 검증 |
|---|---|---|---|---|
| 039 | 골든셋 25문항·평가자 보정 | 유형 할당(정상10·다단계4·근거없음4·권한4·형식3) 검사, 사람 평가자 kappa, 모의 judge 기준값 보정, 평가 질문-프롬프트 중복 검사 | `eval/golden.jsonl` `calibration.jsonl` `run_eval.py` | `test_golden_gate_and_leakage` |
| 040 | Ragas 4지표 | faithfulness·answer relevancy·context precision·recall 을 같은 정의로 오프라인 계산 | `eval/ragas_lite.py` | 리포트 |
| 041 | 지식 인프라 통합·유출 0건 | 문서 15종·청크 126개 정책 포함 색인, 속성별 유출 탐침 8종 + 골든셋 금지 문서·구역 검사 | `LEAK_PROBES` | `leak_count == 0` |
| 042 | 검색·권한·비용 비교 | 검색 방식 4종, 모델별 질문당 원가·월 추정·캐시 효과 | `compare.py` | 리포트 |
| 043 | 품질 게이트 0.85 | 4지표 모두 0.85 이상이어야 통과 | `quality_gate` | `test_golden_gate_and_leakage` |

## 정직하게 밝히는 단순화

| 항목 | 이 프로젝트 | 실제 서비스라면 |
|---|---|---|
| 벡터 저장소 (Day014) | 기본 인메모리. `BUDDY_DATABASE_URL` 설정 시 PostgreSQL + pgvector — 연결 실패 시 인메모리로 자동 대체 (실서비스·Neon 연결은 미검증) | PostgreSQL + pgvector (상시) |
| 그래프 DB (Day019) | 기본 인메모리 절차 그래프. `NEO4J_URI` 등 설정 시 Neo4j 에 동기화·Cypher 질의 — 연결 실패 시 인메모리로 자동 대체 (실서버 왕복 미검증) | Neo4j(AuraDB) (상시) |
| 임베딩·리랭커 (Day030·032) | 해시 임베딩·규칙 리랭커 | 한국어 임베딩 모델·cross-encoder |
| HWP 작성기 | 파서가 읽는 구조만 생성 — 한컴오피스에서 열리는지 미검증 | 실제 한글에서 저장한 원본 문서 |
| 사용자 속성 원장 | 인가 서버 안의 시연 계정 4명 | 인사 시스템(HR) 연동 · SCIM |
| OAuth 로그인 화면 (Day009) | 화면 서버가 사용자 에이전트를 겸함 | 브라우저가 인가 서버 로그인 페이지로 이동 |
| 시연 신입 입사일 | 오늘 기준 상대 날짜(김모란 49일 전) · 테스트는 `BUDDY_TODAY=2027-04-20` 고정 | 인사 시스템의 실제 입사일 |
