---
id: check-3-4
title: 서비스 계정 키(JSON 파일)를 만들지 않는다
questions:
- 서비스 계정 키 파일을 만들면 왜 위험해?
- JSON 키 없이 서비스 계정으로 인증하는 방법은?
category: checklist
risk_area: access
tags:
- 체크리스트 3-4
- P0
related:
  entries:
  - study-impersonation
sources:
- title: GCP 보안 체크리스트 3-4
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 사용자가 생성한 서비스 계정 키(JSON 파일)는 외부로 유출되거나 코드 저장소·로컬 PC에 남을 경우, 만료 전까지 공격자가 해당 서비스 계정의 권한을 그대로 쓸 수 있는 고위험 자격 증명입니다. 외부 환경에서는 단기 자격 증명을 쓰는 Workload Identity Federation을, 내부에서는 연결된 서비스 계정이나 서비스 계정 가장(Impersonation)을 활용하는 것이 안전합니다.

**확인 방법**: 콘솔: IAM 및 관리자 › 서비스 계정 › 키

```bash
for sa in $(gcloud iam service-accounts list --project=<PROJECT_ID> --format="value(email)"); do echo "$sa"; gcloud iam service-accounts keys list --iam-account=$sa --managed-by=user --project=<PROJECT_ID>; done
```

**조치**:
 1. 대체 인증 방식 전환: 외부 CI/CD·외부 시스템 연동은 JSON 키 대신 Workload Identity Federation으로 구성하고, 내부 작업은 연결된 서비스 계정이나 가장(Impersonation) 방식으로 전환합니다.
 2. 기존 키 회수 및 차단 정책 요청: 사용 중인 곳을 대체한 뒤 기존 JSON 키를 삭제하고, 새 키 발급이 막히도록 조직 정책(iam.disableServiceAccountKeyCreation) 적용을 관리자에게 요청합니다.
 3. 기존 연동 영향 사전 점검: 키를 비활성화·삭제하기 전에 해당 키 파일을 참조하던 배포 파이프라인, 로컬 스크립트, 외부 서비스가 없는지 먼저 확인해 인증 오류를 막습니다.

> 보안 체크리스트 3-4 · 우선순위 P0 · 위험 영역: 액세스 관리 · 조직 관리자 권한이 필요할 수 있음
