---
id: check-2-1
title: SSH(22)·RDP(3389)를 0.0.0.0/0에 열지 않고 IAP로만 접속한다
questions:
- SSH 포트를 0.0.0.0/0에 열면 왜 위험해?
- VM 접속을 IAP로만 해야 하는 이유는?
category: checklist
risk_area: misconfig
tags:
- 체크리스트 2-1
- P0
related:
  entries:
  - study-default-firewall-rules
  - study-iap-tcp-forwarding
sources:
- title: GCP 보안 체크리스트 2-1
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: SSH(22)·RDP(3389) 포트를 `0.0.0.0/0`(전체 인터넷)에 열어두면 전 세계 자동화 스캐너와 봇의 무차별 대입 공격·초기 침투 표적이 되기 쉽습니다. IAP(Identity-Aware Proxy)를 통해 접속하면 VM 외부 IP 노출을 줄이고, Google IAM 인증과 권한을 거친 사용자만 안전하게 터널링으로 접속할 수 있습니다.

**확인 방법**: 콘솔: VPC 네트워크 › 방화벽

```bash
gcloud compute firewall-rules list --project=<PROJECT_ID> --filter="direction=INGRESS AND sourceRanges:0.0.0.0/0 AND disabled=false"
```

**조치**: 
 1. IAP 허용 규칙 및 권한 구성: IAP TCP 포워딩 소스 대역(35.235.240.0/20)에서 대상 포트(22/3389)로 들어오는 인그레스 방화벽 규칙을 허용하고, 접속 사용자·서비스 계정에 roles/iap.tunnelResourceAccessor 역할을 부여합니다.
 2. IAP 접속 테스트 후 0.0.0.0/0 제거 및 외부 IP 정리: IAP로 실제 SSH/RDP 접속이 되는지 먼저 검증한 뒤, 0.0.0.0/0 허용 방화벽 규칙을 삭제·제한하고 불필요한 VM 외부 IP를 제거합니다.
 3. 사전 확인 주의: 방화벽 규칙 삭제나 외부 IP 회수 전에 IAP 터널 접속 가능 여부와 VPC/서브넷의 Private Google Access 또는 NAT 등 외부 통신 요구사항을 먼저 확인해 작업 중 접속 단절을 막습니다.

> 보안 체크리스트 2-1 · 우선순위 P0 · 위험 영역: 잘못된 구성 (Misconfiguration)
