# SRS · Cloud Run Guardian 요구사항 명세서

| 항목 | 내용 |
|---|---|
| 버전 | 1.0 · 2026-12-02 |
| 범위 | 웹 서비스(`python -m guardian web`) · CLI · 에이전트 4종 · 지식베이스 |
| 표기 | 상태: ✅ 구현 · 🟡 일부 · ⬜ 예정 / 검증: 자동 테스트 파일 또는 수동(TC 번호, [TEST-CASES.md](../04-test-release/TEST-CASES.md)) |

---

## 1. 기능 요구사항 (FR)

### 1.1 인증·회원 (AUTH)

| ID | 요구사항 | 상태 | 검증 |
|---|---|---|---|
| FR-AUTH-01 | Google OIDC 로그인 (state · nonce · PKCE S256 · id_token 서명·발급자·대상 검증 · 이메일 인증 확인) | ✅ | test_auth |
| FR-AUTH-02 | 요청 범위는 `openid email` + 읽기 전용(`cloud-platform.read-only`, `run.readonly`, `compute.readonly`, `devstorage.read_only`). 필수 범위를 거부하면 로그인 실패 처리 | ✅ | test_auth |
| FR-AUTH-03 | 처음 로그인하면 가입 화면: 개인정보 처리방침·이용약관·수집·이용 동의(필수)와 AI 고지 확인, 나이 확인 | ✅ | test_auth · TC-AUTH-02 |
| FR-AUTH-04 | 만 14세 미만은 법정대리인 이름·연락처·동의를 받고, 관리자가 확인하기 전까지 `pending` (API 403) | ✅ | test_auth |
| FR-AUTH-05 | 세션: HttpOnly · SameSite=Lax, 로그인마다 새 ID, 30분 미사용·Google 토큰 만료 시 종료, 쿠키 이름에 포트 포함 | ✅ | test_auth |
| FR-AUTH-06 | 민감 작업(지식 후보 결정·회원 파기·실제 실행 승인)은 최근 30분 안에 로그인한 경우만 (아니면 401 `reauth`) | ✅ | test_auth |
| FR-AUTH-07 | 탈퇴: "탈퇴" 입력 확인 → 회원·변경 요청·대화 체크포인트·지식 후보 요청자 정보 DELETE, 감사 기록 내용 파기(해시 유지), Google 토큰 철회, `Clear-Site-Data` | ✅ | test_auth · TC-AUTH-05 |
| FR-AUTH-08 | 관리자는 `--admins` 이메일만. `/admin`·관리자 API는 그 외 403 | ✅ | test_auth |
| FR-AUTH-09 | `--oauth-client` 없이 실행하면 로그인 없는 로컬 모드(127.0.0.1, PC의 gcloud 계정) | ✅ | test_web |

### 1.2 점검 (SCAN)

| ID | 요구사항 | 상태 | 검증 |
|---|---|---|---|
| FR-SCAN-01 | 사용자 권한으로 접근 가능한 프로젝트 목록만 선택 가능 (목록 밖 ID는 400) | ✅ | test_web |
| FR-SCAN-02 | 프로젝트 전체 또는 서비스 하나만 분석 (`service`), 서비스 목록 2분 캐시 | ✅ | test_web |
| FR-SCAN-03 | 규칙 엔진 5개로 판정, 점수 영역 5개(IAM 30 · 네트워크 25 · 데이터 20 · 공급망 15 · 가용성·감사 10)로 100점 환산 | ✅ | test_rules · test_scoring_collect |
| FR-SCAN-04 | 공개 의도 서비스 지정(`public`) 후 다시 점검 | ✅ | test_web |
| FR-SCAN-05 | gcloud로 내보낸 설정 폴더 업로드 분석 (클라우드 접속 없음, 디스크 저장 없음) | ✅ | test_web |
| FR-SCAN-06 | 체크리스트 점검 툴 31개: 통과·위반·수동 확인·해당 없음·오류. 권한이 없어 못 본 것은 통과로 추측하지 않고 **이유와 해결 방법**을 함께 반환 | ✅ | test_tools |
| FR-SCAN-07 | 자원 수집은 병렬(서비스 IAM 8개 · 섹션 12개 동시), 결과 3분 캐시 ("새로·다시·최신"이면 무시) | ✅ | test_agents |
| FR-SCAN-08 | 그래프 보기: 점수 영역 / 서비스별 / 5대 위험, 노드 선택 시 근거·위험·개선 방향·명령·영향 | ✅ | TC-UI-01 |

### 1.3 에이전트 (AGENT)

