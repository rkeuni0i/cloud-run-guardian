# ADR-0014 · 비공개 실제판은 IAP + 앱 로그인 두 겹, 조회는 사용자 본인 토큰, 실행·영구 저장은 아직 넣지 않는다

- 상태: **채택**
- 날짜: 2026-12-09

## 배경
공개 데모(ADR-0010)는 가짜 데이터·LLM 끔·실행 없음이라 누구나 열 수 있다. 실제 프로젝트를 점검하는 Guardian 은 지금까지 개발자 PC 에서만 돌았다(로그인 모드, 실행 계정 가장, SQLite `data/`). 이것을 클라우드에 올리려면 세 가지를 정해야 했다.

1. **누가 접속하나** — 실제 점검 결과는 프로젝트 구조·위반 목록이라 공개하면 안 된다.
2. **무슨 권한으로 조회·실행하나** — 서버에 넓은 조회 권한을 주면, 접속한 누구나 그 권한으로 프로젝트를 볼 수 있다. 실행 계정 가장(ADR-0005)은 gcloud 와 사람 계정의 가장 권한이 필요하다.
3. **기록을 어디에 두나** — Cloud Run 파일 시스템은 인스턴스가 사라지면 같이 사라진다.

대상 프로젝트는 교육기관 소유라 프로젝트 수준 IAM 변경을 최소로 해야 한다.

## 결정
- **두 겹 로그인**: 앞단은 Cloud Run 의 IAP(`iap_enabled`) — `allUsers` 없음, IAP 서비스 에이전트에만 `run.invoker`, 접속 허용은 이 서비스 단위 `iap.httpsResourceAccessor`. 그 뒤 앱은 기존 Google 로그인 모드 그대로 (가입 동의·관리자 역할·CSRF·세션).
- **조회는 로그인한 사람 본인 토큰**(ADR-0004): 실행 서비스 계정 `guardian-private-run` 에는 조회 권한이 **없다**. 각자 자기 권한 안에서만 보인다 — 서버를 통해 권한이 넓어지지 않는다.
- **실행 서비스 계정 권한은 두 개뿐**: OAuth 클라이언트 비밀 하나 읽기(비밀 단위), Gemini 호출용 `roles/aiplatform.user`(Vertex AI 는 자원 단위 권한이 없어 프로젝트 역할 — `private_llm = false` 면 이것도 없음). 토큰은 메타데이터 서버에서 받는다 (키 파일·gcloud 없음).
- **실제 변경 실행은 끈다**(`--dry-run`): 승인해도 명령만 만든다. 클라우드에서 실행하려면 실행 계정 가장 권한(사람 → 서비스 계정)을 서버에 줘야 하는데, 그건 이 비공개판의 신뢰 경계를 바꾸는 별도 결정이다.
- **기록은 컨테이너 `/tmp` SQLite, 인스턴스 최대 1개**: 0개로 줄면(약 15분 무요청) 분석·대화·변경 요청·감사 기록이 사라진다. 비공개판은 '클라우드에서 실제 점검이 되는지'를 보이는 단계로 두고, 영구 저장은 Cloud SQL 등으로 따로 정한다.
- **OAuth 클라이언트 비밀은 Terraform 상태 파일에 넣지 않는다**: 비밀 '그릇'만 Terraform 이 만들고, 값은 `deploy/private-secret.sh` 가 Secret Manager 새 버전으로 넣는다. Cloud Run 의 결정적 주소(`https://<서비스>-<프로젝트 번호>.<리전>.run.app`)를 써서 서비스를 만들기 전에 리디렉션 URI 를 등록할 수 있다.
- **앞단 접속 제한은 두 방식 중 고른다**(`private_access`): 서비스 단위 IAP 접근 권한을 주려면 `iap.admin` 이 필요한데 교육 계정에는 없고, 프로젝트 수준 `iap.httpsResourceAccessor` 만으로는 Cloud Run 직접 IAP 에서 403 이었다. 그래서 `invoker` 방식을 더했다 — IAP 를 끄고 허용한 사람에게만 이 서비스 `run.invoker`(서비스 단위, `run.admin` 으로 가능)를 준다. 접속은 각자 PC 에서 `gcloud run services proxy` 로 `http://127.0.0.1:<포트>` (본인 ID 토큰을 붙여 줌). 앱 로그인·본인 토큰 조회는 똑같다. `iap.admin` 이 있는 프로젝트에서는 기본값 `iap` 그대로.
- 모두 `enable_private = true` 일 때만 생긴다 (기본 false — 공개 데모·CI 에 영향 없음). Cloud Run `iap_enabled` 는 아직 `google-beta` 에만 있어 그 자원만 beta 공급자.

