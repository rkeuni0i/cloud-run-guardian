# Cloud Run Guardian 발표용 정리

2026-12-02 기준. 내일(2026-12-03) 발표를 위해 문제·과정·구성·안전장치·지표·시연·한계를 한 문서에 정리했습니다.

---

## 1. 문제와 대상

- **대상**: 보안 이해도가 낮은 Google Cloud(GCP) 사용자, 특히 AI로 빠르게 앱을 만들어 Cloud Run 등에 배포하는 바이브코딩 개발자 (`docs/01-planning/PRD.md`)
- **한 줄 소개**: 로그인만 하면 5대 위험 담당 에이전트가 내 GCP 프로젝트를 읽기 전용으로 점검하고, 챗봇이 이유와 해결 방법을 설명하고, 원하면 사람 승인 후 일부 설정(방화벽 로깅·보안 API 켜기)을 실제로 고쳐 준다.
- **문제**:
  - 보안 체크리스트 31개(`docs/01-planning/PRD.md`)를 사람이 콘솔에서 하나씩 수동으로 확인해야 함
  - 위반을 찾아도 **영향 확인 → 실행 → 검증 → 기록** 과정이 흩어져 있어 실수로 서비스를 중단시킬 위험이 있음 (`docs/01-planning/PRD.md`)
  - 보안 용어나 조치 방법을 물어볼 곳이 없고, 검색한 답이 맞는지 검증할 수단이 없음 (`docs/01-planning/PRD.md`)

---

## 2. 만든 과정

1. **실제 이슈 해결 학습**: Google Cloud 콘솔 > 보안 메뉴에 나온 실제 프로젝트 이슈(예: 기본 Compute 서비스 계정 교체, 평문 API 키 → Secret Manager)를 하나씩 해결하며 학습 (`knowledge_base/entries/study/`, `tests/fixtures/` 실습 당시 설정)
2. **보안 5대 위험 정리**: Google Cloud 문서의 보안 5대 영역(가시성 · 구성 · 액세스 · 워크로드 · 규정 준수)을 정리 (`docs/01-planning/PRD.md`, `docs/02-design/architecture.md`)
3. **체크리스트 및 지식베이스 구축**: 체크리스트 31개(`docs/01-planning/PRD.md`)와 이를 설명하는 지식베이스 구축 (`knowledge_base/`)
4. **에이전트 시스템 구현**: 규칙 엔진(v1) → 계층형 LangGraph 에이전트 + 로그인·개인정보·승인 실행(v2.0/v2.1) → REST 직접 조회·중복 방지·재검토(v2.2) (`docs/04-test-release/RELEASE-NOTES.md`)

---

## 3. 시스템 구성도

```mermaid
flowchart LR
  subgraph Browser["브라우저 (사용자·관리자)"]
    UI["점검 화면 /\n그래프 · 챗봇 · 변경 요청"]
    ADM["관리자 /admin"]
    ACC["로그인 · 가입 · 내 정보"]
  end

  subgraph PC["개발자 PC · 127.0.0.1:8765"]
    MW["AuthMiddleware\n세션 → Principal(contextvar)"]
    API["FastAPI 라우트\napp · kb_api · changes_api · auth_api"]
    subgraph Agents["LangGraph 에이전트"]
      SUP["관리자 에이전트"]
      RISK["위험 담당 ×5\n가시성·구성·액세스·워크로드·규정 준수"]
      PC_AG["권한변경 에이전트"]
      QA["지식 답변 에이전트"]
    end
    TOOLS["툴 계층\ncollect_inventory(REST) · check ×31 · 규칙 엔진 5"]
    EXE["GcloudExecutor\n허용 명령만 · 가장 강제"]
    DB[("SQLite data/guardian.db\n요청·승인·감사·체크포인트·후보·회원")]
    KB[["knowledge_base/*.md\n지식베이스 원본 81개"]]
  end

  subgraph Google["Google Cloud"]
    OAUTH["Google OAuth / OIDC"]
    GCP["프로젝트 API\nRun · IAM · Compute · Storage · Logging …"]
    VTX["Vertex AI\ngemini-3.8-flash + 검색 grounding"]
    SA["guardian-executor\n(실행 전용 서비스 계정)"]
  end

  UI & ADM & ACC -->|쿠키 + CSRF| MW --> API
  API --> SUP
  SUP -->|Send 병렬| RISK
  SUP --> QA
  SUP -->|개선 의사 확인 시만| PC_AG
  RISK --> TOOLS
  SUP --> TOOLS
  PC_AG -->|승인 후| EXE
  TOOLS -->|사용자 읽기 전용 토큰 REST GET| GCP
  EXE -->|"가장 (impersonate)"| SA --> GCP
  QA --> KB
  QA & SUP & RISK & PC_AG -->|"서버 운영자 gcloud 토큰"| VTX
  API --> DB
  PC_AG --> DB
  QA --> DB
  ACC -.->|로그인| OAUTH
```
(원본 구조: `docs/02-design/architecture.md`)

