# 공개 데모 배포 (Cloud Run)

누구나 열 수 있는 **읽기 전용 체험판**을 Cloud Run 에 올립니다.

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

## 지우기

```powershell
cd deploy/terraform
terraform destroy          # API 는 끄지 않음 (같은 프로젝트의 다른 서비스 보호)
```
