# ERD · 테이블 명세서

- 저장소: SQLite 파일 하나 (`data/guardian.db`, 환경변수 `GUARDIAN_DB`로 변경). 연결마다 `PRAGMA secure_delete = ON`(지운 행이 빈 페이지에 남지 않게).
- 지식베이스 **원본은 DB가 아니라 Markdown 파일**(`knowledge_base/entries/**/*.md`)입니다. DB의 `entry_id`는 파일의 `id`를 가리킵니다.
- 서버 메모리에만 있는 것(재시작하면 사라짐): 세션, 로그인 대기(10분), 분석 결과(사용자별 최근 20개), 관리자 대화 기억, 서비스 목록 캐시(2분), 자원 수집 캐시(3분).
- 테이블 사이 연결은 **외래 키 제약 없이 코드에서 지킵니다** (탈퇴 파기를 테이블별로 정확히 하기 위해).

## 1. ERD

```mermaid
erDiagram
  users ||--o{ change_requests : "requester = user_id"
  users ||--o{ approvals : "by = user_id"
  users ||--o{ kb_candidate_events : "actor = user_id"
  change_requests ||--o{ approvals : "cr_id"
  change_requests ||--o{ audit_log : "cr_id"
  change_requests ||--|| checkpoints : "thread_id"
  checkpoints ||--o{ writes : "thread_id"
  kb_candidates ||--o{ kb_candidate_events : "candidate_id"
  kb_candidates }o--o| KB_FILE : "entry_id (승인 후)"
  kb_usage }o--|| KB_FILE : "entry_id"

  users {
    TEXT user_id PK "u- + 32자리 (가명)"
    TEXT account_key UK "HMAC(Google sub)"
    TEXT status "active | pending_guardian"
    TEXT age_group "14_plus | under_14"
    TEXT privacy_version
    TEXT terms_version
    TEXT collect_version
    TEXT ai_notice_at
    TEXT guardian_name "만 14세 미만만"
    TEXT guardian_contact "만 14세 미만만"
    TEXT guardian_verified_at
    TEXT guardian_verify_method
    TEXT created_at
    TEXT last_login_at
  }
  change_requests {
    TEXT id PK "CR-YYYYMMDD-NNNN"
    TEXT project
    TEXT requester "user_id 또는 로컬 이름"
    TEXT change_type "허용 목록 13종"
    TEXT direction "improves | neutral | degrades"
    TEXT review "JSON"
    TEXT spec_hash
    TEXT status
    TEXT thread_id
    TEXT execution "JSON"
    TEXT verification "JSON"
  }
  approvals {
    INTEGER seq PK
    TEXT cr_id
    TEXT by
    TEXT decision "approve | reject | hold"
    TEXT spec_hash
    INTEGER impact_ack
    INTEGER step "1차 · 2차"
  }
  audit_log {
    INTEGER seq PK
    TEXT at
    TEXT actor
    TEXT action
    TEXT cr_id
    TEXT detail "JSON, 파기 시 NULL"
    TEXT content_hash "v2"
    TEXT prev_hash
    TEXT hash "체인 해시"
    TEXT erased_at "탈퇴 파기 시각"
  }
  kb_candidates {
    TEXT id PK "KC-YYYYMMDD-NNNN"
    TEXT question "내부 정보 제거"
    TEXT questions "JSON"
    TEXT answer
    TEXT sources "JSON"
    TEXT nearest_id
    REAL nearest_score
    INTEGER ask_count
    TEXT status "pending | held | approved | rejected"
    TEXT entry_id
  }
  kb_candidate_events {
    INTEGER seq PK
    TEXT candidate_id
    TEXT action
    TEXT actor
    TEXT detail "JSON"
  }
  kb_usage {
    TEXT entry_id PK
    INTEGER hits
    TEXT last_at
  }
  checkpoints {
    TEXT thread_id
    TEXT checkpoint_id
    BLOB checkpoint "LangGraph 상태"
  }
  writes {
    TEXT thread_id
    TEXT checkpoint_id
    TEXT channel
  }
  KB_FILE {
    TEXT id "Markdown 머리말 id"
  }
  llm_calls {
    INTEGER id PK
    REAL ts
    TEXT purpose "용도 (qa.relevance 등)"
    INTEGER input_tokens
    INTEGER output_tokens
  }
```

