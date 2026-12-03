---
id: check-4-6
title: 쓰지 않는 서비스·리비전·이미지를 정리한다
questions:
- 안 쓰는 리비전과 이미지는 지워야 해?
- 오래된 서비스를 정리하는 게 왜 보안에 좋아?
category: checklist
risk_area: workload
tags:
- 체크리스트 4-6
- P2
sources:
- title: GCP 보안 체크리스트 4-6
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 사용하지 않고 방치된 서비스, 구버전 리비전, 오래된 컨테이너 이미지는 최신 보안 패치나 설정 점검이 누락되기 쉬운 공격 표면이 됩니다. 불필요한 자원을 정리하면 관리 대상과 노출 면적을 줄이고 불필요한 리소스·비용 누적도 막을 수 있습니다.

**확인 방법**: guardian 서비스별 보기 / Cloud Run 리비전 목록

```bash
gcloud run revisions list --project=<PROJECT_ID> --format="table(metadata.name,status.conditions[0].status)"
```

**조치**: 
 1. 미사용 대상 식별: 트래픽이 없는 오래된 서비스, 롤백 대상에서 제외된 구버전 리비전, 더 이상 배포에 쓰지 않는 이미지·태그를 구분해 정리 목록을 만듭니다.
 2. 의존성 및 롤백 요건 사전 확인: 삭제 전에 다른 서비스·스케줄러·웹훅·이벤트 트리거·CI/CD 스크립트가 해당 리비전이나 서비스·이미지를 호출·참조하고 있지 않은지, 긴급 롤백에 꼭 필요한 버전인지 먼저 확인합니다.
 3. 단계적 삭제 및 기록: 의존성이 없는 것을 확인한 뒤 구버전 리비전과 미사용 서비스·이미지를 삭제하고, 변경 이력을 남겨 추후 추적할 수 있게 합니다.

> 보안 체크리스트 4-6 · 우선순위 P2 · 위험 영역: 동적 워크로드
