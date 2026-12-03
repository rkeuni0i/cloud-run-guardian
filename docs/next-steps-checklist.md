# guardian 다음 단계 체크리스트

2026-12-02 작성 · 2026-12-03 발표 후 갱신. **새로 할 일의 우선순위 목록은 [plan-implementation-status.md](plan-implementation-status.md) 3장** 에 있습니다. 이 문서는 직접 확인 절차와 그때 메모한 항목입니다.

REST 직접 조회, 서비스별 5대 위험, 실제 실행 기본값, 재검토 2종, 중복 방지, 관리자 바로 이동, 재인증 30분이 반영됐습니다.
명령은 모두 `guardian/` 폴더에서 실행합니다. 클라우드 설정을 바꾸는 명령은 없습니다 (LLM 호출 요금만 발생).

---

## A. 직접 확인해 보기 (Vertex AI 연결)

### A-1. 준비
- [ ] `gcloud auth login` 으로 로그인 (지금 로그인된 계정 확인: `gcloud auth list`)
- [ ] LLM 을 부를 프로젝트에 Vertex AI API(`aiplatform.googleapis.com`)가 켜져 있는지 확인: `gcloud services list --enabled --project=<PROJECT_ID> --filter="name:aiplatform"`
  - 꺼져 있다면 **켜는 것은 프로젝트 설정 변경**입니다. 교육기관 계정이면 담당자에게 먼저 확인하세요.
- [ ] 내 계정에 `roles/aiplatform.user`(또는 그 이상)가 있는지 확인
- [ ] 연결 확인: `python -m guardian llm-check --project <PROJECT_ID>` → `✅ 연결됨 · 모델 gemini-3.8-flash` 가 나오면 성공
  - 403 = API 꺼짐/권한 없음, 404 = 모델·위치 오류 (안내 문구가 함께 나옴)
- [ ] 이미 켜 둔 웹 서버(포트 8765)는 **다시 시작**해야 고친 지식베이스 문장과 LLM 설정이 반영됨

### A-2. 지식 답변 에이전트 (📚 / 🔎)
- [ ] `python -m guardian web --project <PROJECT_ID>` 실행 → 시작 메시지에 `LLM: Vertex AI gemini-3.8-flash · 위치 global` 확인
- [ ] 지식베이스에 있는 질문: "TLS가 뭐야?", "SCC 경고는 얼마나 자주 봐?" → 📚 배지 + **검토한 문장 그대로** 나오는지
- [ ] 주제는 같지만 다른 걸 묻는 질문: "Secret Manager 요금은 얼마야?" → 지식베이스로 답하지 않고 🔎 검색으로 넘어가는지
- [ ] 지식베이스에 없는 질문 → 🔎 검색 기반·미검증 배지 + 출처 링크 + [지식 후보] 탭에 후보가 생기는지
- [ ] 질문에 프로젝트 ID·서비스 이름·이메일을 넣었을 때, 검색으로 나가는 질문에서 지워지는지 (후보 상세에서 확인)
- [ ] 그래프에서 취약점을 고른 뒤 질문 → 답 아래 "지금 보고 있는 항목에 적용하면" 단락이 **사실을 지어내지 않는지**
- [ ] 후보 승인 → `knowledge_base/entries/learned/` 에 파일이 생기고, 같은 질문에 이제 📚 로 답하는지

### A-3. 5대 위험 점검 (관리자 + 위험 담당 에이전트)
- [ ] 화면 [5대 위험] 또는 `python -m guardian agent "5대 위험 전체 점검해 줘" --project <PROJECT_ID> --llm`
- [ ] 결과가 콘솔에서 직접 본 상태와 맞는지 (영역별로 2~3개씩 표본 확인)
- [ ] 권한이 없어 못 읽은 항목이 '위반'이 아니라 **수동 확인**으로 표시되는지
- [ ] LLM 이 우선순위를 바꾼 항목에 사유가 붙어 있고, 위반이 아닌 항목은 건드리지 않았는지

### A-4. 권한변경 에이전트 (실제 실행 기본 · `--dry-run` 시 명령만)
- [ ] 챗봇에 "1-2 고쳐 줘" → [변경 요청] 탭에서 승인 대기 → 영향 확인 체크 후 승인 → **명령만 생성되고 실행되지 않는지** (1-5·1-3·4-1 외)
- [ ] "minutes-agent 누구나 호출하게 열어 줘" → ⚠️ 보안 저하 판정, 대안 제시, 사유 필수
- [ ] LLM 의 요청 해석·보안 검토 문장이 자연스러운지 (지금까지는 가짜 LLM 으로만 테스트함)
- [ ] 감사 기록 위·변조 검사: `python -m guardian changes audit`

### A-5. 검색 성능 측정 (LLM 포함)
- [ ] `python -m guardian kb eval --llm --project <PROJECT_ID>` (추가 평가 질문 `handoff/gemini/kb-eval-extra.yaml` 병합 여부 결정 후)
- [ ] 결과에서 지식베이스 오답(엉뚱한 항목으로 답함)이 0~1개 수준인지

