---
id: study-test-iam-permissions
title: testIamPermissions로 내 권한 확인하기
questions:
- testIamPermissions가 뭐야?
- 내 계정에 특정 권한이 있는지 확인하는 방법은?
category: study
risk_area: access
tags:
- iam
- '403'
- 권한 확인
related:
  entries:
  - concept-least-privilege
sources:
- title: 보안 실습 리포트
  ref: 클라우드보안에이전트기획/scc-study/scc-misconfig-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

testIamPermissions는 "이 권한들 중에 내가 가진 것은 무엇인가?"를 묻는 Google Cloud API입니다. 확인하고 싶은 권한 이름 목록을 보내면, 그중 호출한 계정이 실제로 가진 권한만 돌려줍니다. 아무것도 바꾸지 않는 읽기 전용 확인입니다.

**언제 쓰나**: 작업이 403(권한 없음)으로 실패했을 때, 어떤 권한이 빠졌는지 정확히 찾을 때 씁니다.

프로젝트에 대해서는 gcloud에 전용 명령이 없어, 보통 액세스 토큰으로 REST API를 직접 호출합니다.

```bash
curl -s -X POST \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  https://cloudresourcemanager.googleapis.com/v1/projects/<PROJECT_ID>:testIamPermissions \
  -d '{"permissions": ["run.services.update", "iam.serviceAccounts.actAs"]}'
```

응답의 `permissions`에 없는 권한이 '빠진 권한'입니다.
