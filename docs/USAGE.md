# 사용 설명서 · Cloud Run Guardian

명령어, 옵션, 에이전트별 동작을 자세히 적은 문서입니다. 프로젝트 소개는 [저장소 README](../README.md)를 보세요.

## 빠른 시작

```powershell
git clone https://github.com/rkeuni0i/cloud-run-guardian.git
cd cloud-run-guardian
pip install -r requirements.txt            # 아래 '필요 패키지' 참고
python -m pytest -q                        # 테스트 (클라우드 접속 없음)
gcloud auth login                          # 서버 운영자 계정 (LLM 호출·실행 계정 가장용)
python -m guardian web --project <PROJECT_ID> --port 8765                 # 로컬 모드 (로그인 없음)
python -m guardian web --project <PROJECT_ID> --port 8765 --oauth-client <클라이언트 JSON> --admins <관리자 이메일>   # 로그인 모드
python -m guardian web --demo-only --port 8765                                # 공개 데모 모드 (가짜 데이터 · LLM 없음 · 실제 변경 없음)
```

AI 사용량 보기 (호출 없이 DB 만 읽음):

```powershell
python -m guardian llm-usage                 # 최근 7일: 용도별 호출·실패·토큰·응답 시간(p50/p95)·추정 비용
python -m guardian llm-usage --days 30 --json
```

`web` 공통 옵션: `--port` 를 안 주면 환경변수 `PORT`(없으면 8000), `--host` 를 안 주면 환경변수 `GUARDIAN_HOST`(없으면 `127.0.0.1`). 컨테이너는 `GUARDIAN_HOST=0.0.0.0` 으로 띄웁니다.

**공개 데모 모드(`--demo-only`)**: `--project` 가 필요 없고 데모 프로젝트만 보여 줍니다. 로그인·관리자·업로드·계정 경로는 404, LLM 과 실제 실행은 꺼지고(같이 켜면 시작 거부), 방문자마다 익명 쿠키(`guardian_demo`, 6시간)로 변경 요청 목록이 분리됩니다. 승인하면 드라이런 결과만 남습니다. 배포 방법: [deploy/README.md](../deploy/README.md)

자세한 실행·설정 절차: [docs/04-test-release/RELEASE-PLAN-RUNBOOK.md](04-test-release/RELEASE-PLAN-RUNBOOK.md) · 문제가 생기면: [docs/05-operations/TROUBLESHOOTING.md](05-operations/TROUBLESHOOTING.md)

## 규칙 (Cloud Run 5개)

| ID | 점검 | 심각도 | 점수 영역 |
|---|---|---|---|
| IAM-01 | `allUsers`/`allAuthenticatedUsers` 에 호출 권한 | HIGH | IAM |
| IAM-02 | 기본 Compute 서비스 계정 사용 | HIGH | IAM |
| DATA-01 | 환경변수 평문 비밀 (이름 패턴 + 값 패턴) | CRITICAL | 데이터 |
| SUP-02 | 서비스 템플릿 이미지를 태그로 참조 | MEDIUM | 공급망 |
| NET-01 | `ingress: all` | MEDIUM | 네트워크 |

IAM-01/NET-01 은 '의도'를 코드로 알 수 없어, 공개 서비스는 `--public` 으로 알려 줍니다.
Cloud SQL·VPC 서브넷 규칙은 `../archive/v1-cloudsql-subnet/` 에 따로 보관 중입니다 (`ARCHIVE.md` 참고).

## 점수 (100점)

배점: IAM 30 · 네트워크 25 · 데이터 20 · 공급망 15 · 가용성·감사 10 (기획안 2.2절)
영역 점수 = 배점 × 통과 가중치 ÷ 전체 가중치 (CRITICAL 4 · HIGH 3 · MEDIUM 2 · LOW 1).
점검 대상이 없는 영역(지금은 가용성·감사)은 빼고 100점으로 환산합니다.

## 실행 (이 폴더에서)

