# Cloud Run 배포 — 공개 데모 · 비공개 실제판

누구나 열 수 있는 **읽기 전용 체험판**을 Cloud Run 에 올립니다. 실제 프로젝트를 점검하는 IAP 뒤 비공개판은 [아래](#비공개-실제판-b2--iap-뒤).

| 항목 | 공개 데모의 동작 |
|---|---|
| 데이터 | 실습 프로젝트 설정을 가짜 ID 로 바꾼 데모 데이터만 (클라우드 조회 없음) |
| LLM · 웹 검색 | 끔 (규칙 기반 챗봇 + 지식베이스) — 요금·남용 없음 |
| 변경 실행 | 없음. 승인하면 명령만 만들어 보여 줌 |
| 닫힌 기능 | 로그인·가입·관리자·지식 후보·설정 폴더 업로드 (404) |
| 방문자 분리 | 익명 쿠키로 방문자마다 분석·변경 요청·대화를 나눔 (이메일·이름 받지 않음) |
| 저장 | 컨테이너 안 `/tmp` SQLite — 인스턴스가 바뀌면 사라짐 |
| 권한 | 실행 서비스 계정에 **역할 없음** · 이미지는 digest 로 배포 · 인스턴스 최대 2개 |

## 구성

```mermaid
flowchart LR
  GH[GitHub main push] --> CI[CI 통과] --> D[Deploy demo 워크플로]
  D -->|OIDC 토큰| WIF[Workload Identity Federation<br/>이 저장소 main 만]
  WIF --> SA[guardian-deployer<br/>이 서비스·저장소에만 권한]
  SA --> AR[(Artifact Registry)]
  SA --> RUN[Cloud Run guardian-demo<br/>실행 계정 guardian-demo-run · 역할 없음]
  U[방문자] -->|allUsers 호출 허용 · 의도된 공개| RUN
```

## 배포 방법 두 가지

| | A. GitHub 자동 배포 (기본) | B. 스크립트 배포 (`deploy/deploy.sh`) |
|---|---|---|
| 언제 | `main` 병합 → CI 통과 → 자동 | 사람이 명령 한 번 |
| 인증 | GitHub OIDC → WIF (키 파일 없음) | 내 gcloud 로그인 |
| 이미지 빌드 | GitHub Actions 러너 | Cloud Build (로컬 Docker 필요 없음) |
| 필요한 권한 | WIF 풀 생성 + 서비스 계정 단위 IAM (`iam.workloadIdentityPoolAdmin`, `iam.serviceAccountAdmin`) | Cloud Run·Artifact Registry 관리, Cloud Build 실행 |
| Terraform 변수 | `enable_github_deploy = true` | `enable_github_deploy = false` |

교육 계정처럼 WIF 풀을 만들 수 없는 프로젝트는 B로 올리고, 권한을 받으면 변수만 `true` 로 바꿔 A로 넘어갑니다. 두 방법 모두 **이미지 digest 로 배포**하고 배포 뒤 공개 데모 모드인지 확인합니다.

## 처음 한 번: 인프라 만들기

필요한 것: Terraform 1.6+, 대상 프로젝트에 위 권한이 있는 gcloud 로그인.

```powershell
cd deploy/terraform
copy terraform.tfvars.example terraform.tfvars      # project_id 를 실제 값으로 (git 에 올라가지 않음)
gcloud auth application-default login                # 또는 1시간짜리: $env:GOOGLE_OAUTH_ACCESS_TOKEN = (gcloud auth print-access-token)
terraform init
terraform plan -out demo.tfplan                     # 만들 자원 확인
terraform apply demo.tfplan
terraform output
```

A를 쓰면 `terraform output` 값을 GitHub 저장소 변수로 넣습니다 (Settings → Secrets and variables → Actions → **Variables**):

| 변수 | 값 |
|---|---|
| `GCP_PROJECT` | 프로젝트 ID |
| `GCP_REGION` | `asia-northeast3` |
| `GCP_WIF_PROVIDER` | `wif_provider` |
| `GCP_DEPLOY_SA` | `deployer_service_account` |
| `GCP_IMAGE_REPO` | `image_repository` |

B(스크립트 배포)는 GitHub 변수가 필요 없습니다. 커밋한 상태에서 실행하세요.

```bash
bash deploy/deploy.sh <PROJECT_ID>      # Cloud Build → digest 로 배포 → /api/info · /admin 확인
```

Cloud Build 에 올라가는 파일은 `.gcloudignore` 로 제한합니다 (`data/`·DB·비밀·`kb.local.yaml` 제외). 확인: `gcloud meta list-files-for-upload .`

A(GitHub 자동 배포)는 키 파일·비밀 값이 없습니다. 그 뒤로는 `main` 에 병합될 때마다 CI 통과 후 자동 배포되고, Actions 탭에서 **Deploy demo → Run workflow** 로 직접 돌릴 수도 있습니다.

## 로컬에서 같은 컨테이너 돌려 보기

```powershell
docker build -t guardian-demo .
docker run --rm -p 8080:8080 guardian-demo         # http://127.0.0.1:8080
```

## Guardian 으로 자기 자신 점검하기

공개 데모는 일부러 공개했으므로 `--public` 으로 의도를 알려 줍니다.

```powershell
python -m guardian scan-live --project <PROJECT_ID> --public guardian-demo
```

전용 실행 계정(IAM-02), digest 배포(SUP-02), 평문 비밀 없음(DATA-01)이라 의도된 공개를 빼면 위반이 없어야 합니다.

## 알려 둘 제한

- 익명 방문자 분리는 쿠키 기준이라, 쿠키를 매번 새로 만드는 봇은 서버 메모리를 조금씩 씁니다. 인스턴스 최대 2개·메모리 512Mi 로 상한을 두고, 인스턴스가 바뀌면 초기화됩니다.
- 조직 정책에 `iam.allowedPolicyMemberDomains`(도메인 제한 공유)가 있으면 `allUsers` 호출 허용이 거절됩니다. 그때는 공개 데모를 쓸 수 없고 관리자 확인이 필요합니다.

## 비공개 실제판 (B2 · IAP 뒤)

공개 데모와 같은 이미지로, **실제 프로젝트를 점검하는 비공개판**을 따로 띄웁니다. ([ADR-0014](../docs/03-development/adr/0014-private-instance-iap.md))

| 항목 | 비공개판의 동작 |
|---|---|
| 접속 | `allUsers` 없음. `private_access` 로 선택 — **`iap`**: Cloud Run IAP, 허용한 Google 계정만 브라우저로 · **`invoker`**: 이 서비스 `run.invoker` 를 받은 사람만, 자기 PC 에서 `gcloud run services proxy` 로. 그다음 앱 Google 로그인 |
| 조회 | 로그인한 사람 **본인 토큰**으로, 읽기 전용 (실행 계정에는 조회 권한 없음) |
| LLM | Gemini (실행 계정에 `roles/aiplatform.user` 하나) · `private_llm = false` 면 끔 |
| 변경 실행 | 없음 (`--dry-run`, 승인하면 명령만) |
| 저장 | 컨테이너 `/tmp` SQLite · 인스턴스 최대 1개 — 0개로 줄면 기록이 사라짐 |

```mermaid
flowchart LR
  U[허용한 사용자] -->|iap: Google 로그인| IAP[IAP<br/>서비스 단위 접근 권한]
  IAP -->|IAP 서비스 에이전트만 invoker| RUN[Cloud Run guardian-private<br/>guardian-private-run]
  U -->|invoker: gcloud run services proxy<br/>본인 ID 토큰 · 서비스 run.invoker| RUN
  RUN -->|사용자 본인 토큰 · 읽기 전용| GCP[(점검 대상 프로젝트)]
  RUN -->|메타데이터 서버 토큰| V[Vertex AI Gemini]
  SM[(Secret Manager<br/>OAuth 클라이언트)] -->|이 비밀 하나만| RUN
```

| 접속 방식 | `iap` (기본) | `invoker` |
|---|---|---|
| 접속 | 브라우저로 `https://guardian-private-…run.app` | `gcloud run services proxy guardian-private --region <리전> --port <private_proxy_port>` → `http://127.0.0.1:<포트>` (기본 8080) |
| 접근 권한 | 서비스 단위 `iap.httpsResourceAccessor` — 주려면 **`iap.admin`** 필요 | 서비스 단위 `run.invoker` — `run.admin` 이면 줄 수 있음 |
| OAuth 리디렉션 URI | `https://guardian-private-<프로젝트 번호>.<리전>.run.app/auth/callback` | `http://127.0.0.1:<포트>/auth/callback` |
| 인증 없는 요청 | 302 → Google 로그인 | 403 |

`iap.admin` 이 없는 계정(예: 교육용 프로젝트)은, 프로젝트 수준 `iap.httpsResourceAccessor` 만으로는 IAP 에서 403 이 났습니다 → `invoker` 로 운영합니다.

순서 (처음 한 번):

1. 콘솔 **API 및 서비스 → 사용자 인증 정보**의 OAuth 클라이언트(웹 애플리케이션)에 위 표의 리디렉션 URI 추가 (2번 스크립트가 정확한 주소를 보여 줌)
2. `terraform.tfvars` 에 `enable_private = true` · `private_access` · `private_users` · `private_admins` → `terraform apply`
   (로그인 모드의 관리자는 지식베이스·회원·감사 기록만 맡고 점검 화면으로 가지 않아요 — 점검할 계정은 `private_admins` 에 넣지 마세요)
3. `bash deploy/private-secret.sh <PROJECT_ID> <OAuth 클라이언트 JSON> asia-northeast3 guardian-private <iap|invoker> [포트]` — 비밀 값은 Terraform 상태에 남지 않음
4. `bash deploy/deploy.sh <PROJECT_ID> asia-northeast3 guardian-private` — 이미지 digest 배포 + 인증 없는 요청이 막히는지 확인

되돌리기: `enable_private = false` 로 바꾸고 `terraform apply` (비공개판 자원만 지워짐, 공개 데모는 그대로).

## 지우기

```powershell
cd deploy/terraform
terraform destroy          # API 는 끄지 않음 (같은 프로젝트의 다른 서비스 보호)
```
