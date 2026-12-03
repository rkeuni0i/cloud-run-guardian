---
id: concept-canary-deploy
title: 카나리 배포
questions:
- 카나리 배포가 뭐야?
- 새 버전을 트래픽 0%로 먼저 배포하는 이유는?
category: concept
risk_area: workload
tags:
- 배포
- cloud-run
- 롤백
related:
  rules:
  - IAM-02
sources:
- title: guardian 개념 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**카나리 배포**는 새 버전(리비전)을 전체 사용자에게 한 번에 열지 않고, **트래픽 0% 또는 일부 비율에만 먼저 적용해 이상 여부를 확인한 뒤 점진적으로 확대**하는 배포 방식입니다.

보안 설정이나 서비스 계정을 바꾸는 배포에서는 권한 누락·인증 오류·환경변수 누락이 실제 요청 단계에서 드러나는 경우가 많습니다. 먼저 격리된 상태로 검증하면 장애나 오작동이 전체 서비스로 번지기 전에 막을 수 있습니다.

### Cloud Run 적용 흐름

1. **트래픽 0% 배포 및 태그 URL 검증**: `--no-traffic --tag=<태그>` 옵션으로 새 리비전을 배포해 실제 트래픽을 받지 않는 상태로 띄운 뒤, 생성된 태그 URL로 헬스 체크·핵심 API·권한 동작을 먼저 확인합니다.
2. **단계적 트래픽 전환**: 검증이 끝나면 `gcloud run services update-traffic`으로 트래픽을 일부(예: 10%) 또는 전량으로 전환하며 로그·에러율을 관찰합니다.
3. **신속한 롤백**: 응답 오류나 권한 문제가 감지되면 이전 정상 리비전으로 트래픽을 다시 돌려 서비스 영향을 최소화합니다.

**관련 점검**: IAM-02 (앱이 프로젝트 '마스터키'를 들고 실행 중)