```bash
python -m pytest -q                                   # 테스트

# 웹 화면: 보안 취약점 그래프 + 챗봇 (http://127.0.0.1:8000)
#  - 프로젝트 선택 → 실시간 분석 / 설정 폴더 업로드(YAML·JSON) / 데모
python -m guardian web --project <PROJECT_ID>

# 터미널: 프로젝트의 모든 Cloud Run 서비스 실시간 점검 + 점수 (gcloud 로그인 필요, 읽기 전용)
python -m guardian scan-live --project <PROJECT_ID> --public cafe-core,gemini-chat,syncspace-360

# 터미널: 저장된 fixture 로 서비스 하나 점검
python -m guardian scan tests/fixtures/gemini-chat --revision gemini-chat-00001-8dj
```

종료 코드(scan, scan-live): 위반이 있으면 1, 없으면 0 (CI 에서 배포 차단용).

## 지식베이스 (`knowledge_base/`)

지식 답변 에이전트가 먼저 찾아보는 FAQ입니다. 항목 하나가 Markdown 파일 하나(YAML 머리말 + 답변)이고,
사람이 편집기로 직접 고칠 수 있습니다. 형식과 규칙은 [knowledge_base/README.md](../knowledge_base/README.md) 참고.

```bash
python -m guardian kb validate     # 형식·연결·내부 식별자·비밀 값 검사 (오류 있으면 종료 코드 1)
python -m guardian kb stats        # 분류별 항목 수, 평가 질문 수
python -m guardian kb list --category concept
python -m guardian kb show concept-secret-manager
```

항목 82개: 체크리스트 38 · 개념 16 · 실습 11 · guardian 사용법 7 · 규칙 5 · 승인된 검색 지식 5. 평가 질문 87개(`eval/questions.yaml`)는 유사도 기준점 조정용입니다.

## 권한변경 에이전트 (Phase 4·5, `guardian/agents/permission_change/`)

변경 요청 하나 = LangGraph thread 하나: intake → 정책 검사(코드) → 영향 미리보기(코드) → 보안 검토(LLM·코드)
→ **사람 승인(interrupt)** → 최신성 확인 → 실행(**실제 실행 / 명령만 생성 / 계획·명령만**) → 재점검 → (실패 시) 롤백 → 감사 기록.

```bash
python -m guardian agent "minutes-agent 누구나 호출하게 열어 줘" --demo   # 보안 저하 요청 → 대안 + 승인 대기
python -m guardian changes list
python -m guardian changes show CR-20261201-0001
python -m guardian changes decide CR-20261201-0001 approve --by admin --ack --reason "..."
python -m guardian changes audit                                          # 감사 기록 해시 체인 검증
```

- 1차 허용 목록(13종)만 처리하고, 그 밖은 '지원 안 함'으로 기록만. 조직 범위(MFA·도메인·리전)는 관리자 요청서 초안.
- 보안 방향(개선·중립·저하)은 '바꾼 뒤' 상태로 같은 check 툴을 다시 돌려 코드가 판정. LLM 은 위험도를 한 단계까지만, 사유와 함께 조정 (보안 저하는 '높음' 고정).
- 승인 정책: 낮음 = 영향 확인 · 중간 = + 사유(카나리) · 높음 = 사유 + 2인 승인, 1인 환경에서는 실행하지 않고 계획·명령만 · 조직 = 요청서.
- 승인은 spec_hash(명세 + 상태 지문)에 묶이고 24시간 뒤 만료. 실행 직전 상태가 바뀌었으면 다시 검토(TOCTOU 방지).
- 명령은 정해진 템플릿에서 코드가 만들고 실행 전용 계정 가장 플래그(`--impersonate-service-account=guardian-executor@…`)를 붙인다.
- **실제 실행**이 기본으로 켜져 있으며, `--execute-kinds`로 대상을 제한할 수 있다 (비상 시 `--dry-run`으로 명령만 생성).
  서버 운영자의 gcloud 로그인이 `guardian-executor` 를 가장하고, 승인할 때 승인자 본인의 역할과 최근 30분 로그인을 확인한다.
  실행 후 같은 점검 툴로 재점검하고, 실패하면 승인 때 보여 준 롤백만 실행한다. 설정 절차: [docs/04-test-release/RELEASE-PLAN-RUNBOOK.md](04-test-release/RELEASE-PLAN-RUNBOOK.md)
