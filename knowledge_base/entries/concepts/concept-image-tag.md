---
id: concept-image-tag
title: 컨테이너 이미지 태그
questions:
- 컨테이너 이미지 태그가 뭐야?
- 이미지 태그와 digest는 뭐가 달라?
category: concept
risk_area: misconfig
tags:
- 이미지
- latest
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

**컨테이너 이미지 태그**는 이미지 버전을 사람이 구분하기 쉽게 붙인 **이름표(`:latest`, `:v1.0.0`, `:dev` 등)**입니다.

태그는 고정된 값이 아니라 **다른 이미지로 옮겨 붙일 수 있는 가변 이름표**입니다. 같은 태그로 새 이미지를 다시 푸시하면 기존 이미지와 이름이 같아도 가리키는 내용이 바뀔 수 있으므로, "다시 배포"만 해도 이전과 다른 코드나 패키지가 실행될 위험이 있습니다.

### 태그 활용과 운영 배포 기준

- **편의성과 한계**: 개발·조회 단계에서는 직관적이지만, 같은 태그를 덮어쓰면 **언제 어떤 코드가 배포되었는지 추적하기 어려워집니다.**
- **`:latest` 주의**: `:latest`는 "검증된 최신"이 아니라 "가장 최근에 푸시된 이미지"를 뜻할 뿐이며, 의도치 않은 변경이 섞이기 쉽습니다.
- **운영 배포 기준**: 운영 환경 배포나 롤백은 변하지 않는 **이미지 Digest(`@sha256:...`)**로 고정해, 스캔·검증된 정확한 이미지가 실행되도록 관리하는 것이 안전합니다.

**관련 점검**: SUP-02 (이미지를 '바뀔 수 있는 이름표(태그)'로 지정)
