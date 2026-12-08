# 로그인 · 개인정보 보호 설계와 점검 결과

2026-12-01 · guardian 웹 화면의 Google 로그인, 가입 동의, 관리자 화면, 탈퇴(파기) 기능.
참고: 「바로 쓰는 보안」 1.4 법·라이선스·개인정보, 개인정보보호위원회 「개인정보 처리방침 작성지침」.

---

## 1. 켜는 방법

로그인은 **선택 기능**입니다. OAuth 클라이언트를 주지 않으면 예전처럼 "내 PC 전용 로컬 모드"로 동작합니다.

### 1-1. Google OAuth 클라이언트 만들기 (사람이 콘솔에서 직접)

> 교육기관 프로젝트에서는 **OAuth 동의 화면 · 클라이언트 생성이 프로젝트 설정 변경**입니다. 담당자 확인 후 진행하세요.
> 기존 자원(Cloud Run · IAM 등)에는 영향이 없고, 이 프로젝트 이름으로 "앱이 Google 계정 접근을 요청"할 수 있게 됩니다.

1. Google Cloud 콘솔 › API 및 서비스 › **OAuth 동의 화면**: 사용자 유형 *외부*(또는 조직 내부), 게시 상태 *테스트* → 테스트 사용자에 로그인할 Google 계정 추가
   - 범위(앱이 로그인할 때 요청함, 콘솔 등록은 선택): `openid`, `email`, `cloud-platform.read-only`, `run.readonly`, `compute.readonly`, `devstorage.read_only` — 전부 읽기 전용
   - 개인정보 처리방침 URL: `http(s)://<주소>/privacy`, 서비스 약관 URL: `/terms`
2. **사용자 인증 정보 › OAuth 클라이언트 ID 만들기** › 유형 *웹 애플리케이션*
   - 승인된 리디렉션 URI: `http://127.0.0.1:8765/auth/callback` (실제로 여는 주소와 정확히 같아야 함)
3. JSON 다운로드 → 저장소 **밖** 경로에 보관 (예: `C:\Users\<나>\.guardian\oauth-client.json`). 이 파일에는 client secret 이 들어 있으니 Git 에 올리지 마세요.

### 1-2. 실행

```powershell
$env:GUARDIAN_OAUTH_CLIENT_FILE = "C:\Users\<나>\.guardian\oauth-client.json"
$env:GUARDIAN_ADMINS = "관리자1@example.com"            # 쉼표로 여러 명
$env:GUARDIAN_OPERATOR = "<운영자 이름>"; $env:GUARDIAN_CPO_NAME = "<보호책임자>"; $env:GUARDIAN_CPO_TITLE = "<직책>"; $env:GUARDIAN_CPO_CONTACT = "<이메일·전화>"
python -m guardian web --project sample-project-01 --port 8765
```

시작 메시지에 `로그인: Google 로그인 필수 · 관리자 1명 · 조회는 각 사용자 본인 권한(읽기 전용)` 이 나오면 켜진 것입니다.
외부에 공개할 때는 반드시 HTTPS 뒤에 두고 `--public-url https://...` 를 주세요 (쿠키가 Secure 로 바뀜).

---

## 2. 최소한 갖춰야 하는 5가지

| 항목 | 어디에 | 내용 |
|---|---|---|
| 1. 개인정보 처리방침 | `/privacy` ([privacy.html](../guardian/web/static/privacy.html)) | 작성지침 목차(목적·항목·보유기간·파기·아동·제3자·위탁·국외이전·안전조치·쿠키·권리·보호책임자·구제·AI·변경) 순서. 로그인 없이 열람 가능 |
| 2. 이용약관 | `/terms` ([terms.html](../guardian/web/static/terms.html)) | 서비스 범위(읽기 전용·드라이런), 이용자 의무, AI 결과물, 탈퇴, 책임 한계 |
| 3. 수집·이용 동의 절차 | `/signup` | 항목별 **구분 동의**(약관 · 수집·이용 · 처리방침 · AI 고지). 항목·목적·보유기간 표와 거부권 안내. 선택 항목 없음. 동의 전에는 아무것도 저장하지 않고, '동의하지 않음'은 Google 토큰까지 철회 |
| 4. 만 14세 미만 법정대리인 동의 | `/signup` → 관리자 `가입 확인` 탭 | 법정대리인 이름·연락처·동의를 받고 `pending_guardian` 상태로 이용 차단 → 관리자가 법정대리인에게 직접 확인 후 승인, 확인 불가면 즉시 파기 |
| 5. 개인정보 보호책임자(CPO) | 처리방침 12번 | 환경변수 `GUARDIAN_CPO_*` 값을 화면에 넣음. 비어 있으면 `[입력 필요]` 로 보임 |