- 저장: SQLite `data/guardian.db` (요청·승인·감사 해시 체인 + LangGraph 체크포인트). 승인 대기 중 서버를 재시작해도 이어진다.
- 필요 패키지: `langgraph-checkpoint-sqlite==3.1.3` (`pip install langgraph-checkpoint-sqlite==3.1.3`).
- 웹: [변경 요청] 탭 — 바뀔 내용 · 보안 검토 · 대안 · 영향 · 되돌리기 · 승인/보류/거절 · "이 변경에 대해 묻기".

## 관리자 + 5대 위험 담당 에이전트 (Phase 3, `guardian/agents/`)

LangGraph StateGraph 로 만든 계층 구조입니다. 관리자 에이전트가 요청을 해석해 위험 담당 에이전트 5개
(가시성·구성·액세스·워크로드·규정 준수)에게 **동시에(Send)** 점검을 나눠 맡기고, 결과를 통합(중복 제거·영역 간 연관·
우선순위·가중 점수)해 답합니다. 질문은 지식 답변 에이전트로, 개선 요청은 권한변경 에이전트로 넘깁니다.

```bash
python -m guardian agent "5대 위험 전체 점검해 줘" --demo             # gcloud 없이 데모 데이터로
python -m guardian agent "액세스 쪽만 봐 줘" --project <PROJECT_ID>
python -m guardian agent "로그 설정 괜찮아?" --project <PROJECT_ID> --llm   # Gemini 해석 (요금 발생)
```

- 위험 담당: **점검 툴은 코드가 모두 실행 → LLM 은 해석만**(요약·위험도·사유 있는 우선순위 조정). 판정은 바꿀 수 없습니다.
- 변경 추천 초안은 코드가 허용된 변경 종류 표(`agents/permission_change/catalog.py`)로만 만듭니다.
- 경로 고정: 하위 에이전트는 끝나면 항상 관리자에게 돌아가고, 하위끼리 직접 부르는 엣지는 없습니다(테스트로 고정).
- 변경 경로 규칙: 사용자 문장에 개선 의사("고쳐 줘" 등)가 코드 규칙으로 확인될 때만 권한변경으로 갑니다. LLM 판단만으로는 열리지 않습니다.
- 웹: [5대 위험 점검] 버튼 · 진행 표시줄(SSE) · 그래프 [5대 위험] 보기 · 항목별 담당 에이전트 의견과 툴 근거 · 못 읽은 항목의 이유와 해결 방법.

## 체크리스트 점검 툴 (Phase 2, `guardian/tools/`)

보안 체크리스트 31개 항목을 5대 위험 영역별 점검 툴(`check_*`)로 판정합니다. **gcloud 조회만** 하며,
허용 목록 밖의 명령(create·update·delete·set·enable 등)은 실행기 단계에서 거부됩니다.

```bash
python -m guardian check --project <PROJECT_ID>                 # 31개 전체
python -m guardian check --project <PROJECT_ID> --area access   # 한 영역 (필요한 자원만 수집)
python -m guardian check --project <PROJECT_ID> --item 1-2 3-4 --json
python -m guardian check --project <PROJECT_ID> --save          # reports/ 에 증적 저장 (5-6 항목)
```

- 판정: 통과 · 위반 · 수동 확인(권한 없음·조직 관리자 영역) · 해당 없음 · 오류. 권한이 없어 못 본 것은 통과로 추측하지 않습니다.
- `collect_inventory` 가 자원을 한 번에(병렬) 읽고, 점검 툴은 그 결과만 보는 결정론적 코드입니다.
- 환경변수 **값**은 규칙 엔진용 메모리에만 있고 결과·Inventory 출력·LLM 입력에는 이름만 나갑니다.
- 에이전트별 툴 묶음(`tools/registry.py`): 가시성 5 · 구성 6 · 액세스 8 · 워크로드 7 · 규정 준수 5. 관리자·지식 답변 에이전트에는 점검·변경 툴이 없습니다.

## 지식 답변 에이전트 (Phase 1, `guardian/agents/qa/`)

질문 → 지식베이스 유사도 검색(TF-IDF 글자 n-gram) → 적합성 확인(Gemini) → 맞으면 **지식베이스 원문**,
아니면 내부 정보를 지운 질의로 **웹 검색**(Gemini Google 검색 연동) → 답변 + 출처 + **지식 후보** 저장.
후보는 관리자가 승인해야 `knowledge_base/entries/learned/*.md` 로 추가됩니다 (검증 통과 필수). 설정 변경 툴은 없습니다.

