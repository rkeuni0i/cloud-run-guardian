---
id: check-3-7
title: 조직 밖 계정에 권한을 못 주게 한다 (도메인 제한 공유)
questions:
- 도메인 제한 공유가 뭐야?
- 회사 밖 계정에 권한을 못 주게 하려면?
category: checklist
risk_area: access
tags:
- 체크리스트 3-7
- P1
related:
  entries:
  - study-org-policy
sources:
- title: GCP 보안 체크리스트 3-7
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 개인 Gmail이나 외부 조직 계정에 IAM 권한을 부여하면, 퇴사 시 계정 회수나 2단계 인증(MFA) 강제 같은 조직 보안 통제가 미치지 못합니다. **도메인 제한 공유(`constraints/iam.allowedPolicyMemberDomains`)** 정책을 적용하면 승인된 Google Workspace 또는 Cloud Identity 디렉터리에 속한 계정만 권한을 받을 수 있어 외부 유출·통제 이탈을 막을 수 있습니다.

**확인 방법**: 콘솔: IAM 및 관리자 › 조직 정책

```bash
gcloud resource-manager org-policies describe constraints/iam.allowedPolicyMemberDomains --project=<PROJECT_ID> --effective
```

**조치**: 
 1. 기존 외부 계정 및 공개 바인딩 검토: 현재 프로젝트·리소스 IAM에 등록된 개인 이메일, 외부 협력사 계정, allUsers 등 외부 주체가 있는지 먼저 조사하고 정리 또는 이관 계획을 세웁니다.
 2. 허용 고객 ID 지정 및 관리자 요청: 허용할 내부 Google Workspace 또는 Cloud Identity 고객 ID만 지정해 constraints/iam.allowedPolicyMemberDomains 정책을 적용하도록 조직 관리자에게 요청합니다.
 3. 외부 협업 예외 기준 수립: 외부 파트너 접근이 꼭 필요한 경우에는 개인 Gmail을 쓰지 않고, 조직 내 게스트 계정 발급 또는 승인된 제휴 조직의 고객 ID 등록 등 추적 가능한 절차를 따릅니다.

> 보안 체크리스트 3-7 · 우선순위 P1 · 위험 영역: 액세스 관리 · 조직 관리자 권한이 필요할 수 있음
