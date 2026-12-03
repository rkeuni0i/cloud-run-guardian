---
id: check-3-8
title: 개인이 아닌 그룹에 권한을 주고, 정기적으로 접근을 검토한다
questions:
- 권한을 개인 대신 그룹에 줘야 하는 이유는?
- 접근 권한 검토는 얼마나 자주 해?
category: checklist
risk_area: access
tags:
- 체크리스트 3-8
- P1
sources:
- title: GCP 보안 체크리스트 3-8
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 개인 계정(`user:`)마다 IAM 권한을 직접 부여하면 팀 이동이나 퇴사 시 권한 회수가 누락되기 쉽고, 시간이 지날수록 불필요한 권한이 쌓입니다. 업무·역할별 Google 그룹(`group:`)에 권한을 부여하면 그룹 구성원만 관리해도 여러 프로젝트와 리소스의 접근 권한을 일관되게 통제할 수 있습니다.

**확인 방법**: 콘솔: IAM - 주 구성원(Principal) 유형이 그룹(`group`)이 아닌 개인 사용자(`user`)로 직접 등록된 항목을 확인합니다.

```bash
gcloud projects get-iam-policy <PROJECT_ID> --flatten="bindings[].members" --filter="bindings.members:user:" --format="table(bindings.role,bindings.members)"
```

**조치**: 
 1. 역할별 Google 그룹 생성 및 권한 부여: 직무·권한 수준에 맞춰 Google 그룹(예: 조회자, 배포 담당자, 운영 관리자 등)을 만들고, 각 그룹에 필요한 최소 역할만 부여합니다.
 2. 그룹 전환 확인 후 개인 바인딩 제거: 기존 개인 계정(user:)을 대상 그룹에 추가해 실제 접근·배포가 정상 동작하는지 먼저 확인한 뒤, 프로젝트 IAM에서 개인 직접 바인딩을 제거합니다. (비상 관리자 계정은 예외 기준을 별도로 관리)
 3. 분기별 정기 접근 검토: 최소 분기마다(조직 개편·퇴사 발생 시 수시 포함) 각 그룹의 구성원 목록과 그룹에 부여된 역할이 현재 업무와 맞는지 검토해 불필요한 접근 권한을 회수합니다.

> 보안 체크리스트 3-8 · 우선순위 P1 · 위험 영역: 액세스 관리
