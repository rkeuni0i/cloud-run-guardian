# 시퀀스 다이어그램

2026-12-02 기준 실제 코드 흐름입니다. (참여자: 브라우저 · 웹 서버 · 에이전트 · Google)

## 1. Google 로그인과 가입

```mermaid
sequenceDiagram
  autonumber
  actor U as 사용자
  participant B as 브라우저
  participant S as guardian 서버
  participant G as Google OAuth
  U->>B: [Google로 로그인]
  B->>S: GET /auth/google
  S->>S: state · nonce · PKCE verifier 생성 (Pending, 10분)
  S-->>B: 303 → Google 동의 화면 (읽기 전용 범위)
  B->>G: 계정 선택 · 동의
  G-->>B: 303 → /auth/callback?state&code
  B->>S: GET /auth/callback
  S->>G: code + verifier → 토큰 교환
  G-->>S: access_token · id_token
  S->>S: id_token 검증 (서명·발급자·대상·nonce·email_verified)<br/>필수 범위 확인 · HMAC 가명 번호 계산
  alt 처음 로그인
    S-->>B: 303 /signup (가입 티켓 쿠키)
    U->>B: 필수 동의 · 나이 선택
    B->>S: POST /api/signup (CSRF)
    alt 만 14세 미만
      S->>S: status = pending (법정대리인 정보 저장)
    end
  end
  S->>S: 새 세션 ID 발급 (HttpOnly, guardian_sid_{포트})
  S-->>B: 303 / (점검 화면)
```

## 2. 프로젝트 분석 (규칙 엔진)

```mermaid
sequenceDiagram
  autonumber
  actor U as 사용자
  participant B as 브라우저
  participant S as 웹 서버
  participant T as Google API REST (사용자 토큰)
  U->>B: 프로젝트·서비스 선택 → [분석]
  B->>S: POST /api/analyze/project {project, service?, public}
  S->>S: 세션 → Principal · 접근 가능 프로젝트인지 확인
  par 서비스별 병렬 (최대 8개)
    S->>T: run services describe
    S->>T: run services get-iam-policy
  end
  T-->>S: 설정 JSON
  S->>S: 규칙 5개 판정 → 점수 영역 5개 → 100점 환산
  S-->>B: 그래프 · 점수 · 서비스 요약 (analysis_id)
  B->>U: 점수 영역 그래프, 경과 시간 표시
```

## 3. 5대 위험 점검 (관리자 → 위험 담당 ×5)

```mermaid
sequenceDiagram
  autonumber
  participant B as 브라우저
  participant SUP as 관리자 에이전트
  participant INV as collect_inventory
  participant R as 위험 담당 ×5
  participant L as Gemini
  B->>SUP: POST /api/agent/run "5대 위험 전체 점검해 줘" (SSE)
  SUP->>SUP: 요청 해석 (코드 규칙 + LLM)
  SUP->>INV: 자원 수집 (섹션 12개 병렬, 3분 캐시)
  INV-->>B: progress 이벤트 (수집 n/12)
  par Send 병렬
    SUP->>R: Task(영역, 항목, 자원)
    R->>R: 자기 영역 점검 툴 모두 실행 (코드)
    R->>L: 결과 해석 · 우선순위 조정 사유
    R-->>SUP: Review (판정·요약·추천 초안)
  end
  SUP->>SUP: 통합: 중복 제거 · 영역 간 연관 · P0~P2 · 점수
  SUP-->>B: result 이벤트 → 5대 위험 그래프
```

## 4. 변경 요청 → 승인 → 실행 (권한변경 에이전트)

