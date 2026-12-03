---
id: check-1-5
title: 중요 방화벽 규칙에 로깅을 켠다
questions:
- 방화벽 규칙 로깅은 왜 켜야 해?
- 방화벽에서 허용·차단된 접속 기록을 보려면?
category: checklist
risk_area: visibility
tags:
- 체크리스트 1-5
- P1
sources:
- title: GCP 보안 체크리스트 1-5
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 방화벽 규칙에서 어떤 연결이 허용(`ALLOW`)·차단(`DENY`)되었는지 기록해야 포트 스캐닝, 무차별 대입 공격, 비인가 접속 시도를 조기에 탐지하고 사고 원인을 추적할 수 있습니다.

**확인 방법**: 콘솔: VPC 네트워크 › 방화벽 › 로그 열

```bash
gcloud compute firewall-rules list --project=<PROJECT_ID> --format="table(name,direction,sourceRanges.list(),logConfig.enable)"
```

**조치**: 
 1. 중요 규칙 우선 활성화: IAP 허용 규칙 같은 관리자 접속 경로와 외부 노출·중요 차단 규칙부터 로깅을 켭니다.
 2. 로그 볼륨 확인: 트래픽이 많은 규칙에 일괄 적용하면 로그 양이 빠르게 늘어날 수 있으므로, 핵심 규칙 위주로 켜고 로그 증가량과 비용 영향을 확인합니다.
 3. IaC·정책 반영: 새로 추가하는 중요 방화벽 규칙에도 로깅 설정이 누락되지 않도록 Terraform 등 IaC나 배포 기준에 함께 반영합니다.

> 보안 체크리스트 1-5 · 우선순위 P1 · 위험 영역: 가시성 부족
