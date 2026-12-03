---
id: check-4-1
title: 컨테이너 이미지 취약점 스캔을 켜고 CRITICAL CVE를 막는다
questions:
- 컨테이너 이미지 취약점 스캔은 어떻게 켜?
- CRITICAL CVE가 있는 이미지는 어떻게 막아?
category: checklist
risk_area: workload
tags:
- 체크리스트 4-1
- P0
sources:
- title: GCP 보안 체크리스트 4-1
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 컨테이너 이미지에 포함된 오래된 OS·라이브러리 패키지에는 알려진 취약점(CVE)이 존재할 수 있으며, 특히 CRITICAL·HIGH 등급 취약점은 침해로 이어질 위험이 큽니다. 배포가 잦을수록 자동 스캔으로 취약점을 조기에 찾아내고 위험한 이미지가 배포되지 않도록 막아야 합니다.

**확인 방법**: 콘솔: Artifact Registry › 저장소 › 이미지 › 취약점

```bash
gcloud services list --enabled --project=<PROJECT_ID> --filter="name:containerscanning"
```

**조치**: 
 1. 스캔 활성화 및 사전 점검: Container Scanning API를 활성화하고(이미지 스캔 횟수·저장량에 따라 비용이 발생할 수 있음), 로컬이나 CI 단계에서는 Trivy 등으로 빌드 전 취약점을 미리 점검합니다.
 2. 취약점 해소 및 배포 차단: CRITICAL·HIGH 등 기준 이상의 CVE가 발견되면 베이스 이미지와 의존 패키지를 패치된 버전으로 업데이트·재빌드하고, CI/CD 파이프라인이나 배포 정책에서 해당 이미지의 운영 배포를 차단합니다.
 3. 업그레이드 호환성 사전 확인: 베이스 이미지나 런타임·라이브러리 버전을 올릴 때는 테스트 환경에서 기존 애플리케이션 동작과 호환성을 먼저 확인해 배포 실패를 막습니다.

> 보안 체크리스트 4-1 · 우선순위 P0 · 위험 영역: 동적 워크로드