| ID | 요구사항 | 상태 | 검증 |
|---|---|---|---|
| FR-AGENT-01 | 관리자 에이전트가 요청을 해석(전체 점검·영역만·설명·고쳐 줘·직접 변경)하고 담당에게 배분 | ✅ | test_agents |
| FR-AGENT-02 | 위험 담당 5개(가시성 5 · 구성 6 · 액세스 8 · 워크로드 7 · 규정 준수 5)를 병렬(Send) 실행, 끝나면 항상 관리자에게 복귀 | ✅ | test_agents |
| FR-AGENT-03 | 위험 담당은 자기 영역 점검 툴만 사용 (다른 영역 툴 호출 시 오류) | ✅ | test_agents |
| FR-AGENT-04 | 점검 툴은 코드가 모두 실행하고 LLM은 해석만. 우선순위 조정은 사유 필수 | ✅ | test_agents |
| FR-AGENT-05 | 사용자 문장에 개선 의사("고쳐 줘·옮겨 줘·제한해" 등)가 코드 규칙으로 확인될 때만 권한변경 경로를 연다 | ✅ | test_agents |
| FR-AGENT-06 | 진행 상황을 SSE로 스트리밍 (진행률 %, 담당별 상태) | ✅ | test_agents · TC-UI-03 |
| FR-AGENT-07 | 관리자 대화 기억은 사용자별로 분리 | 🟡 서버 메모리 | test_auth |
| FR-AGENT-08 | 변경 완료 후 해당 담당 재점검 → 점수·체크리스트 갱신 | ⬜ | — |

### 1.4 변경 요청 (CR)

| ID | 요구사항 | 상태 | 검증 |
|---|---|---|---|
| FR-CR-01 | 그래프 위반 노드·체크리스트 항목·챗봇 문장으로 변경 요청 생성, 요청자는 로그인 회원 | ✅ | test_changes · test_auth |
| FR-CR-02 | 허용 목록 13종만 처리, 그 밖은 '지원 안 함'으로 기록. 조직 범위는 관리자 요청서 | ✅ | test_changes |
| FR-CR-03 | 보안 방향(개선·중립·저하)은 변경 후 상태로 같은 점검을 다시 돌려 코드가 판정 | ✅ | test_changes |
| FR-CR-04 | 영향 미리보기: 영향·비용·되돌리기·상태 지문 | ✅ | test_changes |
| FR-CR-05 | 위험도별 승인: 낮음 = 영향 확인 체크 · 중간 = + 사유 · 높음 = 계획·명령만(1인) · 조직 = 요청서 | ✅ | test_changes |
| FR-CR-06 | 승인은 spec_hash에 묶이고 24시간 후 만료, 거절·보류는 사유 필수 | ✅ | test_changes |
| FR-CR-07 | 실행 직전 최신성 확인: etag·리비전이 다르면 다시 검토하고 이전 승인 무효 | ✅ | test_changes |
| FR-CR-08 | 실행 방식: 실제 실행 / 명령만 생성 (실행 안 함) / 계획·명령만. 화면 버튼 문구가 방식에 맞게 바뀜 | ✅ | test_execute · TC-CR-03 |
| FR-CR-09 | 실제 실행 승인 시 승인자 본인의 프로젝트 IAM 역할 확인(종류별 허용 역할) | ✅ | test_auth |
| FR-CR-10 | 실행 후 같은 점검 툴로 재점검(상태 지문 변경 + 대상 위반 해소), 실패 시 승인 때 보여 준 롤백만 실행 | ✅ | test_execute |
| FR-CR-11 | 변경 요청 목록·상세·결정·이벤트는 요청자 본인만 | ✅ | test_auth |
| FR-CR-12 | 카나리(트래픽 0% → 확인 → 전환) 단계 적용 | ⬜ Phase 6 | — |
| FR-CR-13 | 2인 승인(요청자 ≠ 승인자) | ⬜ Phase 7 | — |

### 1.5 지식 답변 (QA · KB)

| ID | 요구사항 | 상태 | 검증 |
|---|---|---|---|
| FR-QA-01 | 지식베이스 유사도 검색(TF-IDF 글자 n-gram, 상위 3개, 기준점 0.17) | ✅ | test_qa |
| FR-QA-02 | LLM 적합성 확인. LLM이 없으면 엄격 기준점(0.7) + 의도 규칙 | ✅ | test_qa |
| FR-QA-03 | KB 답변은 승인 원문 그대로 + 맥락, 배지 "지식베이스 · 항목 ID · 버전" | ✅ | test_qa |
| FR-QA-04 | 검색 전 프로젝트 ID·서비스 이름·이메일·IP 제거 | ✅ | test_qa |
| FR-QA-05 | 검색 답변은 "검색 기반 · 미검증 · AI 생성" + 출처, 지식 후보 저장(비슷하면 합치고 횟수 +1) | ✅ | test_qa |
| FR-QA-06 | 관리자: 후보 편집 → 미리보기 → 검증 → 승인·수정 후 승인·보류·거절 → Markdown 생성 + 인덱스 갱신 | ✅ | test_qa · test_auth |
| FR-QA-07 | 지식베이스 항목 사용 횟수 기록 (개인정보 없음) | ✅ | test_qa |
| FR-KB-01 | `kb validate`: 형식·연결·내부 식별자·비밀 값 검사, learned 항목은 출처 URL 필수 | ✅ | test_kb |

### 1.6 관리자 페이지 (ADMIN)

