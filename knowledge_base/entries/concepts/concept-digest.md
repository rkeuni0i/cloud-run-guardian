---
id: concept-digest
title: 이미지 Digest (sha256)
questions:
- 이미지 digest가 뭐야?
- '@sha256: 로 시작하는 건 뭐야?'
category: concept
risk_area: misconfig
tags:
- 이미지
- 공급망
related:
  rules:
  - SUP-02
sources:
- title: guardian 개념 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**이미지 Digest**는 컨테이너 이미지의 내용을 바탕으로 계산한 **고유 해시 지문(`sha256:...`)**으로, 이미지 내용이 바뀌지 않는 한 값이 변하지 않습니다.

태그는 사람이 구분하기 쉬운 이름표라 같은 태그(`:latest`, `:prod` 등)로 새 이미지를 다시 푸시하면 가리키는 내용이 바뀔 수 있습니다. 반면 **Digest가 같으면 동일한 이미지 내용임이 보장**되므로, 이미지 주소 뒤에 `@sha256:<해시>` 형태로 지정하면 검증된 버전을 정확히 배포하고 재현할 수 있습니다.

### 태그 vs. Digest 비교

| 구분 | 이미지 태그 (`:tag`) | 이미지 Digest (`@sha256:...`) |
|---|---|---|
| **성격** | 가변 이름표(덮어쓰기 가능) | 불변 지문(내용 기반 해시) |
| **내용 변경 시** | 같은 태그로 새 이미지가 올라갈 수 있음 | 해시 값이 달라짐 |
| **보안·운영 이점** | 직관적 식별·버전 표기 편의 | 배포 재현성, 무결성·스캔 결과 일치 보장 |

**관련 점검**: SUP-02 (이미지를 '바뀔 수 있는 이름표(태그)'로 지정)
