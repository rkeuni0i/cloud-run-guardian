---
id: check-2-5
title: default VPC(자동 모드)를 쓰지 않는다
questions:
- default VPC를 쓰면 왜 안 좋아?
- 자동 모드 VPC의 문제는 뭐야?
category: checklist
risk_area: misconfig
tags:
- 체크리스트 2-5
- P1
sources:
- title: GCP 보안 체크리스트 2-5
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: `default` VPC와 자동 모드 서브넷은 모든 리전에 서브넷과 기본 방화벽 규칙을 자동으로 생성하므로, 불필요한 리전 노출이나 과도하게 넓은 기본 규칙으로 인해 공격 표면이 커질 수 있습니다. 필요한 리전과 대역만 명시한 커스텀 VPC를 쓰면 네트워크 경계를 더 명확히 통제할 수 있습니다.

**확인 방법**: 콘솔: VPC 네트워크

```bash
gcloud compute networks list --project=<PROJECT_ID>
```

**조치**: 
 1. 커스텀 VPC 구성 및 전환: 실제 운영에 필요한 리전과 IP 대역만 포함한 커스텀 VPC와 방화벽 규칙을 설계·생성하고, 대상 리소스와 네트워크 설정을 이전합니다.
 2. 의존성 확인 후 default 삭제: default 네트워크나 그 안의 서브넷·방화벽 규칙을 참조하는 VM·서비스·스크립트가 없는지 먼저 확인한 뒤 default 네트워크를 삭제합니다.
 3. 자동 생성 차단 정책 요청: 새 프로젝트 생성 시 default 네트워크가 만들어지지 않도록 조직 정책(compute.skipDefaultNetworkCreation) 적용을 관리자에게 요청하고, IaC 템플릿에서도 커스텀 VPC 생성을 표준으로 둡니다.

> 보안 체크리스트 2-5 · 우선순위 P1 · 위험 영역: 잘못된 구성 (Misconfiguration) · 조직 관리자 권한이 필요할 수 있음
