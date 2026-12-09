# Cloud Run Guardian 개발 문서

2026-12-02 기준. 개발 단계별로 정리했습니다. 다이어그램은 Mermaid(GitHub·Notion·VS Code에서 바로 보임)입니다.
기획 원본: `../../클라우드보안에이전트기획/langgraph-security-agent-plan.html` (3차 · 구현 반영)

## 1. 기획 · 요구사항

| 문서 | 내용 |
|---|---|
| [PRD](01-planning/PRD.md) | 왜·누구를 위해·무엇을 만드는지, 시나리오, KPI(현재 값 포함) |
| [SRS](01-planning/SRS.md) | 기능 요구사항(FR) · 비기능 요구사항(NFR) · 상태·검증 방법 |
| [WBS](01-planning/WBS.md) | 작업 분할, 로드맵 간트 차트, 진행 상태 |

## 2. 설계

| 문서 | 내용 |
|---|---|
| [기술 설계서 (TDD)](02-design/TDD.md) | 그래프 4개 구성, 컨텍스트 전파, 실행 안전장치, 대안 비교, 위험 |
| [아키텍처](02-design/architecture.md) | 시스템 구성도, 계층별 책임, 권한 흐름 |
| [시퀀스 다이어그램](02-design/sequence-diagrams.md) | 로그인 · 분석 · 5대 위험 · 변경 승인·실행 · 질문·지식 승인 · 탈퇴 |
| [API 명세](02-design/API.md) · [openapi.json](02-design/openapi.json) | 48개 동작, 공통 규칙(인증·CSRF·재인증), 요청·응답 |
| [ERD · 테이블 명세](02-design/ERD.md) | SQLite 테이블 10개, 개인정보 관점 보관·파기 |

## 3. 구현 · 협업

| 문서 | 내용 |
|---|---|
| [README (저장소)](../README.md) | 소개, 핵심 설계 결정, 결과, 1분 데모 |
| [사용 설명서](USAGE.md) | 명령어·옵션·에이전트별 동작 (예전 README 본문) |
| [코딩 · Git 컨벤션](03-development/CONVENTIONS.md) | Python·JS·테스트·지식베이스 규칙, 브랜치·커밋 |
| [PR 템플릿](../.github/pull_request_template.md) | 보안·개인정보 체크리스트 포함 |
| [ADR 목록](03-development/adr/README.md) | 중요한 기술 결정 12건 |

## 4. 테스트 · 배포

| 문서 | 내용 |
|---|---|
| [테스트 케이스 · QA 시트](04-test-release/TEST-CASES.md) | 자동 테스트 342개 구성, 수동 TC와 결과, 지식 답변 평가 기록 |
| [공개 데모 배포](../deploy/README.md) | Cloud Run 공개 데모: Dockerfile, Terraform, GitHub OIDC 배포, 자기 점검 |
| [배포 계획서 · 런북](04-test-release/RELEASE-PLAN-RUNBOOK.md) | 배포 전 확인, 순서, 설정 값, 실제 실행 켜기, 롤백 |
| [릴리즈 노트](04-test-release/RELEASE-NOTES.md) | v2.0~v2.6 새 기능·개선·버그 수정·알려진 제한 (최신: v2.6 프롬프트 인젝션 대비 강화) |

## 5. 운영

| 문서 | 내용 |
|---|---|
| [트러블슈팅 · 운영 매뉴얼](05-operations/TROUBLESHOOTING.md) | 증상별 원인·해결, 정기 운영, 보안 운영 규칙 |
| [장애 보고서 2026-12-02](05-operations/POSTMORTEM-2026-12-02-session-cookie.md) | 서버 두 개의 세션 쿠키 충돌 |

## 기존 문서 (주제별)

| 문서 | 내용 |
|---|---|
| [login-privacy.md](login-privacy.md) | 로그인·개인정보 설정, 보안 대응표, 탈퇴 점검 |
| [admin-page-checklist.md](admin-page-checklist.md) | 관리자 페이지 요소와 이유 |
| [plan-implementation-status.md](plan-implementation-status.md) | 기획안 대비 구현 체크리스트 + **이후 할 일 우선순위 목록 (2026-12-03 갱신)** |
| [next-steps-checklist.md](next-steps-checklist.md) | 직접 확인 절차 (Vertex AI 연결·에이전트별) · 그때 메모한 항목 |
| [시연 가이드](demo-guide.md) | 발표 시연용: 시연 전 확인, 사용자·관리자 시연 단계(누르는 것·보이는 것·말할 것), 되돌리기, 막혔을 때 |
| [발표 대본](presentation-script.md) | 발표 슬라이드 10장 장별 대본(시간 표시), 시연으로 넘어가는 말, 마무리, 예상 질문 |
| [유사 서비스 분석](competitive-analysis.html) | SCC·Wiz·Defender·Orca·Prowler 등 비교, 비슷한 기능의 MCP 서버(SCC·gcloud·Prowler·Wiz·Steampipe), 오픈소스·논문 링크 (2026-12-02 조사) |
| [발표용 정리](presentation-summary.md) | 발표용 문제·구성·안전장치·수치·시연 흐름·한계 요약 |
| [user-flow.html](user-flow.html) | 사용자 이용 흐름 |
| [architecture.html](architecture.html) | v1 코드 구조 (규칙 엔진 시절) |

## 문서 갱신 규칙

- API 변경 → `openapi.json` 다시 만들기 + `API.md`
- 중요한 기술 결정 → ADR 추가
- 사용자에게 보이는 변화 → 릴리즈 노트
- 장애 → 장애 보고서 + 트러블슈팅에 증상 추가
