---
id: check-2-7
title: 컨테이너 이미지를 태그 대신 digest로 고정한다
questions:
- 이미지를 digest로 고정해야 하는 이유는?
- latest 태그로 배포하면 뭐가 문제야?
category: checklist
risk_area: misconfig
tags:
- 체크리스트 2-7
- P1
related:
  rules:
  - SUP-02
  entries:
  - concept-digest
  - concept-image-tag
sources:
- title: GCP 보안 체크리스트 2-7
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: `:latest` 같은 이미지 태그는 새 빌드가 생기면 다른 이미지로 옮겨 붙을 수 있어, 재배포나 확장·롤백 시 의도하지 않은 코드나 취약한 빌드가 올라갈 수 있습니다. 내용 기반 해시인 `digest`(`@sha256:...`)로 고정하면 실제로 배포·실행되는 아티팩트의 불변성과 추적성을 보장할 수 있습니다.

**확인 방법**: guardian (SUP-02)

```bash
gcloud run services describe <서비스> --region=<리전> --project=<PROJECT_ID> --format="value(spec.template.spec.containers[0].image)"
```

**조치**:
 1. 검증된 digest로 재배포: 현재 실행 중이거나 보안·기능 검증을 마친 이미지의 @sha256:... digest를 확인해 해당 digest 주소로 다시 배포합니다.
 2. CI/CD 파이프라인에 digest 반영: 빌드 단계에서 생성된 이미지의 digest를 읽어 배포 명령이나 IaC·매니페스트에 주입하도록 파이프라인을 구성합니다.
 3. 배포·롤백 절차 업데이트: digest 고정 방식에서는 새 버전 반영 시 digest 값이 바뀌므로, 태그 덮어쓰기 대신 배포 이력(버전·digest 매핑)을 기준으로 배포와 롤백을 수행하도록 팀 기준을 맞춥니다.

> 보안 체크리스트 2-7 · 우선순위 P1 · 위험 영역: 잘못된 구성 (Misconfiguration)
