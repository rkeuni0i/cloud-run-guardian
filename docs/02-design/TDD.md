# 기술 설계서 (TDD / RFC) · 계층형 보안 에이전트

| 항목 | 내용 |
|---|---|
| 상태 | 승인·구현됨 (Phase 0~4, Phase 5 코드) · 2026-12-02 |
| 리뷰 | 설계 결정은 기획안 17장에서 사용자가 결정, 개별 근거는 [ADR](../03-development/adr/) |
| 관련 | [PRD](../01-planning/PRD.md) · [아키텍처](architecture.md) · [시퀀스](sequence-diagrams.md) · [API](API.md) · [ERD](ERD.md) |

---

## 1. 요약

Cloud Run 보안 점검·개선을 **LangGraph 계층형 에이전트**로 구성합니다. 관리자 에이전트가 요청을 해석해 위험 담당 5개에게 병렬로 점검을 맡기고, 질문은 지식 답변 에이전트로, 개선 요청은 권한변경 에이전트로 넘깁니다. **사실 판정·명령 생성·실행은 코드**, **해석·설명은 LLM**, **변경 승인은 사람**이 합니다.

## 2. 목표와 비목표

- 목표: 체크리스트 31개 자동 판정, 승인된 변경만 정확히 실행, 모든 결정 기록, 승인된 지식으로 답변, 사용자별 권한·데이터 분리.
- 비목표: 승인 없는 변경, 임의 명령 실행, 조직 범위 변경, 1인 환경에서 '높음' 실행, 다중 서버 확장(Phase 7 전).

## 3. 설계

### 3.1 그래프 구성

| 그래프 | 파일 | 노드 | 핵심 |
|---|---|---|---|
| ① 관리자 | `agents/graph.py` | `supervisor`(해석·자원 수집·배분·통합·답변) ⇄ 위험 담당 ×5 (Send 병렬) · `qa_agent` · `permission_change_agent` | 하위는 고정 엣지로 항상 `supervisor`에게 복귀, 관리자 차례 상한 12 + recursion_limit |
| ② 위험 담당 ×5 | `agents/risk/base.py` | `load_checklist_items` → `run_check_tools`(코드) → `interpret`(LLM) → `write_review` | 자기 영역 툴만 (`tools/registry.py`) |
| ③ 권한변경 | `agents/permission_change/graph.py` | intake → policy_check → impact_preview → security_review → approval_gate(interrupt) → second_approval → freshness_check → executor → verifier → rollback → record_audit | 변경 요청마다 별도 thread, SQLite 체크포인터 |
| ④ 지식 답변 | `agents/qa/graph.py` | understand_question → kb_retrieve → relevance_check → answer_from_kb / redact_for_search → web_search → compose_answer → save_candidate | 설정 변경 툴 없음 |

### 3.2 사용자 컨텍스트 전파

로그인 사용자는 `ctx.Principal(user_id, email, is_admin, runner_for, auth_at)`로 표현하고 **contextvar**(`guardian/context.py`)에 담습니다.
ASGI 미들웨어가 요청마다 설정·복원하고, FastAPI 스레드풀과 LangGraph 노드 안에서도 같은 값을 읽습니다. 저장소 키(`scope_key()`), 요청자(`actor()`), gcloud 실행기(`runner_for(token)`)가 모두 여기서 나옵니다.

- 대안: 모든 함수에 `user` 인자 전달 → 에이전트 그래프 상태까지 바꿔야 해서 기각.
- 주의: 코드가 직접 요청자 문자열을 넣으면 컨텍스트를 무시하게 됨 → 실제로 `requester="user"` 버그가 있었고 회귀 테스트로 고정(`test_auth`).

### 3.3 사용자 권한으로 조회 (REST 직접 · 2026-12-02~)

`TokenRest.runner_for(token)` → `RestRunner`: 같은 Google API 를 HTTPS 로 직접 부르고 gcloud `--format=json` 과 같은 모양으로 돌려줍니다. GET 만(이름만 POST 인 `getIamPolicy`·`getEffectiveOrgPolicy` 예외), `*.googleapis.com` 만, 값 형식 검사 후 URL 에 넣기, 토큰은 헤더로만. 로컬 모드는 PC gcloud 토큰을 한 번 받아 45분 재사용합니다. 아래는 이전 방식(`GUARDIAN_RUNNER=gcloud` 로 되돌릴 때)입니다. [ADR-0009](../03-development/adr/0009-rest-reader.md)

#### 이전 방식: 사용자 권한으로 gcloud 실행

`TokenGcloud.runner_for(token)`: 빈 `CLOUDSDK_CONFIG` + `CLOUDSDK_AUTH_ACCESS_TOKEN_FILE`(호출마다 임시 파일, 끝나면 삭제). PC의 gcloud 로그인 계정과 섞이지 않고, 토큰이 명령줄·환경변수 값에 노출되지 않습니다. 조회 명령은 읽기 전용 허용 목록만 통과합니다.

### 3.4 실행 (Phase 5)