동의 기록은 항목·버전(`2026-12-01`)·시각으로 남고 [내 정보]에서 볼 수 있습니다. 처리방침 버전을 올리면(`accounts.py` 의 `POLICY_VERSION`) 다음 로그인 때 다시 동의를 받습니다.

> 처리방침은 작성지침의 목차를 따라 **이 서비스의 실제 동작**에 맞춰 쓴 것입니다. 운영 전에 pipc.go.kr 의 최신 「개인정보 처리방침 작성지침」(2026.4 생성형 AI 부록 포함)과 한 번 대조하세요.

---

## 3. 로그인 로직과 보안 이슈 대응 (증명)

모든 항목은 `tests/test_auth.py` 의 테스트로 확인합니다 (가짜 Google·gcloud, 네트워크 없음).

| 위협 | 대응 | 확인하는 테스트 |
|---|---|---|
| 로그인 요청 위조(CSRF on login) | OAuth `state` 를 서버에만 저장, **한 번 쓰면 폐기** | `test_state_is_single_use_and_nonce_scope_email_are_checked` |
| 인가 코드 가로채기 | **PKCE(S256)** + client secret 으로 교환 | `test_authorize_url_uses_pkce_state_nonce_and_read_only_scope` |
| ID 토큰 재사용·위조 | Google 공개키로 서명 검증, `iss`·`aud`·`exp`·**`nonce`** 확인, `email_verified` 필수 | 같은 테스트 + `GoogleOAuth.verify` |
| 과도한 권한 | 쓰기 가능한 `cloud-platform` 은 요청하지 않고 API 별 **읽기 전용 범위**만 요청 (`cloud-platform.read-only` · `run.readonly` · `compute.readonly` · `devstorage.read_only`). 필수 두 범위를 빼고 동의하면 로그인 거절 | `..._read_only_scope`, `scope` 케이스 |
| 다른 사람 권한으로 조회 | 조회는 **그 사용자 토큰**으로 Google API 를 REST 로 직접 부름 (토큰은 메모리에서 요청 헤더로만, 파일·명령줄·로그에 남기지 않음 · `test_rest.py`). 서버 주인 계정이 섞이지 않음. `GUARDIAN_RUNNER=gcloud` 로 되돌리면 gcloud 를 **빈 설정 폴더 + 그 사용자 토큰**으로만 실행하고 토큰은 실행마다 임시 파일에 쓰고 즉시 삭제 | `test_projects_come_from_each_users_own_token`, `test_agent_tools_run_with_the_users_token`, `test_token_gcloud_never_puts_token_in_args_and_deletes_the_file` |
| 세션 탈취·고정 | 무작위 세션 ID(서버 메모리), `HttpOnly`·`SameSite=Lax`(https 면 `Secure`), 로그인마다 새 ID, **30분 미사용·토큰 만료 시 종료** | `test_session_cookie_flags_and_logout_revokes`, `test_session_expires_when_idle_or_token_expires` |
| 상태 변경 요청 위조(CSRF) | 쿠키=헤더 토큰 + Origin 검사 (가입·로그아웃·탈퇴·승인 전부) | `test_session_cookie_flags_and_logout_revokes` |
| 남의 데이터 보기(IDOR) | 분석 결과·변경 요청·대화 기억을 **사용자별로 분리**. 남의 ID 로 열면 404 | `test_analysis_results_are_private_per_user`, `test_change_requests_are_visible_only_to_their_owner` |
| 관리자 기능 남용 | 관리자 = 설정한 이메일만. 지식 후보 목록·결정, 전체 감사 기록, 가입 확인은 관리자만 | `test_admin_pages_only_for_listed_emails` |
| 로그아웃 상태 데이터 노출 | 공개 경로(/login · /privacy · /terms · 정적 파일) 외에는 모두 로그인 필요 (API 401, 화면은 /login 으로) | `test_everything_needs_login_except_public_pages` |
| 개인정보 과다 수집 | 이메일·이름·사진·IP 를 DB 에 저장하지 않음. Google `sub` 은 서버 비밀값 HMAC 로 가명 처리 | `test_signup_requires_every_consent_and_stores_no_email` |
| 관리자 행위 추적 | 법정대리인 확인·지식 후보 결정을 감사 기록(해시 체인)에 가명 번호로 | `test_under_14_needs_guardian_and_admin_confirmation` |

