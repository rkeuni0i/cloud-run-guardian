---
id: study-impersonation
title: 서비스 계정 가장 (Impersonation)
questions:
- 서비스 계정 가장(impersonation)이 뭐야?
- 키 파일 없이 서비스 계정 권한으로 명령을 실행하려면?
category: study
risk_area: access
tags:
- iam
- service account
- 키 없는 인증
related:
  entries:
  - concept-service-account
  checklist:
  - 3-4
sources:
- title: 보안 실습 리포트
  ref: 클라우드보안에이전트기획/scc-study/scc-misconfig-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

가장(impersonation)은 사용자가 키 파일 없이 서비스 계정의 짧은 수명 토큰을 받아, 그 서비스 계정의 권한으로 작업하는 방식입니다.

- 사용자에게 그 서비스 계정에 대한 `roles/iam.serviceAccountTokenCreator`가 있어야 합니다.
- 감사 로그에는 실행 계정(서비스 계정)과 함께 **실제로 요청한 사람**이 `serviceAccountDelegationInfo`로 남습니다.
- 키 파일이 없으니 유출될 키도 없습니다.

```bash
gcloud run services list --region=<REGION> --impersonate-service-account=<SA_NAME>@<PROJECT_ID>.iam.gserviceaccount.com
```
