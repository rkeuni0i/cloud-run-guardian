# Cloud Run Guardian

[![CI](https://github.com/rkeuni0i/cloud-run-guardian/actions/workflows/ci.yml/badge.svg)](https://github.com/rkeuni0i/cloud-run-guardian/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.12-blue)
![LangGraph](https://img.shields.io/badge/LangGraph-1.2-1c3c3c)
![Google Cloud](https://img.shields.io/badge/Google%20Cloud-Cloud%20Run-4285F4)

**AI에게 클라우드 설정을 '판단'하게 하지 않는 보안 에이전트.**
Google Cloud 프로젝트를 읽기 전용으로 점검해 위험과 해결 방법을 설명하고, **사람이 승인한 변경만** 실행·검증·기록합니다.

> 점검 결과는 **코드**가 판정하고 · 설명과 우선순위 해석은 **LLM**이 하고 · 변경 승인은 **사람**이 합니다.

![5대 위험 점검 화면 — 관리자 에이전트가 5개 담당 에이전트에게 체크리스트 31개를 나눠 맡긴 결과](docs/shots/readme-1-risk.png)

---

## 왜 만들었나

AI로 빠르게 앱을 만들어 Cloud Run에 올리는 개발자는 늘었지만, 보안 설정은 여전히 콘솔에서 하나씩 확인해야 합니다.
실제로 실습 프로젝트에서 **누구나 호출할 수 있게 열린 서비스, 환경변수에 평문으로 들어간 API 키, 기본 Compute 서비스 계정**을 발견했고, 서비스 계정 교체와 API 키의 Secret Manager 이전은 직접 고치며 배웠습니다.
이 과정을 자동화하려면 LLM 에이전트가 필요하지만, **LLM이 직접 클라우드 설정을 바꾸게 두면 그 자체가 새로운 보안 위험**입니다.

그래서 이 프로젝트의 질문은 **"AI 에이전트에게 클라우드 보안 작업을 어디까지, 어떻게 안전하게 맡길 수 있나"** 입니다.

## 핵심 설계 결정 3가지

### 1. 사실은 코드가 판정하고, LLM은 해석만 한다
- 점검 툴 31개는 **결정론적 코드**입니다. 위험 담당 에이전트는 툴을 모두 실행한 뒤 LLM에게 **요약과 우선순위 해석만** 맡깁니다. ([ADR-0002](docs/03-development/adr/0002-code-runs-tools-llm-interprets.md))
- LLM은 위험도를 **사유와 함께 한 단계까지만** 조정할 수 있고, 보안을 낮추는 변경은 '높음' 아래로 내릴 수 없습니다.
- 변경 경로는 사용자 문장에 개선 의사가 **코드 규칙으로 확인될 때만** 열립니다. LLM 판단만으로는 열리지 않습니다.
- 환경변수 **값**은 LLM에 보내지 않고, 툴 결과 속 문자열은 지시가 아닌 데이터로만 다룹니다.
- 프롬프트 인젝션은 '막는다'가 아니라 **모델이 따라도 피해가 없게** 설계합니다: 우선순위 조정은 한 단계까지, 입력에 없는 명령·링크를 쓴 답변은 코드가 만든 글로 대체. 지시를 그대로 따르는 가짜 모델로 테스트합니다. ([ADR-0012](docs/03-development/adr/0012-prompt-injection-damage-limits.md))

### 2. 사람이 승인한 '바로 그 변경'만 실행한다

```mermaid
flowchart LR
  A[변경 요청] --> B[정책 검사<br/>코드] --> C[영향 미리보기<br/>코드] --> D[보안 검토<br/>LLM·코드]
  D --> E{{사람 승인<br/>interrupt}}
  E --> F[최신성 확인<br/>TOCTOU 방지] --> G[실행<br/>전용 계정 가장] --> H[재점검<br/>같은 점검 툴]
  H -->|실패| R[자동 롤백]
  H --> L[(감사 기록<br/>해시 체인)]
  R --> L
```

- 승인은 **변경 명세 + 그 순간의 상태 지문(spec_hash)** 에 묶이고 24시간 뒤 만료됩니다. 실행 직전 상태가 바뀌었으면 승인을 무효로 하고 다시 검토합니다.
- 명령은 LLM이 아니라 **정해진 템플릿에서 코드가** 만들고, 허용 목록(13종) 밖은 실행하지 않습니다.
- 키 파일 없이 **실행 전용 서비스 계정을 가장(impersonation)** 해서만 실행합니다. 사용자의 로그인 토큰은 읽기 전용이라 변경에 쓰지 않습니다. ([ADR-0005](docs/03-development/adr/0005-executor-impersonation.md))
- 실행 후 같은 점검 툴로 다시 확인하고, 실패하면 승인 때 보여 준 되돌리기 단계만 실행합니다. 모든 결정은 **해시 체인 감사 기록**에 남습니다. ([ADR-0006](docs/03-development/adr/0006-audit-hash-chain-v2.md))

![변경 승인 카드 — 바뀔 내용, 보안 방향, 위험도, 되돌리기 가능 여부를 보여 주고 사람이 확인 후 승인](docs/shots/readme-2-approval.png)

### 3. 검색한 답은 사람이 검증해야 지식이 된다
- 질문은 **승인된 지식베이스(82개 항목)** 에서 먼저 찾고, 없을 때만 웹 검색합니다. 검색 전에 프로젝트 ID·서비스 이름·이메일·IP를 지웁니다.
- 검색 답변에는 **"검색 기반 · 미검증 · AI 생성"** 배지와 출처가 붙고, 관리자가 편집·검증·승인해야 지식베이스에 들어갑니다.
- 검색 방식은 감이 아니라 평가로 정했습니다. 임베딩 대신 TF-IDF를 유지한 이유: [ADR-0003](docs/03-development/adr/0003-tfidf-retrieval.md)

![지식베이스 답변 — 출처 배지와 항목 ID, 자리표시자로 쓴 확인 명령](docs/shots/readme-3-kb.png)

## 구성

```mermaid
flowchart TB
  U[사용자 · 웹 / CLI] --> SUP[관리자 에이전트<br/>요청 해석 · 배분 · 결과 통합]
  SUP -->|병렬 Send| R1[가시성] & R2[구성] & R3[액세스] & R4[워크로드] & R5[규정 준수]
  R1 & R2 & R3 & R4 & R5 -->|항상 관리자에게 복귀| SUP
  SUP --> QA[지식 답변 에이전트]
  SUP -->|개선 의사가 코드로 확인될 때만| PC[권한변경 에이전트]
  R1 & R2 & R3 & R4 & R5 --> T[점검 툴 31개 · 읽기 전용 REST]
  PC -->|승인 후| EX[실행기 · 허용 명령 · 전용 계정 가장]
  QA --> KB[(지식베이스 Markdown)]
  PC & QA --> DB[(SQLite · 요청 · 승인 · 감사 · 체크포인트)]
```

| 계층 | 기술 |
|---|---|
| 에이전트 | LangGraph StateGraph (관리자 + 위험 담당 5 + 권한변경 + 지식 답변), `interrupt()` 사람 승인, SQLite 체크포인터 |
| LLM | Vertex AI Gemini (`gemini-3.8-flash`), Google 검색 grounding · API 키 없이 gcloud 토큰 |
| 점검 | Google Cloud REST API 직접 조회 (읽기 전용), 체크리스트 31개 · 규칙 엔진 5개 |
| 웹 | FastAPI · SSE 진행 표시 · Google OAuth(OIDC) · CSRF · 사용자별 데이터 분리 |
| 품질 | pytest 346개 (가짜 gcloud · 가짜 HTTP · 가짜 LLM, 클라우드 접속 없음) · GitHub Actions |

## 결과

| 항목 | 결과 |
|---|---|
| 자동 판정 | 체크리스트 31개 중 **27개** 자동 판정 (나머지 4개는 조직 관리자 영역이라 수동 확인으로 표시, 통과로 추측하지 않음) |
| 지식 답변 정확도 | 평가 질문 87개 중 지식베이스로 답할 질문 **64/64 (100%)**, 함정 질문 오답 **0/23 (0%)** — 실제 Gemini, 3차 측정 ([기록](docs/04-test-release/TEST-CASES.md)) |
| 수집 속도 | gcloud CLI → REST 직접 호출로 전체 자원 수집 **41.7초 → 6.6초** ([ADR-0009](docs/03-development/adr/0009-rest-reader.md)) |
| 실제 실행 | 방화벽 규칙 로깅 켜기 · 보안 API 사용 설정을 승인 → 실행 → 재점검까지 실제 프로젝트에서 확인 |
| 테스트 | **346개**, push · PR마다 CI (Python 3.10 · 3.12) + 지식 답변 평가 회귀 게이트 |

## 1분 데모 (클라우드 계정 없이)

데모 데이터는 실제 실습 프로젝트의 설정을 가짜 ID로 바꾼 것입니다.

```bash
git clone https://github.com/rkeuni0i/cloud-run-guardian.git
cd cloud-run-guardian
pip install -r requirements-dev.txt

python -m pytest -q                                          # 테스트 (클라우드 접속 없음)
python -m guardian agent "5대 위험 전체 점검해 줘" --demo      # 터미널에서 에이전트 실행
python -m guardian web --project demo-project --no-llm --dry-run --port 8765
# → http://127.0.0.1:8765 챗봇에 "5대 위험 데모 점검해 줘"
```

공개 데모 모드(가짜 데이터 · LLM 없음 · 실제 변경 없음, 방문자별 분리)를 Cloud Run 에 올리는 구성은 [deploy/README.md](deploy/README.md)에 있습니다 (Dockerfile · Terraform · GitHub Actions OIDC 배포).

```bash
python -m guardian web --demo-only --port 8765                 # 공개 데모 모드를 로컬에서
```

실제 프로젝트 점검, 로그인 모드, 실제 실행 설정은 [사용 설명서](docs/USAGE.md)와 [배포 런북](docs/04-test-release/RELEASE-PLAN-RUNBOOK.md)을 보세요.

## 문서

| 단계 | 문서 |
|---|---|
| 기획 | [PRD](docs/01-planning/PRD.md) · [요구사항(SRS)](docs/01-planning/SRS.md) · [WBS](docs/01-planning/WBS.md) |
| 설계 | [기술 설계서](docs/02-design/TDD.md) · [아키텍처](docs/02-design/architecture.md) · [시퀀스](docs/02-design/sequence-diagrams.md) · [API (48개 동작)](docs/02-design/API.md) · [ERD](docs/02-design/ERD.md) |
| 결정 기록 | [ADR 14건](docs/03-development/adr/README.md) — 왜 이렇게 만들었는지 |
| 테스트·배포 | [공개 데모 배포](deploy/README.md) · [테스트 케이스](docs/04-test-release/TEST-CASES.md) · [배포 런북](docs/04-test-release/RELEASE-PLAN-RUNBOOK.md) · [릴리즈 노트](docs/04-test-release/RELEASE-NOTES.md) |
| 운영 | [트러블슈팅](docs/05-operations/TROUBLESHOOTING.md) · [장애 보고서: 세션 쿠키 충돌](docs/05-operations/POSTMORTEM-2026-12-02-session-cookie.md) |
| 개인정보 | [로그인 · 개인정보 설계](docs/login-privacy.md) — 가명 ID, 만 14세 미만 동의, 탈퇴 시 실제 파기 |
| 전체 목록 | [docs/README.md](docs/README.md) |

## 한계와 다음 단계

- **배포**: 공개 데모(가짜 데이터)를 Cloud Run 에 배포해 운영 중입니다 (Terraform · Cloud Build · 이미지 digest 배포, 배포한 서비스는 Guardian 자기 점검 5개 규칙 모두 통과). GitHub 키 없는 자동 배포(OIDC)는 구성돼 있지만, 지금 프로젝트에 WIF 풀 권한이 없어 스크립트로 배포합니다. 실제 프로젝트를 점검하는 비공개판은 IAP 뒤에 두고, 조회는 로그인한 사람 본인 토큰으로만 합니다 ([ADR-0014](docs/03-development/adr/0014-private-instance-iap.md)). 기록은 아직 인스턴스 수명만큼만 남고, 클라우드에서의 실제 실행은 꺼 두었습니다.
- **실제 실행 범위**: 저위험 2종(방화벽 로깅, 보안 API 켜기)만 실제로 실행하고, 나머지는 명령만 만듭니다. 중위험은 카나리 적용이 먼저 필요합니다.
- **1인 환경**: 위험도 '높음' 변경의 2인 승인은 아직 없어서, 계획과 명령만 제공합니다.
- **측정**: LLM 호출은 용도별 호출 수·토큰·응답 시간·추정 비용을 기록합니다 (관리자 화면 'AI 사용량', `python -m guardian llm-usage`). 실제 운영 기간의 측정값은 아직 쌓는 중입니다.

전체 할 일 목록: [docs/plan-implementation-status.md](docs/plan-implementation-status.md)

---

## English summary

**Cloud Run Guardian** is a LangGraph-based security agent for Google Cloud that keeps the LLM out of the decision loop.

- **Code decides, LLM explains, humans approve.** 31 deterministic checks produce the verdicts; the LLM only summarizes and may adjust priority by one level with a stated reason. Security-degrading changes are pinned to "high" risk.
- **Approval-bound execution.** Each approval is bound to a hash of the change spec plus the resource's state fingerprint, expires in 24h, and is re-validated right before execution (TOCTOU). Commands come from fixed templates, run only through an impersonated executor service account (no key files), are re-verified with the same checks, auto-rolled back on failure, and recorded in a hash-chained audit log.
- **Curated knowledge over raw search.** Questions hit an approved knowledge base first; web answers are redacted before search, labeled "unverified", and only enter the knowledge base after admin review. Measured 100% correct KB answers and 0% false matches on an 87-question evaluation set.
- **Engineering process.** 346 tests with fake gcloud/HTTP/LLM (no cloud access in CI), a deterministic retrieval-quality regression gate in CI, 14 ADRs, per-purpose LLM token/latency/cost metering, prompt-injection tests with an instruction-following fake model, OpenAPI spec, Terraform + keyless (OIDC) Cloud Run deploy of a public demo, runbook, and a written postmortem.
