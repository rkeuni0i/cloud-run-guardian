---
id: concept-secret-manager
title: Secret Manager
questions:
- Secret Manager가 뭐야?
- API 키나 비밀번호는 어디에 보관해야 해?
category: concept
risk_area: access
tags:
- secret
- 시크릿
- 비밀번호
related:
  rules:
  - DATA-01
  entries:
  - concept-resource-level-binding
sources:
- title: guardian 개념 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**Secret Manager**는 API 키, 토큰, 비밀번호, 인증서 같은 민감한 비밀 값을 암호화해 보관·관리하는 Google Cloud의 비밀 관리 서비스입니다.

코드나 일반 환경변수에 비밀 값을 평문으로 두면 저장소·설정·로그를 통해 노출될 수 있습니다. Secret Manager를 사용하면 **시크릿별 접근 권한(`roles/secretmanager.secretAccessor`) 지정, 버전 관리, Data Access 감사 로그를 통한 접근 이력 추적**이 가능하며, Cloud Run에서는 환경변수나 파일 형태로 시크릿을 연결해 쓸 수 있습니다.

### 주요 특징 및 운영 포인트

- **시크릿 단위 권한 제어**: 프로젝트 전체가 아니라 필요한 시크릿 하나에만 `roles/secretmanager.secretAccessor`를 부여해 접근 범위를 제한합니다. (리소스 수준 권한 부여 참고)
- **버전 관리 및 교체**: 비밀 값을 갱신할 때 새 버전을 추가하고 이전 버전을 비활성화·폐기할 수 있어 회전(Rotation) 관리가 수월합니다.
- **접근 감사 로그**: Data Access 감사 로그를 활성화하면 어떤 주체가 언제 시크릿 값에 접근했는지 기록을 남길 수 있습니다.
- **Cloud Run 연결**: 배포 시 시크릿을 환경변수 또는 마운트된 파일로 주입할 수 있으며, 실행 서비스 계정에 해당 시크릿 읽기 권한이 있어야 합니다.

**관련 점검**: DATA-01 (API 키·비밀번호가 평문으로 노출됨)