- **관리자 에이전트**: 요청 해석 및 5대 위험 담당 에이전트 병렬 배분·결과 통합 (`docs/02-design/architecture.md`)
- **위험 담당 ×5**: 가시성·구성·액세스·워크로드·규정 준수 영역별 점검 툴 실행 및 우선순위 해석 (`docs/02-design/architecture.md`)
- **지식 답변 에이전트**: 지식베이스 우선 답변, 없으면 내부 정보 마스킹 후 Google 검색(그라운딩) 및 관리자 승인 후보 저장 (`docs/02-design/sequence-diagrams.md`)
- **권한변경 에이전트**: 정책·영향·보안 검토 후 사람 승인(`interrupt`) → 실행 → 재점검 → 실패 시 자동 롤백 (`docs/02-design/sequence-diagrams.md`)
- **REST 조회 + 실행 전용 계정**: 조회는 Google API REST(GET) 직접 호출, 실제 실행은 `guardian-executor` 가장으로만 수행 (`docs/04-test-release/RELEASE-NOTES.md`)

---

## 4. 안전장치

- **읽기 전용 로그인**: Google OAuth에서 읽기 전용 범위만 받아 사용자 토큰으로 설정 변경 불가 (`docs/01-planning/PRD.md`, `docs/03-development/adr/0004-user-oauth-readonly.md`)
- **사람 승인 필수**: `approval_gate`의 `spec_hash` 묶기, 24시간 만료, 로그인 후 30분 재인증, 실행 직전 `freshness_check`(TOCTOU 방지) (`docs/01-planning/PRD.md`, `docs/04-test-release/RELEASE-NOTES.md`)
- **실행 전용 계정과 허용 명령**: LLM은 명세만 제안하고 코드의 허용 목록(`WRITE_COMMANDS`) 템플릿만 생성, `guardian-executor` 가장으로만 실행 (`docs/01-planning/PRD.md`, `docs/02-design/TDD.md`)
- **재점검 및 자동 되돌리기**: 실행 후 같은 점검 툴로 재점검(`verifier`), 실패 시 승인 카드의 롤백 명령만 자동 실행 (`docs/02-design/sequence-diagrams.md`)
- **감사 해시 체인 v2**: 모든 변경·승인·관리자 결정을 append-only 해시 체인으로 기록, 탈퇴 시 내용 파기 후에도 체인 검증 가능 (`docs/01-planning/SRS.md`)
- **개인정보 보호**: 이메일·이름 미저장(HMAC 가명 번호), 탈퇴 시 DB 실제 `DELETE` 및 `secure_delete` 적용 (`docs/01-planning/PRD.md`, `docs/01-planning/SRS.md`)

---

## 5. 주요 수치

| 항목 | 수치 | 출처 |
|---|---|---|
| 체크리스트 항목 | **31개** (자동 판정 **27개**, 항상 수동 **4개**) | `docs/01-planning/PRD.md`, `docs/plan-implementation-status.md` |
| 지식베이스 항목 | **81개** (기본 78 + 관리자 승인 `learned` 3) | `handoff/gemini-4-hydrogen-final-work-order.md` |
| 자동 테스트 | `python -m pytest -q` → **290개** 통과 | `docs/04-test-release/TEST-CASES.md`, `README.md` |
| 전체 자원 수집 속도 | **41.7초 → 6.6초** (REST 직접 조회) | `docs/04-test-release/RELEASE-NOTES.md` |
| 지식 답변 평가 (1차) | KB 정답 **59/64 (92%)**, 함정 오답 **0/23 (0%)**, 엉뚱한 항목 **0** (`gemini-3.8-flash`) | `docs/04-test-release/TEST-CASES.md` |
| 지식 답변 평가 (2차) | KB 정답 **63/64 (98%)**, 함정 오답 **1/23 (4%)**, 엉뚱한 항목 **0** (`gemini-3.8-flash`) | `docs/04-test-release/TEST-CASES.md` |
| 지식 답변 평가 (3차) | KB 정답 **64/64 (100%)**, 함정 오답 **0/23 (0%)**, 엉뚱한 항목 **0** (`gemini-3.8-flash`) | `docs/04-test-release/TEST-CASES.md` |