## 2. 테이블 명세

### users — 회원 (로그인 모드에서만) · `guardian/web/accounts.py`

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| user_id | TEXT | PK | `u-` + 무작위 32자리. 화면·감사 기록에는 앞 6자리만 |
| account_key | TEXT | NOT NULL, UNIQUE | `HMAC-SHA256(.guardian_secret, Google sub)` — 이메일은 저장하지 않음 |
| status | TEXT | NOT NULL | `active` / `pending_guardian`(만 14세 미만, 확인 전) |
| age_group | TEXT | NOT NULL | `14_plus` / `under_14` |
| privacy_version · privacy_at | TEXT | NOT NULL | 동의한 처리방침 버전·시각 (현재 `2026-12-01`) |
| terms_version · terms_at | TEXT | NOT NULL | 이용약관 동의 |
| collect_version · collect_at | TEXT | NOT NULL | 수집·이용 동의 |
| ai_notice_at | TEXT | NOT NULL | AI 생성 답변 고지 확인 |
| guardian_name · guardian_contact | TEXT | | 법정대리인 (만 14세 미만만) |
| guardian_consent_at · guardian_verified_at | TEXT | | 법정대리인 동의·관리자 확인 시각 |
| guardian_verify_method · guardian_verify_note | TEXT | | 확인 방법(phone·email·in_person·document·other)·메모 (나중에 추가된 컬럼) |
| created_at · last_login_at | TEXT | | |

### change_requests — 변경 요청 · `guardian/agents/permission_change/store.py`

| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | TEXT PK | `CR-20261202-0001` |
| created_at · updated_at | TEXT | ISO 시각 |
| project · demo | TEXT · INTEGER | 대상 프로젝트, 데모 데이터 여부 |
| source · requester · recommended_by · from_item | TEXT | 사용자/담당 추천, 요청자(로그인 회원 ID), 추천 담당, 체크리스트 항목 |
| change_type · label · request_text · reason | TEXT | 허용 목록 종류, 화면 이름, 원문, 사유 |
| target · spec | TEXT(JSON) | 대상 자원, 바꿀 설정(현재값 → 목표값) |
| direction | TEXT | 코드 판정: improves · neutral · degrades |
| preview · review · requirements | TEXT(JSON) | 영향·비용·롤백 / 위험도·대안·설명 / 승인 요건(승인 수·사유·실행 방식) |
| state_fingerprint · spec_hash | TEXT | 최신성 확인용 지문, 승인이 묶이는 해시 |
| status · thread_id | TEXT | 상태, LangGraph thread |
| execution · verification · note | TEXT(JSON) | 실행 결과(mode: live·dry_run·plan_only), 재점검 결과 |

### approvals — 승인 기록

| 컬럼 | 타입 | 설명 |
|---|---|---|
| seq | INTEGER PK AUTOINCREMENT | |
| cr_id · at · by | TEXT | 변경 요청, 시각, 결정한 사람 |
| decision · reason | TEXT | approve / reject / hold, 사유 |
| spec_hash | TEXT NOT NULL | 승인 당시 해시 (다르면 무효) |
| impact_ack · step | INTEGER | 영향 확인 체크, 승인 단계 |

### audit_log — 감사 기록 (append-only, 해시 체인 v2)

| 컬럼 | 타입 | 설명 |
|---|---|---|
| seq | INTEGER PK | |
| at · actor · action · cr_id · detail | TEXT | 언제·누가·무엇을. `detail`은 JSON |
| content_hash | TEXT | `sha256(at, actor, action, cr_id, detail)` — v2 행 |
| prev_hash · hash | TEXT NOT NULL | `hash = sha256(prev_hash, content_hash)` |
| erased_at | TEXT | 탈퇴로 내용을 파기한 시각. 파기 시 actor=`erased`, detail·cr_id=NULL, **해시는 그대로** |

