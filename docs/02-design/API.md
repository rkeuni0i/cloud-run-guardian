# API 명세서

- 기준: 2026-12-09 · 로그인 모드(`--oauth-client`) 기준 43개 경로 · 48개 동작
- **기계용 명세**: [openapi.json](openapi.json) — 코드에서 자동 생성(OpenAPI 3.1). 다시 만들기: [아래 6절](#6-openapijson-다시-만들기)
- 서버 실행 중에는 FastAPI 기본 문서 `/docs`는 **꺼져 있습니다**(공격 표면 축소). 명세는 위 파일로 봅니다.

## 1. 공통 규칙

| 항목 | 규칙 |
|---|---|
| 인증 | 세션 쿠키 `guardian_sid_{포트}` (HttpOnly · SameSite=Lax). 없으면 `/api/*` → **401** `{"detail":"로그인이 필요해요."}`, 화면 → 303 `/login` |
| 가입 대기 | 만 14세 미만 확인 전 → **403** (가입·내 정보·로그아웃만 허용) |
| CSRF | 상태를 바꾸는 요청(POST·DELETE)은 헤더 `X-CSRF-Token` (값: `GET /api/csrf`) + 같은 Origin. 없으면 **403** |
| 최근 로그인 | 민감 작업은 로그인 후 30분 이내만. 아니면 **401** `{"detail":{"message":"…","code":"reauth"}}` → 화면이 "다시 로그인" 링크 표시 |
| 관리자 | `--admins` 이메일만. 아니면 **403** |
| 데이터 범위 | 분석 결과·변경 요청·대화는 **로그인 사용자 본인 것만**. 남의 ID는 404 |
| 오류 형식 | `{"detail": "한국어 메시지"}` (입력 검증 실패는 FastAPI 422 형식) |
| 스트리밍 | `text/event-stream`, 한 줄에 JSON 하나: `data: {"type": "...", ...}` |
| 로컬 모드 | `--oauth-client` 없으면 인증·회원·관리자 API가 없고 모든 요청이 PC 사용자 권한 |
| 공개 데모 모드 | `--demo-only`: 로그인·관리자·지식 후보·업로드·계정 경로(`/admin` `/api/admin` `/api/kb/candidates` `/api/analyze/upload` `/account` `/api/me` `/login` `/auth/` `/signup` `/logout`) → **404**. 그 밖은 익명 쿠키 `guardian_demo`(6시간) 방문자별로 데이터 범위 분리, 조회는 가짜 데이터, 실행은 드라이런만 |

## 2. 점검·분석

| 메서드 · 경로 | 요청 | 응답 · 설명 |
|---|---|---|
| `GET /api/info` | — | 서버 설정: 기본 프로젝트 · 업로드 한도 · LLM 사용·모델 · 로그인 사용자·관리자 여부 · 지식베이스 항목 수·검색 사용 여부 · `demo_only`(공개 데모 모드) |
| `GET /api/projects` | — | 사용자 권한으로 접근 가능한 프로젝트 목록 |
| `GET /api/services?project=` | — | 프로젝트의 Cloud Run 서비스 `{items:[{name, region}]}` (2분 캐시) |
| `POST /api/analyze/project` | `ProjectIn {project*(≤30), public[], service?}` | 분석 결과: 그래프 3종 · 점수 · 서비스 요약 · `analysis_id`. 목록에 없는 프로젝트 400 |
| `POST /api/analyze/upload` | multipart `files[]`, `paths[]`, `public` | 업로드한 gcloud 설정 파일로 분석 (디스크 저장 없음, 너무 많으면 413) |
| `POST /api/analyze/demo` | — | 데모 데이터 분석 |
| `POST /api/analyze/rerun` | `RerunIn {analysis_id*, public[]}` | 공개 지정 바꿔 다시 판정. 만료 시 404 |
| `POST /api/chat` | `ChatIn {message(≤500), focus?, analysis_id?, history[], …}` | 챗봇 답변 블록 `[{type: text\|qa\|commands\|suggestions\|error, …}]` (LLM 실패 시 규칙 기반). LLM 모드에서 지식 질문만 했으면 `qa` 블록만 올 수 있음(`text` 없음) |

## 3. 에이전트·변경 요청

| 메서드 · 경로 | 요청 | 응답 · 설명 |
|---|---|---|
| `POST /api/agent/run` | `AgentIn {request*(≤500), project?, public[], thread_id?, demo, service?}` | **SSE**. `progress`(진행률·담당 상태) · `error` · `result`(통합 보고서·변경 요청 ID·`service`). `service`: `""` 전체 서비스 · 이름이면 그 Cloud Run 서비스 관련 항목만(서비스 형식 아니면 400) · 생략하면 같은 대화의 이전 범위 |
| `POST /api/changes/{id}/rereview` | — (CSRF) | 승인 대기 요청을 **지금 클라우드 설정으로 다시 검토** (보안 방향·영향·위험도·명령 새로, 조회만). 이전 승인 무효, 새 `spec_hash` 로 다시 승인. 승인 대기가 아니면 409 |
| `POST /api/changes/{id}/recheck` | — (CSRF) | 실행이 끝난 요청(완료·실패·되돌림·명령만)을 **지금 상태로 그 항목 다시 점검** (조회만). `recheck: {status: pass\|fail, back_to_before, note, evidence}` · 감사 기록 `recheck`. 그 밖의 상태는 409 |
| `POST /api/changes` | `CreateIn {item_id?("1-2"), request?, project?, thread_id?, demo}` | 변경 요청 생성 → 승인 대기까지 진행. 둘 다 없으면 400 |
| `GET /api/changes?group=` | group: `pending`·`in_progress`·`done`·`closed` | 본인 요청 목록 + 그룹별 개수 + `execution`(실행 방식) |
| `GET /api/changes/{cr_id}` | — | 상세: 명세·검토·영향·승인 기록·`will_execute`·`execution_plan` |
| `POST /api/changes/{cr_id}/decision` | `DecisionIn {decision*(approve\|reject\|hold), reason(≤500), spec_hash*, impact_ack}` | 결정 → thread 재개. 해시 불일치·만료 409, 실제 실행인데 역할 없음 403, 오래된 로그인 401 reauth |
| `GET /api/changes/{cr_id}/events` | — | **SSE** 실행 진행 |
| `GET /api/audit?cr_id=&limit=` | — | 감사 기록 + 해시 체인 검증 결과. 로그인 모드에서는 **관리자만** (요청 하나는 요청자도) |

## 4. 지식 답변·지식베이스

| 메서드 · 경로 | 요청 | 응답 · 설명 |
|---|---|---|
| `POST /api/qa/ask` | `AskIn {question*(≤500), finding?, change_id?}` | `{answer, source: kb\|web\|none, citations, badge, candidate_id?}` |
| `GET /api/kb/entries?category=` | — | 항목 목록 (질문 표현·사용 횟수·마지막 사용) |
| `GET /api/kb/entries/{entry_id}` | — | 항목 본문·파일 위치 |
| `GET /api/kb/validate` | — | 관리자: 지식베이스 전체 검증 결과 |
| `POST /api/kb/candidates` | `LeaveIn {question*}` | "관리자에게 질문 남기기" |
| `GET /api/kb/candidates?status=` | pending·held·approved·rejected | 관리자: 후보 목록 (질문 횟수 순) |
| `GET /api/kb/candidates/{cid}` | — | 관리자: 후보 상세 |
| `POST /api/kb/candidates/{cid}/preview` | `PreviewIn {edits?}` | 관리자: 수정본을 저장하지 않고 미리보기·검증 (문제는 `issues`) |
| `POST /api/kb/candidates/{cid}/decision` | `DecisionIn {decision*(approve\|approve_edited\|hold\|reject), reason, edits?}` | 관리자 + 최근 로그인: 승인 시 Markdown 생성·인덱스 갱신. 검증 실패 400 `{message, issues}` |

`EditsIn`: `id, title, questions[], answer, risk_area, tags[], sources[{title, url(https://)}]`

## 5. 인증·회원·관리자 (로그인 모드)

| 메서드 · 경로 | 요청 | 응답 · 설명 |
|---|---|---|
| `GET /api/csrf` | — | `{token}` |
| `GET /login` · `GET /signup` · `GET /account` · `GET /admin` · `GET /privacy` · `GET /terms` | — | 화면 (HTML) |
| `GET /auth/google?next=` | — | 303 → Google (state·nonce·PKCE) |
| `GET /auth/callback?state&code&error` | — | 토큰 교환·검증 → 303 `/` 또는 `/signup` |
| `GET /` (로그인 모드) | — | 관리자 계정은 303 → `/admin` (점검 화면은 사용자용). 로컬 모드는 그대로 점검 화면 |
| `GET /api/signup` | — | 가입 대기 정보 (만료 시 401) |
| `POST /api/signup` | `SignupIn {agree_privacy, agree_terms, agree_collect, ack_ai, age_14_plus, guardian?{name, contact, agree}}` | 필수 동의 빠짐·나이 미선택 400 |
| `POST /api/signup/cancel` | — | 가입 취소 + Google 토큰 철회 |
| `POST /logout` | — | 세션 삭제 + 토큰 철회 |
| `GET /api/me` | — | 내 정보 (가명 번호·상태·동의 버전) |
| `DELETE /api/me` | `DeleteIn {confirm*: "탈퇴"}` | 실제 파기 보고 `{erased:{…}}` + `Clear-Site-Data` |
| `GET /api/admin/summary` | — | 개요: 회원·대기·설정 경고 |
| `GET /api/admin/llm-usage?days=7` | `days` 1~90 | LLM 호출 기록 요약 `{days, total, by_purpose{용도: {calls, errors, search_calls, input_tokens, output_tokens, thinking_tokens, ms_p50, ms_p95, cost_usd, unpriced}}, since, pricing}`. 비용은 추정(USD). 공개 데모에서는 404 |
| `GET /api/admin/guardians` | — | 확인 대기 (연락처 가림) |
| `POST /api/admin/guardians/{user_id}/reveal` | — | 연락처 원문 (감사 기록) |
| `POST /api/admin/guardians/{user_id}/verify` | `GuardianVerifyIn {method*(phone\|email\|in_person\|document\|other), note}` | 확인 → active |
| `POST /api/admin/guardians/{user_id}/reject` | `ReasonIn {reason*}` | 거절 → 계정 파기 |
| `GET /api/admin/users/{user_id}` | — | 회원 열람 (감사 기록) |
| `DELETE /api/admin/users/{user_id}` | `AdminEraseIn {reason*, confirm*: "파기"}` | 관리자 파기 (최근 로그인) |

## 6. openapi.json 다시 만들기

```powershell
cd guardian
python -c "import json; from guardian.web.app import create_app; from guardian.web.accounts import AccountStore; from guardian.web.auth import AuthConfig, GoogleOAuth; from guardian.tools.demo import DemoRunner; app = create_app('demo-project', runner_factory=lambda p: DemoRunner(), auth=AuthConfig(oauth=GoogleOAuth('x', 'x', 'http://127.0.0.1:8765/auth/callback'), admins=frozenset()), accounts=AccountStore(':memory:', secret=b'doc')); json.dump(app.openapi(), open('docs/02-design/openapi.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)"
```

API를 바꾸면 이 명령으로 파일을 갱신하고 이 문서의 표도 맞춰 주세요.