## 검토한 대안
| 대안 | 장점 | 버린 이유 |
|---|---|---|
| IAP 만 두고 앱 로그인 끄기 + 실행 계정에 조회 역할(viewer 등) | 로그인 한 번 | 서버 권한으로 조회 → 접속자 모두가 같은 넓은 권한. 교육 프로젝트에 프로젝트 조회 역할 여러 개 추가 필요 |
| 앱 로그인만 (IAP 없음, 공개 주소) | 단순 | 가입·로그인 화면이 인터넷에 노출 → 무차별 시도·남용을 앱이 다 받아야 함 |
| 부하 분산기 + 서버리스 NEG + IAP | 오래된 표준 구성 | 고정 IP·인증서·전달 규칙 비용과 구성이 커짐. Cloud Run 직접 IAP 로 충분 |
| Cloud Run IAM 인증만 (IAP 없음) | `run.admin` 으로 서비스 단위 권한 부여 가능 | 브라우저로 바로 못 열고 `gcloud run services proxy` 가 필요 → 기본은 IAP, `iap.admin` 이 없을 때만 `invoker` |
| SQLite 를 Cloud Storage FUSE 볼륨에 | 기록 유지 | FUSE 는 파일 잠금이 없어 SQLite 손상 위험 (Google 문서도 DB 용도 비권장) |
| 최소 인스턴스 1개 유지 | 기록이 오래 남음 | 상시 요금, 그래도 재배포하면 사라짐 — 근본 해결 아님 |

## 결과
- `deploy/terraform/private.tf`, `deploy/private-secret.sh`, `deploy.sh` 가 비공개판이면 '인증 없는 요청이 막히는지'(IAP 302 · IAM 403) 확인.
- `VertexGemini` 토큰: Cloud Run 안(`K_SERVICE`)이면 메타데이터 서버, 아니면 PC gcloud. 테스트 3개.
- `--public-url` 과 같은 Origin 도 같은 사이트로 인정 (`gcloud run services proxy` 는 Host 를 run.app 주소로 바꿔 전달해, 가입 동의가 '다른 사이트 요청'으로 막혔음).
- **실제 확인 (2026-12-09, 교육 프로젝트 · `invoker` 방식)**:
  - 인증 없는 요청 → 403. 허용한 계정만 `gcloud run services proxy` 로 접속.
  - IAP 방식은 프로젝트 수준 `iap.httpsResourceAccessor` 가 있어도 403 ("You don't have access") — 서비스 단위 권한(`iap.admin` 필요)을 줄 수 없어 `invoker` 로 바꿈.
  - 앱 Google 로그인 → 가입 동의 → 점검 화면. 로그인한 사람 토큰으로 실제 Cloud Run 서비스 4개 조회·규칙 점검(1초), 5대 위험 전체 점검(약 24초, 위반 18 · 수동 확인 10 · 변경 추천 초안 29, 실행 없음). 읽기 전용 범위라 못 읽은 영역(자산 목록·서비스 계정 키·SCC 등)은 '사람이 확인할 항목'으로.
  - Gemini: 실행 서비스 계정의 메타데이터 토큰으로 호출 성공 (챗봇 답변 'AI 생성'). 다만 챗봇 한 번에 111초 — 에이전트 도구 조회 + 지식 검색이 이어져 길다. 시간 제한(300초) 안이지만 개선 대상.
  - 변경 요청은 `--dry-run` 이라 승인 대기 → 명령만.
  - 로그인 모드 관리자는 점검 화면 대신 관리자 화면으로 가므로, 점검 확인 계정은 `private_admins` 에서 뺐다.
- 남은 한계: 기록이 인스턴스 수명과 같음(새 리비전마다 가입부터 다시), 실제 실행 없음, IAP 방식은 두 번 로그인 · invoker 방식은 `gcloud` 필요, 챗봇 응답이 느림.
