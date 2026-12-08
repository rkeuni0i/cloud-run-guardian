# 배포 계획서 · 런북

| 항목 | 내용 |
|---|---|
| 대상 버전 | v2.0 (2026-12-02) — [릴리즈 노트](RELEASE-NOTES.md) |
| 배포 위치 | 개발자 PC, `127.0.0.1:8765` (로그인 모드) |
| 담당 | 개발자 본인. **GCP 변경은 영향 범위 설명 + 명시적 승인 후에만** (교육기관 계정) |

---

## 1. 배포 전 확인

- [ ] `python -m pytest -q` 전부 통과 (294개) — 또는 GitHub 의 CI 가 초록색인지 확인
- [ ] `python -m guardian kb validate` 통과
- [ ] `python -m guardian llm-check --project sample-project-01` 성공 (Vertex AI 연결)
- [ ] `data/guardian.db` 백업 (아래 2절)
- [ ] OAuth 클라이언트 JSON 위치 확인 (**내용을 화면·채팅·문서에 붙여 넣지 않기** — `client_secret` 포함)
- [ ] 처리방침 빈칸 환경변수 설정 여부 (`GUARDIAN_OPERATOR`, `GUARDIAN_CPO_NAME`, `GUARDIAN_CPO_TITLE`, `GUARDIAN_CPO_CONTACT`)

## 2. 배포 순서

```powershell
# 1) 실행 중인 서버 멈추기 (서버를 띄운 터미널에서 Ctrl+C)
# 2) DB 백업 (서버를 멈춘 뒤)
Copy-Item data\guardian.db "data\guardian.db.bak-$(Get-Date -Format yyyyMMdd-HHmm)"
# 3) 패키지
pip install -r requirements.txt
# 4) 서버 시작 (로그인 모드, 실제 실행 기본 · 비상 시 --dry-run)
$env:GUARDIAN_OAUTH_CLIENT_FILE = "C:\경로\client_secret_….json"
$env:GUARDIAN_ADMINS = "관리자@example.com"
python -m guardian web --project sample-project-01 --port 8765
```

- **DB 마이그레이션**: 별도 스크립트 없음. 서버가 시작할 때 `audit_log`(`content_hash`, `erased_at`)·`users`(`guardian_verify_method`, `guardian_verify_note`) 컬럼을 자동 추가합니다. 예전 감사 기록(v1)도 그대로 검증됩니다.
- **쿠키 이름 변경**(`guardian_sid_8765`): 배포 후 모든 사용자가 한 번 다시 로그인합니다.
- 서버를 재시작하면 세션·분석 결과·관리자 대화 기억은 사라집니다(서버 메모리). 승인 대기 중인 변경 요청은 DB에 있어 이어집니다.

## 3. 배포 후 확인 (스모크 테스트)

| 확인 | 기대 |
|---|---|
| `http://127.0.0.1:8765/login` | 로그인 화면 |
| 사용자 계정 로그인 → 프로젝트·서비스 선택 → [분석] | 점수 영역 그래프 |
| [5대 위험 점검] | 진행 표시줄 → 결과 |
| 관리자 계정 로그인 | 점검 화면을 거치지 않고 바로 `/admin` |
| `/admin` → [감사 기록] | "해시 체인 정상" |
| 챗봇 "TLS가 뭐야?" | 지식베이스 배지 |

## 4. 설정 값

| 옵션 / 환경변수 | 기본값 | 설명 |
|---|---|---|
| `--project` | (필수) | 기본 프로젝트 |
| `--port` | 8000 | 운영은 8765 사용 중 |
| `--oauth-client` / `GUARDIAN_OAUTH_CLIENT_FILE` | 없음 | 주면 로그인 모드 |
| `--admins` / `GUARDIAN_ADMINS` | 없음 | 관리자 이메일(쉼표) |
| `--public-url` / `GUARDIAN_PUBLIC_URL` | `http://127.0.0.1:{port}` | OAuth 리디렉션 기준 주소 (OAuth 클라이언트에 등록된 값과 같아야 함) |
| `--execute` / `GUARDIAN_EXECUTE_PROJECTS` | `--project` (실제 실행) | 실제 실행을 켤 프로젝트. 시작할 때 실행 계정 가장 가능 여부를 출력 |
| `--dry-run` | 꺼짐 | 비상용: 승인해도 실행하지 않고 명령만 생성 |
| `GUARDIAN_RUNNER` | `rest` | 조회 방식. `gcloud` 로 주면 예전처럼 gcloud 프로그램으로 조회 (REST 에 문제가 있을 때 되돌리기용) |
| `--execute-kinds` / `GUARDIAN_EXECUTE_KINDS` | `enable_firewall_logging,enable_api` | 실제 실행할 변경 종류 |
| `--no-llm` | 꺼짐 | LLM 없이 규칙 기반 |
| `GUARDIAN_LLM_MODEL` · `_LOCATION` · `_PROJECT` | `gemini-3.8-flash` · `global` · 기본 프로젝트 | Vertex AI 설정 |
| `GUARDIAN_DB` | `data/guardian.db` | SQLite 위치 |

