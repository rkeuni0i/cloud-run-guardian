---
id: check-1-8
title: 예산·비용 이상 알림을 둔다
questions:
- 예산 알림은 왜 설정해야 해?
- 클라우드 비용이 갑자기 늘면 알 수 있는 방법은?
category: checklist
risk_area: visibility
tags:
- 체크리스트 1-8
- P1
sources:
- title: GCP 보안 체크리스트 1-8
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 갑작스러운 비용 증가는 크립토마이닝 같은 침해 사고의 대표적인 신호일 수 있으며, 트래픽 급증이나 인스턴스 상한 미설정(`Cloud Run`의 `max-instances` 누락 등)으로 인한 요금 폭탄을 조기에 인지하는 데도 도움이 됩니다.

**확인 방법**: 콘솔: 결제 › 예산 및 알림

```bash
gcloud billing budgets list --billing-account=<결제계정ID>
```

**조치**: 
 1. 예산 및 임계치 알림 설정: 대상 프로젝트 또는 서비스 단위로 예산을 잡고, 50%·90%·100% 등 단계별 알림 기준과 수신 채널(이메일, Pub/Sub 등)을 설정합니다.
 2. 권한 확인 및 관리자 요청: 예산 설정 권한이 없다면 결제 관리자에게 예산 생성 및 알림 연동을 요청합니다.
 3. 리소스 상한 함께 점검: 비용 알림은 사후 인지용 안전망이므로, Cloud Run max-instances 등 자동 확장 상한 설정과 이상 징후 발생 시 즉시 점검할 대응 순서도 함께 확인해 둡니다.

> 보안 체크리스트 1-8 · 우선순위 P1 · 위험 영역: 가시성 부족 · 조직 관리자 권한이 필요할 수 있음
