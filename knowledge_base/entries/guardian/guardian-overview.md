---
id: guardian-overview
title: guardian은 무엇을 점검하나요?
questions:
- guardian은 뭘 점검해?
- guardian 규칙은 몇 개야?
category: guardian
risk_area: general
tags:
- guardian
- 규칙
related:
  rules:
  - IAM-01
  - IAM-02
  - DATA-01
  - SUP-02
  - NET-01
sources:
- title: guardian 코드·문서
  ref: guardian/README.md
status: active
version: 2
updated: '2026-12-02'
approved_by: seed
---

guardian은 Google Cloud 프로젝트의 보안 상태를 진단하는 도구입니다. 기본 점검은 **Cloud Run 서비스 설정을 읽어 보안 규칙 5개로 확인**합니다. 설정을 직접 수정하거나 배포를 차단하지 않고 **읽기 전용(Read-only)**으로 상태를 진단하므로, 운영 환경에 부작용 없이 현재 구성을 빠르게 파악할 수 있습니다.

| 규칙 | 내용 | 심각도 |
|---|---|---|
| IAM-01 | 누구나 호출할 수 있게 공개됨 (allUsers) | HIGH |
| IAM-02 | 기본 Compute 서비스 계정으로 실행 | HIGH |
| DATA-01 | 환경변수에 비밀 값이 평문으로 있음 | CRITICAL |
| SUP-02 | 이미지를 태그로 지정 (digest 아님) | MEDIUM |
| NET-01 | ingress가 all (인터넷 어디서든 접근) | MEDIUM |

점검은 Google Cloud 설정을 **읽기만** 합니다. 설정 변경은 사람이 승인한 경우에만 권한변경 에이전트가 합니다.

### 그 밖의 기능

- **5대 위험 점검**: 보안 체크리스트 31개 항목(자동 판정 27개)을 가시성 부족·잘못된 구성·액세스 관리·동적 워크로드·규정 준수 다섯 영역으로 나눠 점검합니다. 자동으로 확인할 수 없는 항목은 '수동 확인'으로 표시합니다. 위쪽에서 서비스를 하나 고르면 그 서비스 관련 항목만 점검합니다.
- **지식 질문 답변**: "TLS가 뭐야?" 같은 질문에 지식베이스로 답하고, 지식베이스에 없으면 검색해 답합니다. 검색으로 만든 답은 미검증으로 표시됩니다.
- **변경 요청**: 고쳐 달라는 요청을 받으면 영향 범위와 위험도를 정리해 사람의 승인을 받습니다. 승인하면 방화벽 규칙 로깅 켜기·보안 API 사용 설정은 실행 전용 계정으로 실제로 바꾸고 다시 점검합니다. 그 밖의 변경은 실행할 명령만 만듭니다.

```bash
python -m guardian scan-live --project <PROJECT_ID>
python -m guardian check --project <PROJECT_ID>
python -m guardian agent "<요청>" --project <PROJECT_ID>
python -m guardian web --project <PROJECT_ID>
```
