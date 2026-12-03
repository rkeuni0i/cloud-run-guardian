---
id: rule-sup-02
title: 'SUP-02: 이미지를 ''바뀔 수 있는 이름표(태그)''로 지정'
questions:
- SUP-02가 뭐야?
- SUP-02 위반은 어떻게 고쳐?
- Cloud Run 이미지를 태그로 지정하면 왜 경고가 떠?
category: rule
risk_area: misconfig
tags:
- SUP-02
- guardian 규칙
related:
  checklist:
  - 2-7
  entries:
  - concept-digest
  - concept-image-tag
  - concept-supply-chain
sources:
- title: guardian 규칙 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
- title: SCC·서비스 계정 교체 실습 리포트
  ref: 클라우드보안에이전트기획/sa-study/sa-replacement-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

Cloud Run 서비스 설정이 컨테이너 이미지를 **변경 가능한 태그**(`:latest`, 날짜/버전 태그 등)로 가리키고 있는 상태입니다.

**쉽게 말하면**
태그는 진열대 선반에 붙인 이름표라서 나중에 다른 상품으로 옮겨 붙일 수 있고, **digest(`@sha256:...`)**는 해당 이미지 내용에 고유하게 매겨진 바코드입니다.

**왜 위험한가**
* **예고 없는 이미지 변경:** 태그가 가리키는 이미지가 바뀐 상태에서 재배포나 새 리비전 배포가 이뤄지면, 의도하지 않은 다른 빌드나 코드가 배포될 수 있습니다.
* **추적 및 재현 어려움:** 같은 태그라도 시점에 따라 가리키는 실물이 달라질 수 있어, 어떤 이미지가 실제 운영에 반영되었는지 확인하거나 과거 상태를 정확히 재현하기 어려워집니다.

**고치는 순서**
1. **현재 digest 확인:** 지금 서비스가 실행 중인 이미지의 정확한 digest(`@sha256:...`)를 먼저 확인합니다.
2. **digest로 고정 배포:** 확인한 `@sha256:<DIGEST>`를 지정해 다시 배포함으로써 서비스 설정이 특정 불변 이미지를 가리키도록 고정합니다 (애플리케이션 코드 자체는 바뀌지 않습니다).

**주의**: 현재 실행 중인 것과 같은 이미지를 digest로 다시 지정하는 작업이므로 앱 동작 자체는 그대로 유지되며, 설정 변경에 따른 새 리비전이 생성됩니다.

**명령 예시** (설명용 · 실행 전 영향 범위를 꼭 확인)
```bash
gcloud run deploy <SERVICE> --region=<REGION> --image=<IMAGE>@sha256:<DIGEST>
```