```mermaid
sequenceDiagram
  autonumber
  actor U as 사용자(요청자=승인자)
  participant B as 브라우저
  participant SUP as 관리자 에이전트
  participant CR as 권한변경 에이전트 (CR별 thread)
  participant DB as SQLite
  participant X as GcloudExecutor
  participant GCP as Google Cloud
  U->>B: 위반 노드 [개선 요청 만들기] / "1-5 고쳐 줘"
  B->>SUP: POST /api/agent/run
  SUP->>SUP: 개선 의사 코드 규칙 확인
  SUP->>CR: submit (requester = 로그인 회원)
  CR->>CR: intake → policy_check(코드) → impact_preview → security_review
  CR->>DB: 상태·감사 기록 (해시 체인)
  CR-->>CR: approval_gate: interrupt() — 승인 대기
  SUP-->>B: "변경 요청 1건 · 승인 대기"
  U->>B: [변경 요청] 탭 → 상세 (바뀔 내용·영향·되돌리기)
  U->>B: 영향 확인 체크 (+ 사유) → [승인하고 실제로 실행]
  B->>CR: POST /api/changes/{id}/decision {spec_hash, impact_ack} (CSRF)
  CR->>CR: 최근 30분 로그인? 승인자 역할 확인 (get-iam-policy)
  CR->>CR: Command(resume) → freshness_check (etag·리비전)
  alt 실제 실행 켜짐 + 허용 종류
    CR->>X: 승인된 단계 명령
    X->>X: 허용 명령·금지 플래그 검사, 가장 플래그 강제
    X->>GCP: gcloud … --impersonate-service-account=guardian-executor@…
    CR->>CR: verifier: 같은 점검 재실행 (지문 변경 + 위반 해소)
    alt 실패
      CR->>X: 승인 때 보여 준 롤백 단계만
    end
  else 명령만 생성 / 계획·명령만
    CR->>CR: 명령만 생성 (실행 안 함)
  end
  CR->>DB: record_audit
  CR-->>B: events (SSE) → 결과 카드
```

## 5. 질문 → 지식베이스 / 검색 → 관리자 승인

```mermaid
sequenceDiagram
  autonumber
  actor U as 사용자
  actor A as 관리자
  participant QA as 지식 답변 에이전트
  participant KB as 지식베이스 (TF-IDF)
  participant L as Gemini (+ 검색)
  participant DB as SQLite
  U->>QA: POST /api/qa/ask "TLS가 뭐야?"
  QA->>KB: 유사도 검색 상위 3개
  alt 점수 ≥ 0.17
    QA->>L: 적합성 확인
  end
  alt 적합
    QA->>DB: 사용 횟수 +1
    QA-->>U: 승인 원문 + 배지 "지식베이스 · 항목 · 버전"
  else 부적합 / 점수 미달
    QA->>QA: 내부 정보 제거 (프로젝트 ID·서비스·이메일·IP)
    QA->>L: 검색 grounding 답변
    QA->>DB: 지식 후보 저장 (비슷하면 합치고 횟수 +1)
    QA-->>U: "검색 기반 · 미검증 · AI 생성" + 출처
  end
  A->>DB: /admin 지식 후보 → 편집 → 미리보기 → 검증
  A->>QA: 승인 (최근 30분 로그인, CSRF)
  QA->>KB: entries/learned/*.md 생성 → 인덱스 갱신
```

## 6. 탈퇴 (실제 파기)

```mermaid
sequenceDiagram
  autonumber
  actor U as 사용자
  participant S as 웹 서버
  participant DB as SQLite
  participant G as Google OAuth
  U->>S: DELETE /api/me {confirm: "탈퇴"} (CSRF)
  S->>DB: 변경 요청·승인 DELETE + LangGraph thread delete_thread
  S->>DB: 지식 후보의 요청자 정보 삭제
  S->>DB: 감사 기록: 내용 NULL + erased_at (해시는 유지) + "erased" 선언 행
  S->>DB: users DELETE → secure_delete · WAL checkpoint
  S->>S: 서버 메모리: 분석 결과 · 대화 기억 · 세션 삭제
  S->>G: 토큰 철회 (revoke)
  S-->>U: 200 + Clear-Site-Data (쿠키·저장소·캐시)
```
