---
id: check-2-8
title: 설정을 코드(IaC)로 관리하고 배포 전에 정적 점검한다
questions:
- IaC로 설정을 관리하면 뭐가 좋아?
- 배포 전에 설정을 정적 점검하려면?
category: checklist
risk_area: misconfig
tags:
- 체크리스트 2-8
- P2
sources:
- title: GCP 보안 체크리스트 2-8
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 콘솔에서 직접 수정한 설정은 변경 사유나 이력을 추적하기 어렵고, 시간이 지나며 실제 환경과 코드가 어긋나는 드리프트(Drift)가 생기기 쉽습니다. 설정을 코드(IaC)로 관리하면 사전 리뷰와 자동화된 정적 보안 점검을 통해 잘못된 구성이 운영에 반영되기 전에 걸러낼 수 있습니다.

**확인 방법**: 프로젝트 저장소에 Terraform 등 IaC 코드가 관리되고 있는지, PR/CI 파이프라인에 정적 점검 단계가 포함되어 있는지 확인합니다.

```bash
# 예: checkov -d ./terraform
```

**조치**: 
 1. 핵심 인프라 코드화: VPC, 방화벽, Cloud Run 등 주요 자원과 보안 설정을 Terraform 같은 IaC 코드로 정의해 변경 이력을 남깁니다.
 2. PR 단계 정적 점검 자동화: 코드 변경 시 PR이나 CI 과정에서 Checkov, Trivy 등으로 위험한 구성을 자동 검사하고, Critical/High 이슈는 병합 전 수정하도록 기준을 둡니다.
 3. 드리프트 및 시크릿 관리 주의: 기존 수동 설정 자산을 코드로 가져올 때는 실제 상태와의 차이를 먼저 확인하고, 변수·상태 파일(tfstate 등)에 민감정보나 시크릿 값이 노출되지 않도록 안전하게 관리합니다.

> 보안 체크리스트 2-8 · 우선순위 P2 · 위험 영역: 잘못된 구성 (Misconfiguration)