## 5. 실제 실행 켜기 (Phase 5)

> **각 단계는 GCP 변경입니다. 실행 전에 영향 범위를 설명하고 승인을 받습니다.**

| 단계 | 내용 | 상태 |
|---|---|---|
| ① | 실행 계정 `guardian-executor@sample-project-01.iam.gserviceaccount.com` 만들기 | ✅ 2026-12-02 |
| ② | 역할 `roles/compute.securityAdmin` 부여 | ✅ |
| ③ | 역할 `roles/serviceusage.serviceUsageAdmin` 부여 | ✅ |
| ④ | 서버 운영자 계정에 이 실행 계정 가장 권한(`roles/iam.serviceAccountTokenCreator`) | ✅ 2026-12-02 프로젝트 관리자(Owner)가 서비스 계정 수준에 부여 · **조건: 48시간 후 만료** (`request.time < 2026-12-04T02:02:00Z`, 한국 시간 12-04 11:02) · 가장 확인 통과 |

④ 만료되면: 서버가 승인 전에 "실행 계정 가장 권한이 지금 없음"으로 표시하고 실행하지 않습니다(명령만). 계속 쓰려면 관리자에게 아래 명령으로 다시 요청합니다.

④ 요청 내용 (관리자가 실행):

```powershell
gcloud iam service-accounts add-iam-policy-binding guardian-executor@sample-project-01.iam.gserviceaccount.com `
  --member="user:<운영자 이메일>" --role="roles/iam.serviceAccountTokenCreator" --project=sample-project-01
```

④ 부여 확인 (조회만): `gcloud auth print-access-token --impersonate-service-account=guardian-executor@sample-project-01.iam.gserviceaccount.com` 가 토큰을 출력하면 완료. 반영까지 몇 분 걸릴 수 있음.

④의 대안(관리자 응답이 없을 때만, 승인 필요): 운영자 계정이 가진 프로젝트 IAM 관리 권한으로 **프로젝트 수준**에 부여하되, IAM 조건으로 이 실행 계정에만 적용합니다. 적용 전에 조건이 서비스 계정 가장에 실제로 걸리는지 콘솔의 IAM 조건 미리보기로 확인합니다.

```powershell
gcloud projects add-iam-policy-binding sample-project-01 `
  --member="user:<운영자 이메일>" --role="roles/iam.serviceAccountTokenCreator" `
  --condition='expression=resource.name == "projects/-/serviceAccounts/guardian-executor@sample-project-01.iam.gserviceaccount.com",title=guardian-executor-only'
```

④ 이후: 실제 실행이 기본이라 옵션 없이 켜면 됩니다 (`--project` 가 실행 대상). 시작 화면에 `실행 계정 가장 확인 (sample-project-01): 가능` 이 나와야 합니다.

```powershell
python -m guardian web --project sample-project-01 --port 8765
```

→ 방화벽 로그 변경 요청 1건으로 TC-CR-05 실행 (승인은 사용자가 직접).

## 6. 롤백

| 상황 | 방법 |
|---|---|
| 새 버전 화면·API 오류 | 서버 멈춤 → 이전 코드 폴더로 교체 → `data\guardian.db.bak-…` 복원 → 재시작 (Git 도입 후에는 이전 커밋으로) |
| 실제 실행을 멈추고 싶음 | `--dry-run` 으로 재시작 → 승인해도 명령만 생성 |
| 실행된 변경 되돌리기 | 실패 시 자동 롤백(승인 때 보여 준 단계). 성공한 변경을 되돌리려면 반대 변경 요청을 새로 만들어 승인 |
| 실행 계정 자체 제거 (승인 필요) | `gcloud projects remove-iam-policy-binding …` 로 역할 2개(및 ④) 제거 → `gcloud iam service-accounts delete guardian-executor@sample-project-01.iam.gserviceaccount.com` |
| DB 손상 | 백업 복원. 지식베이스 원본은 Markdown이라 영향 없음 (인덱스는 다시 만들어짐) |

## 7. 외부 공개 전 (Phase 7) 추가로 할 일

HTTPS 배포(Cloud Run 등) + `--public-url https://…` + OAuth 클라이언트 리디렉션 URI 갱신 + OAuth 앱 '프로덕션' 전환(Google 검증) + 세션 저장소 외부화 + 쿠키 `Secure`·`__Host-` + 처리방침 빈칸·보관 기간 확정.