```bash
python -m guardian kb ask "TLS가 뭐야?"                       # 지식베이스만 (LLM 호출 없음)
python -m guardian kb ask "..." --llm --project <PROJECT_ID>  # 적합성 확인·웹 검색까지 (Vertex AI 요금 발생)
python -m guardian kb eval                                    # 평가 질문으로 기준점 측정 (LLM 없음)
python -m guardian kb eval --llm --project <PROJECT_ID>       # 적합성 확인까지 측정 (질문 87개 = 호출 약 87회)
python -m guardian kb eval --gate                             # 회귀 게이트: 기준선보다 나빠지면 종료 코드 1 (CI)
python -m guardian kb eval --update-baseline                  # 좋아졌을 때 기준선(knowledge_base/eval/baseline.json) 올리기
python -m guardian kb candidates --status pending             # 지식 후보 목록
python -m guardian kb decide KC-20261201-0001 approve --by admin
```

- 기준점은 `knowledge_base/kb.yaml` 의 `retrieval` (측정값: threshold 0.17 · strict_threshold 0.7 · top_k 3).
- 후보·결정 기록은 SQLite `data/guardian.db` (환경변수 `GUARDIAN_DB` 로 바꿀 수 있음). 지식 원본은 Markdown 파일뿐.
- 웹 화면: 챗봇 답변에 출처 배지(지식베이스 / 검색 기반 · 미검증 · AI 생성), 취약점 상세의 [이 항목은 무슨 뜻이야?]. 지식 후보 승인은 관리자 페이지(`/admin`)에서 편집·미리보기·검증 후.
- 실제 Gemini 평가(2026-12-02, 87문항): 지식베이스 정답 **100%** · 함정 오답 **0%**.
- LLM 없이(`--no-llm`) 실행하면 확실한 질문만 지식베이스로 답하고, 나머지는 가까운 항목 3개 + "관리자에게 질문 남기기".

## 테스트 데이터 (`tests/fixtures/`)

서비스 계정 교체 실습(2026-11-30)의 **실제 수정 전/후 리비전** gcloud JSON 입니다.
`python scripts/fetch_fixtures.py` 로 다시 받을 수 있습니다 (조회만, 설정 변경 없음).
비밀처럼 보이는 환경변수 값은 앞 4글자만 남기고 `x` 로 가려 저장합니다.

## 로그인 · 관리자 · 개인정보 (선택 기능)

- `--oauth-client <Google OAuth 클라이언트 JSON>` (또는 `GUARDIAN_OAUTH_CLIENT_FILE`)을 주면 **Google 로그인 필수**가 됩니다.
  각 사용자는 **본인 Google 계정의 읽기 전용 권한**으로 자기 프로젝트만 점검하고, 분석 결과·변경 요청·대화 기억은 사용자별로 분리됩니다.
- 관리자는 `--admins` / `GUARDIAN_ADMINS` 의 이메일. `/admin` 에서 지식 후보 승인, 지식베이스 보기, 만 14세 미만 가입 확인.
- 가입 동의(약관·수집이용·처리방침·AI 고지 구분 동의), 만 14세 미만 법정대리인 동의, `/privacy` · `/terms`, `/account` 에서 탈퇴(실제 파기).
- 설정 방법, 보안 대응표, 탈퇴 점검 결과, SQLite 저장 항목: [docs/login-privacy.md](login-privacy.md)
- 주지 않으면 예전처럼 로그인 없는 로컬 모드(127.0.0.1 · 이 PC 의 gcloud 계정)입니다.

## 웹 화면 (그래프 + 챗봇)

- **대상 선택**: 접근 가능한 GCP 프로젝트를 골라 실시간 분석하거나, gcloud 로 내보낸 설정 폴더를 업로드 (클라우드 접속 없음)
  ```bash
  gcloud run services describe 서비스 --region=리전 --format=export > 서비스.yaml
  gcloud run services get-iam-policy 서비스 --region=리전 --format=json > 서비스-iam.json
  ```
  IAM 파일이 없으면 IAM-01 은 판정하지 않습니다.
