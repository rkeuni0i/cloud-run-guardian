---
id: check-1-4
title: VPC Flow Logs를 켠다
questions:
- VPC Flow Logs는 왜 켜?
- 네트워크 트래픽 기록은 어떻게 남겨?
category: checklist
risk_area: visibility
tags:
- 체크리스트 1-4
- P1
sources:
- title: GCP 보안 체크리스트 1-4
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: VPC Flow Logs는 네트워크의 '출입 기록부' 역할을 합니다. 패킷 내용(페이로드) 대신 출발지·목적지 IP·포트·프로토콜 등 통신 흐름을 남겨, 침해 사고 시 공격자의 내부 이동이나 외부 데이터 유출 경로를 추적하는 핵심 근거가 됩니다.

**확인 방법**: 콘솔: VPC 네트워크 › VPC 흐름 로그

```bash
gcloud compute networks subnets list --project=<PROJECT_ID> --format="table(name,region.basename(),enableFlowLogs)"
```

**조치**:
 1. 기존 주요 서브넷 활성화: 운영 서비스나 외부 통신이 있는 서브넷부터 콘솔로 흐름 로그를 켭니다.
 2. 로그 볼륨·비용 조절: 트래픽이 많은 서브넷은 집계 간격과 샘플링 비율을 조정해 과도한 로그 비용을 방지합니다.
 3. 신규 서브넷 표준화: 새로 생성하는 서브넷도 빠짐없이 활성화되도록 Terraform 등 IaC 코드나 네트워크 생성 템플릿에 기본 옵션으로 반영합니다.

> 보안 체크리스트 1-4 · 우선순위 P1 · 위험 영역: 가시성 부족