| 단계 | 장치 |
|---|---|
| 실행 여부 | `--execute <프로젝트>` + `--execute-kinds`(기본 방화벽 로그·API 켜기) + 데모 아님 + 위험도 '높음' 아님 |
| 승인 | 영향 확인·사유 + spec_hash + 최근 30분 로그인 + 승인자 본인 IAM 역할(`APPROVER_ROLES`) |
| 명령 | 카탈로그 템플릿에서 코드가 생성, `WRITE_COMMANDS`만, 금지 플래그 차단, `--impersonate-service-account` 강제, `shell=False`, 시간 제한 |
| 검증 | verifier가 같은 점검 툴 재실행: 상태 지문 변경 + 대상 위반 해소 |
| 실패 | 승인 화면에 보여 준 롤백 단계만 실행, 그 밖은 새 변경 요청 |

### 3.5 지식 검색

글자 n-gram(`char_wb`, 2~3글자) TF-IDF + 코사인 유사도, 기준점 0.17, 상위 3개 → LLM 적합성 확인. LLM이 없으면 엄격 기준점 0.7 + 의도 규칙.
평가 87문항(정답 64 · 함정 23)으로 측정: **100% / 0%**. 임베딩 검색은 [ADR-0003](../03-development/adr/0003-tfidf-retrieval.md) 조건이 오면 도입.

### 3.6 감사 기록 해시 체인 v2

`content_hash = sha256(at, actor, action, cr_id, detail)`, `hash = sha256(prev_hash, content_hash)`. 탈퇴 시 내용(actor·detail·cr_id)만 지우고 `content_hash`를 남겨 체인이 깨지지 않습니다. v1 행은 내용으로 다시 계산해 검증합니다. [ADR-0006](../03-development/adr/0006-audit-hash-chain-v2.md)

## 4. 대안 비교 (주요 결정)

| 결정 | 선택 | 기각한 대안 | 이유 | ADR |
|---|---|---|---|---|
| 관리자 구현 | StateGraph 직접 | langgraph-supervisor | 하위 직접 호출 금지·변경 경로 규칙을 코드로 강제 | 0001 |
| 위험 담당 동작 | 코드가 툴 전부 실행, LLM 해석만 | ReAct(LLM이 툴 선택) | 빠르고 싸고, 판정이 LLM에 흔들리지 않음 | 0002 |
| 지식 검색 | TF-IDF 글자 n-gram | 임베딩·BM25·하이브리드 | 설치·비용 없음, 평가 목표 달성 | 0003 |
| 사용자 권한 | Google OAuth 읽기 전용 토큰 | 서버 ADC 하나로 모두 조회 | 사용자별 권한 분리, 남의 프로젝트 차단 | 0004 |
| 변경 권한 | 전용 서비스 계정 가장 | 사용자 토큰으로 직접 변경 | 최소 권한, 감사 로그에 위임 정보, 키 파일 없음 | 0005 |
| 감사 기록 | 해시 체인 v2 (내용·체인 분리) | v1 그대로 / 탈퇴해도 안 지움 | 파기 의무와 위·변조 확인 둘 다 | 0006 |
| 회원 식별 | HMAC 가명 번호, 이메일 미저장 | 이메일 저장 | 최소 수집, 유출 시 피해 축소 | 0007 |

## 5. 위험과 대응

| 위험 | 가능성 | 대응 |
|---|---|---|
| LLM 환각으로 잘못된 변경 | 중 | LLM은 명세만, 방향 판정·명령은 코드, 자원 이름은 실제 목록과 대조 |
| 승인 후 상태 변화 (TOCTOU) | 중 | spec_hash · 만료 · 최신성 확인 |
| 실행 계정 권한 과다 | 낮음 | 역할 2개만, 실행 종류 2개만 기본 |
| 세션·쿠키 혼선 | 발생함 | 같은 호스트 다른 포트 서버가 쿠키를 덮어씀 → 쿠키 이름에 포트 ([장애 보고서](../05-operations/POSTMORTEM-2026-12-02-session-cookie.md)) |
| 서버 메모리 상태 유실 (세션·분석·대화) | 중 | 재시작 시 다시 로그인·분석. Phase 7에서 외부 저장소 |
| Vertex AI 비용 | 낮음 | 기본 flash 모델, 평가는 수동 실행, 호출 수 기록 예정 |

## 6. 테스트 전략

자동 346개(`pytest`): 규칙·점수·툴 31개(가짜 gcloud)·REST 실행기(가짜 HTTP)·에이전트 배분·툴 격리·승인 정책·실행기·인증·지식 답변·LLM 설정·LLM 사용량 기록·프롬프트 인젝션(지시를 따르는 가짜 모델)·평가 회귀 게이트. CI 는 지식 답변 평가 지표를 기준선과 비교(`kb eval --gate`, ADR-0013). 화면은 수동 시나리오 + 브라우저 자동 확인. 상세: [TEST-CASES.md](../04-test-release/TEST-CASES.md)

## 7. 열린 문제

1. 실행 계정 가장 권한 부여 방법 (프로젝트 수준 tokenCreator + IAM 조건) — 사용자 승인 필요
2. 변경 완료 후 담당 재점검 → 점수·체크리스트 자동 갱신
3. LLM 호출 수·토큰 기록, 관리자 배분 결정 감사 기록
4. 관리자 대화 thread를 SQLite 체크포인터로 (재시작 후에도 "1-2 고쳐 줘" 이어 가기)
