# 아키텍처 다이어그램

2026-12-02 기준. 그림은 Mermaid라 GitHub·Notion·VS Code(확장)에서 바로 그려집니다.
LangGraph 내부 그래프 그림(실제 코드에서 생성)은 기획안 `클라우드보안에이전트기획/assets/langgraph/` 에 있습니다.

## 1. 시스템 구성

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
    TOOLS["툴 계층\ncollect_inventory · check ×31 · 규칙 엔진 5"]
    EXE["GcloudExecutor\n허용 명령만 · 가장 강제"]
    DB[("SQLite data/guardian.db\n요청·승인·감사·체크포인트·후보·회원")]
    KB[["knowledge_base/*.md\n지식베이스 원본 82개"]]
  end

  subgraph Google["Google Cloud"]
    OAUTH["Google OAuth / OIDC"]
    GCP["프로젝트 API\nRun · IAM · Compute · Storage · Logging …"]
    VTX["Vertex AI\ngemini-3.8-flash + 검색 grounding"]
    SA["guardian-executor\n(실행 전용 서비스 계정)"]
  end

  UI & ADM & ACC -->|HTTPS 쿠키 + CSRF| MW --> API
  API --> SUP
  SUP -->|Send 병렬| RISK
  SUP --> QA
  SUP -->|개선 의사 확인 시만| PC_AG
  RISK --> TOOLS
  SUP --> TOOLS
  PC_AG -->|승인 후| EXE
  TOOLS -->|사용자 읽기 전용 토큰| GCP
  EXE -->|"가장 (impersonate)"| SA --> GCP
  QA --> KB
  QA & SUP & RISK & PC_AG -->|"서버 운영자 gcloud 토큰"| VTX
  API --> DB
  PC_AG --> DB
  QA --> DB
  ACC -.->|로그인| OAUTH
```

## 2. 계층별 책임

| 계층 | 위치 | 책임 | 바꿀 수 있는 것 |
|---|---|---|---|
| 화면 | `guardian/web/static/` | 그래프(`graph.js`), 챗봇·분석(`app.js`), 에이전트 진행(`agent.js`), 변경 요청(`changes.js`), 관리자(`admin.js`) | 없음 |
| 웹 API | `guardian/web/*.py` | 인증·CSRF·사용자 범위 분리, 에이전트 호출, SSE | 없음 |
| 관리자 에이전트 | `guardian/agents/graph.py`, `supervisor/` | 요청 해석·배분·통합·답변 | 없음 (자원 수집만) |
| 위험 담당 ×5 | `guardian/agents/risk/` | 자기 영역 점검 툴 결과 해석, 변경 추천 초안 | 없음 |
| 권한변경 에이전트 | `guardian/agents/permission_change/` | 검토 → 승인 → 실행 → 재점검 → 롤백 → 감사 | **유일하게 설정 변경 (승인 후)** |
| 지식 답변 에이전트 | `guardian/agents/qa/` | KB 검색 → 적합성 → 답변 / 검색 → 후보 | 없음 (후보 저장만) |
| 툴 | `guardian/tools/`, `rules/`, `engine.py` | 조회, 판정 (결정론적 코드) | 없음 (읽기 전용 허용 목록) |
| REST 조회 실행기 | `guardian/rest.py` | gcloud 명령과 같은 조회를 Google API 로 직접 (GET 만) | 없음 (허용 조회 28종만) |
| 실행기 | `permission_change/identity.py` | 허용된 쓰기 명령만 실행 계정 가장으로 | 실행 계정 권한 범위 |

## 3. 권한 흐름 (누구의 권한으로 무엇을 하나)

```mermaid
flowchart TB
  U["사용자 Google 계정"] -->|"OAuth 동의: 읽기 전용 범위"| T["사용자 접근 토큰 · 서버 메모리 세션에만"]
  T -->|"요청 헤더로만 (파일·명령줄 없음)"| R["조회: Google API REST 직접 (GET 만)"]
  T -->|"승인할 때"| C["승인자 역할 확인"]
  S["서버 운영자 gcloud 계정"] -->|"가장: tokenCreator (48시간 조건)"| SA["guardian-executor"]
  SA -->|"compute.securityAdmin · serviceUsageAdmin"| W["변경: 방화벽 로깅 · API 켜기"]
  S -->|"aiplatform"| V["Vertex AI 호출"]
```

- 조회는 **로그인한 사용자 본인 권한**: 다른 사람 프로젝트는 볼 수 없습니다.
- 변경은 **실행 계정 가장으로만**: 서버 운영자의 gcloud 로그인이 `guardian-executor`를 가장합니다. 사용자 토큰은 읽기 전용이라 변경에 쓰지 않고, 승인할 때 **승인자 본인이 그 변경을 할 수 있는 역할인지** 확인하는 데만 씁니다. Cloud 감사 로그에는 '운영자 → 실행 계정' 위임이, guardian 감사 기록에는 승인자가 남습니다. 키 파일은 없습니다.
- LLM 호출은 서버 운영자 계정: 사용자 토큰을 Vertex AI에 쓰지 않습니다.

## 4. 배포 형태

| 단계 | 형태 | 비고 |
|---|---|---|
| 현재 | 개발자 PC, `uvicorn` (127.0.0.1), SQLite 파일 하나 | 로그인 모드(8765) / 로컬 모드 |
| Phase 7 | Cloud Run + HTTPS, `--public-url`, OAuth 앱 프로덕션 전환 | DB는 Cloud SQL 등으로, 세션 저장소 외부화 필요 |

관련: [TDD.md](TDD.md) · [sequence-diagrams.md](sequence-diagrams.md) · [ERD.md](ERD.md)
