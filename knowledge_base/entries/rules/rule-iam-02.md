---
id: rule-iam-02
title: 'IAM-02: 앱이 프로젝트 ''마스터키''를 들고 실행 중'
questions:
- IAM-02가 뭐야?
- IAM-02 위반은 어떻게 고쳐?
- 앱이 기본 Compute 서비스 계정으로 실행되면 왜 위험해?
category: rule
risk_area: access
tags:
- IAM-02
- guardian 규칙
related:
  checklist:
  - 3-3
  entries:
  - concept-service-account
  - concept-least-privilege
  - concept-canary-deploy
sources:
- title: guardian 규칙 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
- title: SCC·서비스 계정 교체 실습 리포트
  ref: 클라우드보안에이전트기획/sa-study/sa-replacement-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

서비스가 **기본 Compute 서비스 계정**으로 실행되고 있습니다. 이 계정에는 보통 프로젝트 편집자(`Editor`)처럼 넓은 권한이 붙어 있는 경우가 많아, 앱이 감당 범위를 넘는 권한을 갖게 됩니다.

**쉽게 말하면**
아르바이트생에게 건물 전체를 여는 마스터키를 준 상태입니다. 열쇠가 유출되거나 탈취되는 순간 건물 전체가 위험해집니다.

**왜 위험한가**
* **권한 탈취 시 피해 확산:** 앱에 원격 코드 실행(RCE)이나 서버 측 요청 위조(SSRF) 같은 취약점이 발생하면, 공격자가 실행 환경의 메타데이터 서버에서 접근 토큰을 탈취해 프로젝트 자원을 조회·변경·삭제할 수 있습니다.
* **불필요한 광범위 권한:** 실제 앱 동작에 쓰이지 않는 권한까지 열려 있어, 실수나 오작동으로 인한 영향 범위가 커집니다.

**고치는 순서**
1. **필요 권한 파악:** 소스 코드, 환경변수, 로그, IAM Recommender(초과 권한 분석) 등을 통해 앱이 실제로 호출하는 Google Cloud API와 리소스를 확인합니다.
2. **전용 서비스 계정 생성 및 최소 권한 부여:** 권한이 없는 새 서비스 계정을 만든 뒤, 확인된 **최소한의 역할만 대상 리소스에 부여**합니다.
3. **트래픽 0% 리비전 배포:** 기존과 같은 이미지(`@sha256:...`)로 실행 서비스 계정만 바꾼 새 리비전을 `--no-traffic --tag=sa-test`로 배포합니다.
4. **응답 및 동작 비교:** 테스트 URL과 기존 운영 URL의 응답·로그를 비교해 인증, DB/스토리지/외부 API 호출이 정상인지 확인합니다.
5. **트래픽 전환 및 롤백 대비:** 문제가 없으면 트래픽을 새 리비전으로 전환하고, 이상이 생기면 즉시 되돌릴 수 있도록 이전 리비전을 잠시 남겨 둡니다.

**주의**: 필요한 권한이 하나라도 빠지면 앱이 실행 중 바로 오류(`403` 등)를 냅니다. 운영 사용자에게 영향이 가지 않도록 반드시 **트래픽 0% 테스트로 먼저 검증**한 뒤 트래픽을 넘기세요.

**명령 예시** (설명용 · 실행 전 영향 범위를 꼭 확인)
```bash
gcloud iam service-accounts create <SERVICE>-runtime --project=<PROJECT_ID>
gcloud run deploy <SERVICE> --region=<REGION> --image=<IMAGE>@sha256:<DIGEST> --service-account=<SERVICE>-runtime@<PROJECT_ID>.iam.gserviceaccount.com --no-traffic --tag=sa-test
gcloud run services update-traffic <SERVICE> --region=<REGION> --to-latest
```