- 내용을 지워도 `content_hash`가 남아 체인 검증이 됩니다. 파기한 행 번호는 `action=erased` 행에 따로 남깁니다.
- v1 행(예전 DB)은 내용으로 해시를 다시 계산해 검증합니다.
- 주요 action: 변경 요청(`submitted`·`policy_check`·`decision_approve`·`plan_only`·`executor_start`·`verify`·`rollback`·`live_approval_check`…), 관리자(`kb_decision`·`guardian_verified`·`admin_config`), 개인정보(`guardian_contact_viewed`·`user_record_viewed`·`admin_erased_user`·`account_deleted`·`erased`).

### kb_candidates · kb_candidate_events · kb_usage — 지식 후보 · `guardian/agents/qa/candidates.py`

| 테이블 | 핵심 컬럼 | 설명 |
|---|---|---|
| kb_candidates | id(PK, `KC-…`), question, questions(JSON), answer, sources(JSON), nearest_id·nearest_score, ask_count, status, entry_id, created_at·updated_at, decided_by·decided_at, reason | 검색 답변 후보. 비슷한 질문은 합치고 `ask_count` 증가 |
| kb_candidate_events | seq(PK), candidate_id, at, action(created·merged·approve·approve_edited·hold·reject), actor, reason, detail(JSON) | 후보 이력. 질문자는 `actor` (탈퇴 시 그 사람 질문만 제거) |
| kb_usage | entry_id(PK), hits, last_at | 항목별 답변 사용 횟수 (개인정보 없음) |

### llm_calls — LLM 호출 기록 · `guardian/llm_usage.py`

| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK AUTOINCREMENT | |
| ts | REAL | 호출 시각 (epoch 초) |
| purpose | TEXT | 용도: `chat.agent` · `qa.relevance` · `qa.kb_focus` · `qa.kb_context` · `qa.web_search` · `qa.compose` · `risk.{영역}` · `supervisor.routing` · `supervisor.report` · `change.intake` · `change.review` · `ping` · `other` |
| model · location | TEXT | 모델, 위치 (global 이 아니면 단가 10% 높음) |
| ok · ms · error | INTEGER · INTEGER · TEXT | 성공 여부, 응답 시간, 실패 종류(`http_429`·`timeout`·`connect`…) |
| input_tokens · output_tokens · thinking_tokens | INTEGER | 토큰 수 (생각 토큰은 출력 단가) |
| search | INTEGER | Google 검색 연동 사용 (질의 단위 과금이라 건수만) |

- **프롬프트·답변 내용과 사용자 식별자는 저장하지 않습니다.** 비용은 저장하지 않고 읽을 때 날짜별 단가표로 계산합니다.
- 90일 지난 행은 서버 시작 때 지웁니다. 공개 데모 모드에서는 만들지 않습니다.

### checkpoints · writes — LangGraph 체크포인트 (`langgraph-checkpoint-sqlite` 가 만듦)

변경 요청 thread의 상태를 노드마다 저장합니다. 승인 대기(`interrupt`) 중에 서버를 재시작해도 이어집니다. 탈퇴 시 `delete_thread`로 삭제합니다.

## 3. 개인정보 관점 요약

| 데이터 | 개인정보? | 보관 | 탈퇴 시 |
|---|---|---|---|
| users 행 | 예 (가명 번호·동의 기록·법정대리인 정보) | 탈퇴까지 | DELETE |
| change_requests · approvals | 예 (요청자 회원 번호) | 탈퇴까지 | DELETE |
| audit_log | 예 (행위자) | 영구 (위·변조 확인) | 내용 파기, 해시 유지 |
| kb_candidate_events | 예 (질문자, 질문 원문) | 탈퇴까지 | 그 사람 질문 제거 / 혼자 만든 후보는 DELETE |
| kb_usage | 아니요 | 영구 | 해당 없음 |
| llm_calls | 아니요 (용도·토큰·시간만) | 90일 | 해당 없음 |
| 세션 · 분석 결과 · 대화 기억 | 예 | 서버 메모리 | 즉시 삭제 |

자세한 처리 기준: [login-privacy.md](../login-privacy.md)
