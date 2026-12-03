---
id: study-org-policy
title: 조직 정책 (Organization Policy)
questions:
- 조직 정책이 뭐야?
- 프로젝트 편집자인데 조직 정책을 바꿀 수 있어?
category: study
risk_area: compliance
tags:
- org policy
- 조직
- 관리자
related:
  checklist:
  - 3-4
  - 3-7
  - 5-2
  - 2-2
sources:
- title: 보안 실습 리포트
  ref: 클라우드보안에이전트기획/scc-study/scc-misconfig-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

조직 정책은 조직·폴더·프로젝트에 '제약 조건'을 걸어 **특정 설정 자체를 못 하게** 막는 기능입니다. IAM이 "누가 할 수 있나"라면, 조직 정책은 "무엇을 할 수 없나"입니다.

자주 쓰는 제약 조건:
- `iam.disableServiceAccountKeyCreation`: 서비스 계정 키 생성 금지
- `iam.allowedPolicyMemberDomains`: 우리 도메인 밖 계정에 권한 부여 금지 (도메인 제한 공유)
- `gcp.resourceLocations`: 자원을 만들 수 있는 리전 제한
- `storage.publicAccessPrevention`: 버킷 공개 금지

설정하려면 보통 조직 수준의 조직 정책 관리자(`roles/orgpolicy.policyAdmin`) 권한이 필요해서, 교육기관·회사 계정에서는 관리자에게 요청해야 합니다.

```bash
gcloud org-policies list --project=<PROJECT_ID>
```