| ID | 요구사항 | 상태 | 검증 |
|---|---|---|---|
| FR-ADM-01 | 개요: 회원 수·대기 항목·설정 경고(처리방침 빈칸, 실행 설정) | ✅ | TC-ADM-01 |
| FR-ADM-02 | 가입 확인: 법정대리인 연락처는 가려서, 원문 열람·확인(방법·메모)·거절(사유)은 감사 기록 | ✅ | test_auth |
| FR-ADM-03 | 감사 기록: 날짜별 타임라인 · 분류(변경 요청/관리자 결정/개인정보) · 검색 · 해시 체인 상태 | ✅ | TC-ADM-03 |
| FR-ADM-04 | 회원 요청: 회원 번호로 열람(기록됨)·파기(사유 + "파기" 입력) | ✅ | test_auth |
| FR-ADM-05 | 감사 기록 파일 내보내기 | ⬜ | — |

## 2. 비기능 요구사항 (NFR)

| ID | 분류 | 요구사항 | 상태 |
|---|---|---|---|
| NFR-SEC-01 | 보안 | 모든 상태 변경 API에 CSRF 토큰 + Origin 확인 | ✅ |
| NFR-SEC-02 | 보안 | 정적 화면 CSP `script-src 'self'`, 인라인 스크립트·스타일 없음, 텍스트는 `textContent`로만 | ✅ |
| NFR-SEC-03 | 보안 | 비밀 값(환경변수 값·시크릿 원문)은 상태·화면·LLM 입력·기록에 저장하지 않음 (이름만) | ✅ |
| NFR-SEC-04 | 보안 | 실행기: 정해진 쓰기 명령만, 금지 플래그 차단, 가장 플래그 강제, `shell=False` | ✅ |
| NFR-SEC-05 | 보안 | 감사 기록 append-only + 해시 체인 v2 (내용 파기 후에도 체인 검증 가능) | ✅ |
| NFR-SEC-06 | 보안 | 검색 결과·툴 결과 속 문장은 데이터로만 취급 (프롬프트 인젝션 대비). 모델이 따르더라도 조정은 한 단계, 입력에 없는 명령·링크는 출력하지 않음 — `tests/test_prompt_injection.py` (ADR-0012) | ✅ |
| NFR-SEC-07 | 보안 | 질문 맥락은 로그인 사용자 본인의 변경 요청만 사용 | ✅ |
| NFR-PRV-01 | 개인정보 | 이메일·이름·사진 미저장, HMAC 가명 회원 번호, 최소 수집 | ✅ |
| NFR-PRV-02 | 개인정보 | 삭제는 실제 DELETE + `secure_delete` + WAL 정리 ("숨기기 처리" 없음) | ✅ |
| NFR-PRV-03 | 개인정보 | 처리방침에 운영자·개인정보 보호책임자 표시 | 🟡 빈칸 |
| NFR-PERF-01 | 성능 | 서비스 하나 분석 10초 안팎, 전체는 병렬 수집 (기존 순차 대비 단축) | ✅ |
| NFR-PERF-02 | 성능 | 정적 파일 `Cache-Control: no-cache` (배포 후 옛 화면 방지) | ✅ |
| NFR-REL-01 | 신뢰성 | 승인 대기 중 서버를 재시작해도 이어서 진행 (SQLite 체크포인터) | ✅ |
| NFR-REL-02 | 신뢰성 | LLM 실패 시 규칙 기반 답변으로 자동 전환 | ✅ |
| NFR-UX-01 | 사용성 | 한국어 쉬운 문장, 장식 이모지 대신 SVG 아이콘, 패널 폭·글자 크기 조절 | ✅ |
| NFR-UX-02 | 사용성 | 오류 메시지에 이유와 다음 행동(예: "다시 로그인") 포함 | ✅ |
| NFR-COST-01 | 비용 | 전체 점검 1회당 LLM 호출 약 8회 이하, 호출 수·토큰 기록 | ⬜ 미측정 |
| NFR-TEST-01 | 품질 | 자동 테스트 전부 통과 (현재 342개) · 지식 답변 평가 지표가 기준선보다 나빠지지 않음 (CI 게이트, ADR-0013) | ✅ |

## 3. 외부 인터페이스

| 대상 | 방식 | 권한 |
|---|---|---|
| Google OAuth / OIDC | `accounts.google.com`, `oauth2.googleapis.com` | 사용자 동의 |
| Google Cloud (조회) | Google API REST 직접 호출 + 사용자 접근 토큰(요청 헤더, 메모리만) · 로컬 모드는 PC gcloud 토큰 ([ADR-0009](../03-development/adr/0009-rest-reader.md)). `GUARDIAN_RUNNER=gcloud` 면 gcloud CLI | 읽기 전용 범위 · GET만 |
| Google Cloud (변경) | `gcloud … --impersonate-service-account=guardian-executor@…` | 실행 계정 최소 권한 |
| Vertex AI Gemini | REST `generateContent` (+ Google 검색 grounding) | 서버 gcloud 토큰 |

API 상세: [API.md](../02-design/API.md) · 데이터: [ERD.md](../02-design/ERD.md)
