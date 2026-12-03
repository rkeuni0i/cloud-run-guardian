---
id: check-2-6
title: 'VM: 외부 IP 금지, OS Login, Shielded VM'
questions:
- VM에 외부 IP를 주면 왜 위험해?
- OS Login이랑 Shielded VM은 왜 켜?
category: checklist
risk_area: misconfig
tags:
- 체크리스트 2-6
- P1
sources:
- title: GCP 보안 체크리스트 2-6
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: VM에 외부 IP가 있으면 인터넷 노출 면적이 늘어나고, 메타데이터 기반 SSH 키를 수동으로 다루면 권한 회수 누락 같은 관리 실수가 생기기 쉽습니다. **OS Login**으로 IAM 기반 SSH 접근을 일원화하고 **Shielded VM**으로 부팅 단계 무결성을 보호하면 VM 생성 시점의 보안 위험을 크게 줄일 수 있습니다.

**확인 방법**: 콘솔: Compute Engine › VM 인스턴스

```bash
gcloud compute instances list --project=<PROJECT_ID> --format="table(name,zone.basename(),networkInterfaces[0].accessConfigs[0].natIP)"
```

**조치**: 
 1. 외부 IP 미할당 및 IAP·네트워크 경로 구성: 새 VM은 외부 IP 없이 생성하고 IAP로 접속하도록 구성하며, 패키지 설치 등 외부 통신이 필요하면 Private Google Access나 Cloud NAT 경로를 사용합니다.
 2. OS Login 및 Shielded VM 활성화: 메타데이터에 enable-oslogin=TRUE를 설정해 IAM 계정 기반으로 SSH 접근을 관리하고, Shielded VM 옵션을 활성화합니다.
 3. 기존 워크로드·부팅 호환성 확인: 커스텀 이미지나 특수 드라이버·모듈을 쓰는 VM은 Shielded VM 옵션 적용 시 부팅·모듈 로드에 문제가 없는지 먼저 확인하고, 필요 시 조직 정책으로 기본 기준을 강제합니다.

> 보안 체크리스트 2-6 · 우선순위 P1 · 위험 영역: 잘못된 구성 (Misconfiguration) · 조직 관리자 권한이 필요할 수 있음