---

## B. 검토가 필요한 내용

### B-1. 결정이 필요한 것
- [ ] **기본 모델**: 지금 `gemini-3.8-flash`. 보안 능력 최상위 후보는 Gemini 4 Neon/Carbon(코드 수정 없이 `--llm-model` 로 교체 가능, 단 Model Garden 에서 사용 가능 여부 확인)과 Claude Opus 5.5(Vertex 에서 호출 방식이 달라 코드 추가 필요)
- [ ] **LLM 없을 때 기준점** `strict_threshold`: 설정 0.7, 평가 추천 0.76 → 어느 쪽으로 할지 (`knowledge_base/kb.yaml`)
- [x] **실행 전용 계정(기획안 17장 Q1)**: `guardian-executor` 생성(2026-12-02). 가장 권한은 48시간 조건으로 2026-12-04 11:02(KST) 만료 → 계속 쓰려면 다시 부여(프로젝트 설정 변경이라 담당자 승인 필요)

### B-2. 내용 확인
- [ ] `knowledge_base/entries/study/` 11개는 수정 시각이 처음 만든 시각(09:15) 그대로 → 수정한 내용이 저장됐는지 확인
- [ ] 정답 항목이 검색 상위 3개 후보에도 들지 못하는 평가 질문 3개(61/64) 확인 → 해당 항목의 질문 표현(`questions`)을 보강할지 결정 (`python -m guardian kb eval --json` 으로 질문별 1~3위 확인)
- [ ] LLM 없는 모드에서 함정 질문 2/23(9%)에 지식베이스로 답함 (목표 ≤ 5%) → `strict_threshold` 결정(B-1)과 함께 판단. LLM 을 켜면 적합성 확인이 이 문제를 막는지 A-5 에서 확인
- [ ] 점수가 두 종류(규칙 점수 / 5대 위험 점수)라 헷갈리지 않는지, 수동 확인 항목이 많을 때 점수가 좋아 보이는 문제를 화면에 어떻게 알릴지
- [ ] 규칙 질문 문장의 조사: "DATA-01가 / IAM-01가 / NET-01가" → "이" 가 자연스러움 (검색에는 영향 거의 없음)

### B-3. UI 확정 후 수정 (메모해 둔 항목) — 2026-12-02 완료, `kb.yaml` 의 `review_pending` 비움
- [x] `entries/guardian/guardian-answer-sources.md` 전체 (📚/🔎 배지 설명)
- [x] '공개 서비스로 지정' 문구 → 실제 버튼 이름으로: `guardian-public-service.md`, `guardian-score.md`, `rules/rule-iam-01.md`

### B-4. 비용·안전
- [ ] LLM 을 부르는 프로젝트에 예산 알림(체크리스트 1-8) 설정 여부
- [~] 웹 서버는 내 PC 에서 운영. Google 로그인·관리자/일반 역할은 생김 → 외부 공개는 HTTPS·OAuth 프로덕션 전환·동시성 락(C-6)이 남음

---

## C. 추가로 할 일 (우선순위 순)

1. [ ] A 단계 확인 결과로 프롬프트·기준점 조정 (특히 적합성 판단, 맥락 덧붙임)
2. [x] UI 확정 → B-3 문구 일괄 수정 (2026-12-02)
3. [ ] (선택) 체크리스트 영역별 합본 보기 명령 `kb export` — 원본은 그대로 두고 검토용 읽기 전용 파일 생성
4. [ ] (선택) Claude on Vertex 지원 — B-1 에서 Claude 를 쓰기로 하면
5. [x] Phase 5: 저위험 변경 실제 실행 · 재점검(verifier) · 자동 롤백 — 2026-12-02 기본 켜짐 (방화벽 로깅 1-5 · 보안 API 1-3·4-1)
6. [~] 2단계(여러 사람이 쓰기): 로그인·관리자/사용자 권한 분리·지식 후보 승인자(`--admins`)는 됨. 아래 동시성 락은 `InventoryStore`(#6)만 됨
   - [x] 다중 사용자 단계 전 처리 (#6): `InventoryStore.get()`에 `threading.Lock` 추가 (`agents/graph.py`)
   - [ ] 다중 사용자 단계 전 처리 (#7): `build_guardian_graph` 내 `inv_cache`에 락·상한·탈퇴 시 삭제 추가 (`agents/graph.py`)
   - [ ] 다중 사용자 단계 전 처리 (#8): `AnalysisStore`·`ScopedAnalysisStore`에 `threading.Lock` 추가 (`web/analysis.py`, `web/app.py`)
   - [ ] 다중 사용자 단계 전 처리 (#9): `gcloud_token_provider` 토큰 캐시 갱신에 `threading.Lock` 추가 (`web/llm.py`)
   - [ ] 다중 사용자 단계 전 처리 (#12): `ChatEngine._services_cached`에 `threading.Lock` 추가 (`web/chat.py`)