**읽기 전용 범위의 한계**: Google API 마다 받아 주는 범위가 다릅니다. Cloud Run 은 `cloud-platform.read-only` 를 받지 않고 `run.readonly` 만 받으며, IAM 서비스 계정·Secret Manager·Cloud SQL·SCC·Cloud Asset 은 읽기 전용 범위가 아예 없습니다. 로그인 모드에서 이 API 를 쓰는 점검 항목은 '권한 부족 → 수동 확인'으로 표시됩니다. 쓰기 가능한 범위를 요청해 모두 자동 점검하는 것보다, 읽기 전용을 지키고 일부를 수동 확인으로 남기는 쪽을 택했습니다.

로컬 모드(로그인 없음)에서는 화면이 127.0.0.1 에서만 열리고, 조회는 **이 PC 에 `gcloud auth login` 된 계정**으로 합니다 (아래 5장).

---

## 4. 탈퇴(회원 삭제) 점검 결과

점검 요청: ① 실제 DELETE 인지 플래그만 바꾸는지 ② 그 사용자가 남긴 글·업로드도 처리되는지 ③ 백업·로그·통계에 사본이 남는지. 파기가 아닌 곳은 "숨기기 처리"로 표시.

**점검 전 상태**: 회원 기능 자체가 없었음(로그인 전 버전). 따라서 아래는 이번에 새로 만든 탈퇴 기능(`DELETE /api/me` → `create_app.erase_user`)의 점검 결과입니다.

| 저장 위치 | 처리 | 판정 |
|---|---|---|
| `users` 행 (가명 계정 키·동의·연령·법정대리인) | `DELETE FROM users` | 파기 |
| `change_requests` (내가 만든 변경 요청) | `DELETE` | 파기 |
| `approvals` (내 승인·거절 기록) | `DELETE` | 파기 |
| LangGraph 체크포인트 (`checkpoints`·`writes`, 변경 요청마다 thread) | `saver.delete_thread()` | 파기 |
| `audit_log` (해시 체인) | 내 행의 **행위자·상세를 지우고**(`(파기됨)`), 위·변조 확인용 해시만 유지. 어떤 행을 파기했는지 `erased` 기록 추가 | 내용 파기 · 해시만 남음 (아래 설명) |
| `kb_candidates`·`kb_candidate_events` (남긴 질문) | 혼자 만든 후보는 `DELETE`, 다른 사람 질문과 합쳐진 후보는 **내 질문만 빼고** 횟수 감소, 내 이벤트 `DELETE` | 파기 |
| 승인된 지식베이스 파일 (`entries/learned/*.md`) | 관리자가 검토·수정한 서비스 내용. 질문자 정보·원문 연결 없음 | 개인정보 아님 (유지) |
| 서버 메모리: 세션·분석 결과·대화 기억·프로젝트 목록 캐시·채팅 엔진 | 사용자 키로 찾아 삭제 | 파기 |
| Google 접근 토큰 | Google 에 철회 요청(`revoke`) | 파기 |
| 브라우저 저장소·쿠키 | 응답 헤더 `Clear-Site-Data: "cookies", "storage", "cache"` + 화면에서 `localStorage.clear()` | 파기 |
| SQLite 빈 페이지 | 모든 연결에 `PRAGMA secure_delete = ON` → 지운 행을 0으로 덮어씀. WAL 이면 `wal_checkpoint(TRUNCATE)` | 파기 |
| 서버 접속 로그 | `access_log=False` — IP·경로를 남기지 않음 | 사본 없음 |
| 백업 테이블·통계 테이블 | 없음 (`is_deleted` 같은 플래그 컬럼도 없음) | 사본 없음 |

