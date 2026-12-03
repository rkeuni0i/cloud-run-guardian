---
id: check-4-3
title: Cloud Run 확장 상한(max-instances)과 요청 제한을 둔다
questions:
- Cloud Run max-instances는 왜 설정해야 해?
- Cloud Run 비용 폭탄을 막으려면?
- Cloud Run 인스턴스가 끝없이 늘어나는 걸 막으려면?
- 트래픽이 몰려도 인스턴스 수를 제한하려면?
category: checklist
risk_area: workload
tags:
- 체크리스트 4-3
- P1
sources:
- title: GCP 보안 체크리스트 4-3
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 인스턴스 확장 상한(`max-instances`)이 없거나 지나치게 크면 트래픽 급증이나 버그·공격성 요청 시 인스턴스가 과도하게 늘어나 비용이 급증할 수 있습니다. 또한 늘어난 인스턴스가 데이터베이스(Cloud SQL 등)나 외부 API에 동시에 몰려 커넥션 고갈 같은 하위 시스템 장애로 이어질 수 있으므로, 확장 상한과 함께 동시성·타임아웃을 적절히 제한해야 합니다.

**확인 방법**: 콘솔: Cloud Run › 서비스 › 확장

```bash
gcloud run services describe <서비스> --region=<리전> --project=<PROJECT_ID> --format="value(spec.template.metadata.annotations)"
```

**조치**: 
 1. 서비스 목적에 맞춘 상한 설정: 서비스의 트래픽 특성과 하위 DB·외부 연동 한계를 고려해 max-instances 상한을 지정하고, 인스턴스당 처리 부하와 지연 요청을 통제할 수 있도록 concurrency와 timeout 값을 설정합니다.
 2. 예산 알림과 함께 운영: 비용 이상 알림(체크리스트 1-8 참고)과 함께 두어, 상한 도달이나 트래픽 이상 징후가 발생할 때 원인과 비용 영향을 함께 파악할 수 있게 합니다.
 3. 피크 트래픽 및 하위 한도 사전 확인: 상한을 너무 빡빡하게 잡으면 정상 피크나 배치·연동 급증 시 요청 지연·실패가 발생할 수 있으므로, 기존 트래픽 수준과 DB 최대 연결 수 등을 먼저 확인한 뒤 적용합니다.

> 보안 체크리스트 4-3 · 우선순위 P1 · 위험 영역: 동적 워크로드
