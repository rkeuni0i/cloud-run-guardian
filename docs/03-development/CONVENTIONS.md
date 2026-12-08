# 코딩 · Git 컨벤션

지금 코드에서 이미 지키고 있는 규칙을 정리했습니다. 새 코드도 같은 규칙을 따릅니다.

## 1. 공통

| 규칙 | 이유 |
|---|---|
| 사용자에게 보이는 글·주석·docstring은 **쉬운 한국어** | 사용자·관리자·학습자가 그대로 읽음 |
| 장식용 이모지 금지, 아이콘은 `static/icons.js` SVG | 화면 일관성, 접근성 |
| 비밀 값(환경변수 값·토큰·시크릿 원문)은 로그·상태·LLM 입력·DB에 넣지 않음. **이름만** | NFR-SEC-03 |
| 사실 판정·명령 생성은 코드, LLM은 해석·설명만 | 설계 원칙 ① |
| 클라우드 설정을 바꾸는 코드는 `permission_change/` 의 executor 경로에만 | 설계 원칙 ② |

## 2. Python

- Python 3.10, 모든 모듈 첫 줄 `from __future__ import annotations`, 타입 힌트 필수.
- 모듈 맨 위 docstring에 **이 모듈이 무엇을 하고 무엇을 하지 않는지**(특히 보안 경계)를 적습니다.
- 데이터 묶음은 `@dataclass`(바뀌지 않으면 `frozen=True`), API 입력은 pydantic `BaseModel` + `Field(max_length=…)`로 길이 제한.
- 이름: 함수·변수 `snake_case`, 클래스 `PascalCase`, 상수 `UPPER_SNAKE`(예: `LIVE_KINDS`, `RECENT_AUTH_SECONDS`).
- 외부 명령은 `subprocess` 인자 목록 + `shell=False`, 시간 제한 필수. gcloud는 `Runner` 를 통해서만(테스트에서 가짜로 바꿀 수 있게).
- 로그인 사용자는 인자로 넘기지 말고 `guardian.context`(`ctx.current()`, `ctx.actor()`, `ctx.scope_key()`)에서 읽습니다. 요청자 같은 값을 문자열로 직접 넣지 않습니다.
- SQLite는 연결마다 `PRAGMA secure_delete = ON`. 개인정보 삭제는 `DELETE` (숨김 플래그 금지). 스키마를 바꾸면 기존 DB를 이어 쓰도록 `ALTER TABLE … ADD COLUMN` 마이그레이션.
- 오류 메시지(`HTTPException`)는 사용자가 다음에 무엇을 하면 되는지 포함 (예: "다시 로그인해 주세요").
- 정적 분석: `ruff check .` (버그 B · 보안 S 규칙 포함, 설정은 `pyproject.toml`). 보안 규칙 예외는 줄 끝에 `# noqa: S608 — 이유` 처럼 **이유를 함께** 적습니다. CI 의 lint 단계가 같은 검사를 합니다.

## 3. JavaScript · HTML · CSS (`guardian/web/static/`)

- 프레임워크 없는 ES2020. 페이지별 파일 하나 + 공통 `common.js`(`h`, `api`, `notice`)·`icons.js`.
- **CSP `script-src 'self'`**: 인라인 `<script>`·`onclick=""`·`style=""` 금지. 스타일은 클래스로.
- DOM에는 `textContent` / `h()` 로만 넣습니다. `innerHTML` 에 서버·사용자 값을 넣지 않습니다.
- `node.append()` 에 `null` 을 넘기면 "null" 글자가 찍힙니다 → `appendAll()`(점검 화면) / `put()`(관리자) 사용.
- 정적 파일은 `Cache-Control: no-cache` — 배포 후 강력 새로고침 없이 반영됩니다.
- 상태를 바꾸는 `fetch`는 `X-CSRF-Token` 헤더 필수, 401은 로그인 화면으로 안내.

## 4. 테스트

- `python -m pytest -q` 전부 통과해야 병합. 현재 294개.
- GitHub Actions CI(`.github/workflows/ci.yml`)가 push·PR 마다 `kb validate` + `pytest` 를 Python 3.10·3.12 에서 돌린다. 클라우드 접속·비밀 값 없이 돈다 — 테스트에 실제 자격 증명이 필요해지면 가짜로 바꾼다.
- 클라우드에 접속하지 않습니다: gcloud는 `DemoRunner`·가짜 Runner, Google OAuth는 `FakeOAuth`, LLM은 가짜 응답.
- 버그를 고치면 **재현 테스트를 먼저** 추가합니다 (예: `test_session_cookie_name_is_per_port`, 에이전트 요청자 회귀 테스트).
- 화면 변경은 브라우저로 직접 확인하고 PR에 스크린샷.

## 5. 지식베이스 (`knowledge_base/`)

- 항목 하나 = Markdown 하나, YAML 머리말 형식은 `knowledge_base/README.md`.
- 본문을 고치면 `version` +1, `updated` 날짜 갱신. 질문 표현만 늘릴 때는 버전 유지.
- 저장 전 `python -m guardian kb validate` 통과. 내부 식별자(프로젝트 ID·이메일)와 비밀 값 금지.
- 화면 문구에 의존하는 항목(`kb.yaml` 의 `review_pending`)은 UI 확정 후 함께 수정.

## 6. Git

저장소: https://github.com/rkeuni0i/cloud-run-guardian (2026-12-03 공개). 실제 프로젝트 ID·도메인은 커밋하지 않고 `knowledge_base/kb.local.yaml`(git 제외)에 적습니다. 그 파일의 `public_repo_forbidden` 값이 저장소 어디에든 들어가면 `tests/test_repo_hygiene.py` 가 실패합니다. 문서의 명령 예시는 `<PROJECT_ID>` 자리표시자로 씁니다.

### 브랜치

| 브랜치 | 용도 |
|---|---|
| `main` | 항상 테스트 통과 · 실행 가능한 상태 |
| `feat/<짧은-이름>` | 기능 (예: `feat/executor-verifier`) |
| `fix/<짧은-이름>` | 버그 (예: `fix/session-cookie-port`) |
| `docs/<짧은-이름>` | 문서만 |

1인 개발이라도 `main` 직접 커밋 대신 브랜치 → PR(자기 검토) → 병합을 권장합니다. PR 양식: `.github/pull_request_template.md`.

### 커밋 메시지

```
<종류>: <무엇을 했는지 한 줄, 한국어>

<왜 바꿨는지 · 영향 (선택)>
```

종류: `feat` 기능 · `fix` 버그 · `docs` 문서 · `test` 테스트 · `refactor` 동작 변화 없는 정리 · `kb` 지식베이스 내용 · `chore` 설정·의존성

예) `fix: 세션 쿠키 이름에 포트를 붙여 같은 PC의 서버끼리 로그인이 섞이지 않게 함`

### 커밋하면 안 되는 것 (`.gitignore`)

```
data/                 # SQLite (회원·요청·감사 기록)
.guardian_secret      # 회원 가명 번호용 비밀 키
client_secret_*.json  # Google OAuth 클라이언트 (client_secret 포함)
reports/              # 점검 증적 (프로젝트 정보 포함)
__pycache__/ .pytest_cache/
```