- **그래프**: [점수 영역] 프로젝트 → 점수 영역(IAM·네트워크·데이터·공급망·가용성) → 취약점 → 서비스 / [서비스별] 프로젝트 → 서비스 → 취약점 / [5대 위험] 위험 영역 → 체크리스트 항목 → 자원. 접기/펼치기, 드래그 이동, 휠 확대
- **서비스 선택**: 위쪽 '서비스' 상자에서 하나만 고르면 그 서비스만 분석 (빠름)
- **서비스 선택 막대**: 그래프 위 칩에서 서비스(Cloud Run 앱)를 고르면 그 서비스의 점수·취약점만 표시
- **상세 패널**: 노드를 누르면 근거·예상 위험·개선 방향·제안 명령·바꾸면 영향받는 것
- **챗봇**: 선택한 취약점을 주제로 "왜 위험해? / 어떻게 고쳐? / 바꾸면 뭐가 영향받아?" 답변 (규칙 기반, LLM 아님)
- 분석 결과는 서버 메모리에만 최근 20개 보관, 업로드 파일은 디스크에 저장하지 않습니다.

## 챗봇 LLM (Vertex AI Gemini)

- 기본으로 `gemini-3.8-flash` (Vertex AI, location `global`)를 **로그인된 gcloud 토큰**으로 호출합니다. API 키를 쓰거나 저장하지 않습니다.
  웹 챗봇 · 지식 답변 · 관리자/위험 담당 에이전트 · 권한변경 에이전트가 모두 같은 설정을 씁니다.
- 연결 확인부터 해 보세요 (짧은 호출 1번, 소액 요금, 클라우드 설정은 바꾸지 않음):
  ```bash
  gcloud auth login
  python -m guardian llm-check --project <PROJECT_ID>
  python -m guardian web --project <PROJECT_ID>              # 화면 맨 위 '챗봇' 에서 질문
  python -m guardian kb ask "TLS가 뭐야?" --llm --project <PROJECT_ID>
  python -m guardian agent "5대 위험 전체 점검해 줘" --project <PROJECT_ID> --llm
  ```
  실패하면 안내가 함께 나옵니다: 403 = Vertex AI API(aiplatform.googleapis.com)가 꺼져 있거나 `roles/aiplatform.user` 가 없음, 404 = 모델·위치 확인.
- 모델·위치·프로젝트 바꾸기: `--llm-model` / `--llm-location` / `--llm-project`, 또는 환경변수 `GUARDIAN_LLM_MODEL` / `GUARDIAN_LLM_LOCATION` / `GUARDIAN_LLM_PROJECT`.
  `gemini-3.8-flash` 는 `global` · `us` · `eu` 에서 쓸 수 있고 서울(asia-northeast3)은 지원하지 않습니다.
  예) `$env:GUARDIAN_LLM_MODEL = "gemini-4-neon"` (Model Garden 에서 사용 가능 여부를 먼저 확인)
- 생각(thinking) 토큰도 출력 한도(8192) 안에서 쓰입니다. 답 없이 끝나면(`finishReason=MAX_TOKENS`) 오류로 알리고 규칙 기반으로 넘어갑니다.
- LLM 은 대화 이해와 도구 호출만 합니다: `get_overview`, `get_service`, `explain_finding`, `set_public`, `analyze_project`, `list_rules`.
  판정·점수·수정 명령은 규칙 엔진 결과만 쓰고, 명령은 LLM 이 아니라 엔진이 만든 것을 별도 블록으로 표시합니다.
- 환경변수 값 같은 비밀은 LLM 에 보내지 않습니다. 도구 결과 속 문자열은 '데이터'로만 다루도록 지시합니다(프롬프트 인젝션 방어).
- 그래도 모델이 지시를 따를 수 있다고 보고: 위험 담당의 우선순위·위험도 조정은 한 단계까지, 입력에 없는 `gcloud` 등 명령이나 링크를 쓴 AI 글은 코드가 만든 글(템플릿·승인된 원문·검색 근거)로 바꿔 보여 줍니다 (ADR-0012).
- LLM 호출이 실패하면 규칙 기반 챗봇으로 자동 전환합니다. 끄려면 `--no-llm`, 모델 변경은 `--llm-model`.
- 호출한 만큼 프로젝트(Vertex AI)에 비용이 발생합니다.
