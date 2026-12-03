---
id: check-4-5
title: 검증된 이미지만 배포되게 한다 (Binary Authorization)
questions:
- Binary Authorization이 뭐야?
- 검증된 이미지만 배포되게 하려면?
category: checklist
risk_area: workload
tags:
- 체크리스트 4-5
- P1
related:
  entries:
  - concept-supply-chain
sources:
- title: GCP 보안 체크리스트 4-5
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 수동으로 빌드했거나 출처·보안 검증이 확인되지 않은 컨테이너 이미지가 운영 환경에 배포되면 공급망 공격이나 알려진 취약점 노출로 이어질 수 있습니다. **Binary Authorization**을 적용하면 배포 단계에서 정책과 검증 증명(서명·증명인)을 확인해, 승인된 이미지만 실행되도록 통제할 수 있습니다.

**확인 방법**: 콘솔: 보안 › Binary Authorization

```bash
gcloud services list --enabled --project=<PROJECT_ID> --filter="name:binaryauthorization"
```

**조치**: 
 1. 드라이런(감사 모드)으로 영향 먼저 확인: 처음부터 배포를 차단하기보다 드라이런 모드로 먼저 적용해, 기존 배포 파이프라인과 실행 중인 이미지 중 정책 위반 대상이 있는지 로그·경고로 확인합니다.
 2. 증명(서명) 연동 후 강제 적용: CI/CD나 취약점 스캔(체크리스트 4-1 참고)을 통과한 이미지에 검증 증명(Attestation)을 부여하도록 구성한 뒤, 검증된 이미지만 허용하는 강제 정책으로 전환합니다.
 3. 기존 배포 파이프라인 및 비상 대응 사전 점검: 강제 전환 전에 모든 정식 배포 경로가 증명을 생성하는지 확인하고, 긴급 장애 시 우회(Break-glass) 절차가 필요하다면 사유·감사 로그 남김 기준을 함께 마련합니다.

> 보안 체크리스트 4-5 · 우선순위 P1 · 위험 영역: 동적 워크로드