---

## 6. 시연 흐름 7단계 요약

1. **사용자 로그인 → 점검**: 일반 브라우저에서 사용자 로그인 후 `[분석]` → `[5대 위험 점검]` 실행 (로그인 모드 읽기 전용 제한으로 7개 영역은 수동 확인) (`handoff/gemini/demo-script.md`)
2. **챗봇 질문 2개**: `방화벽 로깅은 왜 켜야 해?`(배지 `지식베이스`) vs `VPC Service Controls는 언제 써야 해?`(`검색 기반 · 미검증 · AI 생성` + 후보 저장) — 2026-12-02 실제 동작 확인 (`handoff/gemini/demo-script.md`)
3. **1-5 개선 요청 만들기**: 방화벽 로깅 꺼진 규칙 4건 생성 후 `default-allow-icmp` 카드의 한눈에·왜 바꾸나요·영향 확인 (`handoff/gemini/demo-script.md`)
4. **승인 → 실행 → 확인**: 영향 확인 체크 후 `[승인하고 실제로 실행]` → `실행 완료`·`재점검 통과` → `[재검토]`("변경 유지 중") → `"새로 점검해 줘"`(4개 → 3개) (`handoff/gemini/demo-script.md`)
5. **관리자 로그인**: 별도 브라우저에서 관리자 로그인 → 즉시 `/admin` 이동 및 `[지식베이스]` 80개 확인 (`handoff/gemini/demo-script.md`)
6. **지식 후보 확인**: `[지식 후보]`에 지식베이스에 없던 질문만 올라온 것 확인 (`handoff/gemini/demo-script.md`)
7. **후보 승인 → 반영 확인**: 편집·검증 후 승인 → `[지식베이스]` 반영 → 사용자 챗봇에서 같은 질문에 `지식베이스` 배지로 응답 (`handoff/gemini/demo-script.md`)

---

## 7. 한계와 다음 단계

- **실제 실행 대상 2종 제한**: 현재 방화벽 규칙 로깅 켜기(1-5)와 보안 API 사용 설정(1-3·4-1)만 실제 실행하며, 나머지는 명령만 생성 (`docs/04-test-release/RELEASE-NOTES.md`)
- **로그인 모드 수동 확인 7개 영역**: 읽기 전용 OAuth 범위 제한으로 1-3, 1-8, 3-4, 4-2, 4-4, 4-7, 5-4는 수동 확인으로 표시 (`docs/04-test-release/RELEASE-NOTES.md`)
- **1인 환경**: 위험도 '높음' 변경의 2인 승인은 다중 사용자 단계(Phase 7)에서 구현 예정 (`docs/01-planning/PRD.md`, `docs/plan-implementation-status.md`)
- **세션·분석 결과 메모리 저장**: 서버 재시작 시 로그인과 분석 결과가 초기화됨 (`docs/04-test-release/RELEASE-NOTES.md`)
- **OAuth 앱 테스트 상태**: 외부 공개 전 Google 검증(프로덕션 전환) 필요 (`docs/04-test-release/RELEASE-PLAN-RUNBOOK.md`)
- **실행 계정 권한 48시간 조건**: `guardian-executor` 가장 권한은 2026-12-04 11:02(한국 시간)에 만료 (`docs/04-test-release/RELEASE-PLAN-RUNBOOK.md`)
- **처리방침 빈칸**: `GUARDIAN_OPERATOR`, `GUARDIAN_CPO_*` 환경변수 입력 필요 (`docs/04-test-release/RELEASE-NOTES.md`)
- **Git 미도입**: 현재 저장소가 Git으로 관리되지 않아 배포·백업 시 수동 관리 중 (`docs/plan-implementation-status.md`)
