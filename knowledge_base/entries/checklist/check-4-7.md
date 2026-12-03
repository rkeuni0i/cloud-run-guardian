---
id: check-4-7
title: 런타임 위협 탐지를 켠다 (SCC Event/Container Threat Detection)
questions:
- 런타임 위협 탐지가 뭐야?
- Container Threat Detection은 언제 써?
- 실행 중인 컨테이너에 대한 공격은 어떻게 탐지해?
- 운영 중인 워크로드의 침해 징후를 잡는 기능은?
category: checklist
risk_area: workload
tags:
- 체크리스트 4-7
- P2
sources:
- title: GCP 보안 체크리스트 4-7
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 배포 전 설정 점검과 이미지 취약점 스캔을 통과했더라도, 실행(런타임) 중에 발생하는 제로데이 악용, 토큰 탈취, 권한 상승, 리버스 셸 같은 침해 행위까지 모두 막기는 어렵습니다. 런타임 위협 탐지를 켜면 로그와 워크로드 실행 행위를 실시간으로 분석해 공격 징후를 조기에 포착할 수 있습니다.

**확인 방법**: 콘솔: SCC › 설정 › 서비스

```bash
# SCC Premium/Enterprise 필요
```

**조치**: 
 1. SCC 유료 등급 및 탐지 서비스 활성화 검토: 조직 관리자와 협의해 SCC Premium/Enterprise 등급 도입 여부를 검토하고, 지원 대상 환경에 맞춰 Event Threat Detection과 Container Threat Detection을 활성화합니다.
 2. 단계적 대안으로 감사 로그 알림 먼저 적용: 유료 등급 도입 전이거나 예산 제약이 있는 경우, 감사 로그 기반 보안 알림(체크리스트 1-7 참고)을 우선 구성해 권한 상승·민감 API 호출 등 주요 이상 징후를 감지합니다.
 3. 과금 및 알림 대응 체계 사전 확인: 유료 탐지 서비스는 보호 대상 자산·로그 규모에 따라 비용이 발생하고 초기 오탐 알림이 생길 수 있으므로, 예상 비용과 알림 수신·조치 담당 체계를 먼저 확정한 뒤 적용합니다.

> 보안 체크리스트 4-7 · 우선순위 P2 · 위험 영역: 동적 워크로드 · 조직 관리자 권한이 필요할 수 있음
