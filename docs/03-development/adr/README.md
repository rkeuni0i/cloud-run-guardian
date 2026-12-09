# ADR (Architecture Decision Record)

중요한 기술 결정의 배경·대안·결과를 짧게 남깁니다. 새 결정은 다음 번호로 파일을 추가하고, 결정을 바꾸면 기존 ADR의 상태를 '대체됨 → ADR-XXXX'로 고칩니다.

| 번호 | 결정 | 날짜 |
|---|---|---|
| [ADR-0001](0001-stategraph-supervisor.md) | 관리자 에이전트를 StateGraph로 직접 구성 | 2026-11-30 |
| [ADR-0002](0002-code-runs-tools-llm-interprets.md) | 위험 담당은 코드가 점검 툴을 모두 실행하고 LLM은 해석만 | 2026-11-30 |
| [ADR-0003](0003-tfidf-retrieval.md) | 지식 검색은 TF-IDF 글자 n-gram 유지 (하이브리드는 조건부) | 2026-12-02 |
| [ADR-0004](0004-user-oauth-readonly.md) | 사용자 본인 Google 계정의 읽기 전용 권한으로 조회 | 2026-12-01 |
| [ADR-0005](0005-executor-impersonation.md) | 변경은 전용 실행 계정(guardian-executor) 가장으로만 | 2026-12-02 |
| [ADR-0006](0006-audit-hash-chain-v2.md) | 감사 기록 해시 체인 v2: 내용 해시와 체인 해시 분리 | 2026-12-01 |
| [ADR-0007](0007-pseudonymous-user-id.md) | 회원은 HMAC 가명 번호로 식별, 이메일은 저장하지 않음 | 2026-12-01 |
| [ADR-0008](0008-port-scoped-session-cookie.md) | 세션 쿠키 이름에 포트를 붙인다 | 2026-12-02 |
| [ADR-0009](0009-rest-reader.md) | Google Cloud 조회는 gcloud 대신 REST로 직접 | 2026-12-02 |
| [ADR-0010](0010-public-demo-mode.md) | 공개 데모는 같은 앱의 데모 전용 모드로, 익명 방문자별 분리 | 2026-12-08 |
| [ADR-0011](0011-llm-usage-metering.md) | LLM 사용량은 호출 한 곳에서 숫자만 기록, 비용은 읽을 때 날짜별 단가로 | 2026-12-09 |
| [ADR-0012](0012-prompt-injection-damage-limits.md) | 프롬프트 인젝션은 '따라도 피해가 없게' — 조정 한 단계, 지어낸 명령·링크 차단 | 2026-12-09 |
| [ADR-0013](0013-eval-regression-gate.md) | 지식 답변 평가는 '나빠지지 않음'을 CI 로 — LLM 없는 결정적 지표 + 기준선 파일 | 2026-12-09 |
| [ADR-0014](0014-private-instance-iap.md) | 비공개 실제판은 IAP(또는 Cloud Run IAM 인증) + 앱 로그인, 조회는 본인 토큰, 실행·영구 저장은 아직 없음 | 2026-12-09 |