**"숨기기 처리"로 남은 곳: 없음.** 감사 기록은 숨기기가 아니라 *내용 파기*입니다. 해시 체인을 깨지 않기 위해 각 행의 해시를 "내용 해시"로 이어 두었고(`_chain_hash(prev, content_hash)`), 탈퇴하면 내용(회원 번호·상세)을 지워도 체인 검증이 통과합니다. 남는 것은 무작위 가명 번호와도 연결되지 않는 해시값뿐이라 개인을 알아볼 수 없습니다. 파기 목록에 없는 행을 몰래 비우면 위·변조로 잡힙니다 (`test_audit_chain_survives_erasure_but_detects_tampering`).

확인 테스트: `test_withdrawal_really_deletes_everything` — 탈퇴 뒤 DB 에 직접 `SELECT COUNT(*)` 해서 0건인지, 체크포인트가 비었는지, 다른 사용자 기록은 그대로인지, 세션이 끝났는지 확인합니다.

**앞으로 백업을 만들게 되면**: 처리방침 4번에 백업 보관 기간을 적고, 기간이 지나면 삭제하며, 복원 시에는 탈퇴 목록(가명 번호)을 다시 적용해 되살아나지 않게 해야 합니다.

---

## 5. 로그인이 없을 때(로컬 모드) 조회 주체

- 화면은 `127.0.0.1` 에서만 열립니다 (다른 PC 접속 불가).
- Google Cloud 조회는 이 PC 의 `gcloud` 가 로그인한 계정으로 합니다 (토큰만 gcloud 로 받고, 조회는 REST 로 직접 · GET 만). 기본 분석(`collect.py`)은 `projects list`·`run services list/describe`·`get-iam-policy` 만 부르고, 5대 위험 점검 툴은 `guardian/tools/base.py` 의 **조회 명령 허용 목록**을 거쳐 그 밖의 명령·`--impersonate-service-account` 를 거부합니다.
- 대상 프로젝트는 그 계정의 `gcloud projects list` 에 실제로 나온 것만 받습니다.
- 회원 정보·이메일은 저장하지 않습니다. 변경 요청·질문 기록의 행위자는 `user` 입니다.

---

## 6. SQLite(`data/guardian.db`)에 저장되는 것

| 테이블 | 내용 | 개인정보 |
|---|---|---|
| `users` | 가명 계정 키(HMAC), 상태, 연령 구분, 동의 버전·시각, (만 14세 미만) 법정대리인 이름·연락처 | 있음 (탈퇴 시 파기) |
| `change_requests` · `approvals` | 변경 요청 명세·검토·영향·상태, 승인 결정·사유 (요청자·승인자는 가명 번호) | 가명 |
| `audit_log` | 제출·검토·승인·실행·관리자 결정의 해시 체인 기록 | 가명 (탈퇴 시 내용 파기) |
| `checkpoints` · `writes` | 변경 요청별 LangGraph 진행 상태 (승인 대기에서 멈춘 지점) | 가명 |
| `kb_candidates` · `kb_candidate_events` | 검색으로 답한 질문(내부 이름 지운 것)·답변 초안·출처·관리자 결정 | 가명 |

DB 옆의 `.guardian_secret` 은 가명 처리에 쓰는 서버 비밀값입니다 (환경변수 `GUARDIAN_SECRET` 으로 대신 줄 수 있음). 이 파일을 잃으면 기존 회원은 다시 가입해야 합니다.

---

## 7. 남은 확인 사항

- [ ] 실제 Google OAuth 클라이언트로 로그인 1회 (테스트는 가짜 Google 로만 확인함)
- [ ] `cloud-platform.read-only` 범위로 `get-iam-policy`·Asset 조회가 되는지 실제 계정으로 확인 (권한이 부족한 항목은 '수동 확인'으로 표시됨)
- [ ] 처리방침·약관의 `[입력 필요]` (운영자·보호책임자) 채우기, 최신 작성지침과 대조
- [ ] Vertex AI 가 고객 데이터를 학습에 쓰지 않는다는 문구를 Google Cloud 최신 약관으로 확인
- [ ] 외부 공개 시 HTTPS · `--public-url https://…` · 리디렉션 URI 갱신
