---
id: concept-service-account
title: 서비스 계정
questions:
- 서비스 계정이 뭐야?
- 서비스 계정과 사람 계정은 뭐가 달라?
category: concept
risk_area: access
tags:
- iam
- service account
related:
  rules:
  - IAM-02
  entries:
  - concept-least-privilege
sources:
- title: guardian 개념 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**서비스 계정**은 사람이 아니라 **애플리케이션, 서비스, 배포 파이프라인 등 워크로드가 Google Cloud 리소스에 접근할 때 사용하는 계정(앱의 신분증)**입니다.

사람처럼 브라우저나 아이디·비밀번호로 로그인하지 않고, 실행 중인 환경에서 짧은 수명의 토큰을 발급받아 API를 호출합니다. 이 때문에 **애플리케이션이 침해되거나 취약점이 악용되면, 해당 서비스 계정이 가진 권한이 곧 공격자의 권한**이 될 수 있습니다.

### 사람 계정과 비교 및 운영 포인트

| 구분 | 사람 계정(사용자) | 서비스 계정(워크로드) |
|---|---|---|
| **주체** | 개인 사용자·운영자 | 앱·Cloud Run·CI/CD 등 비인간 워크로드 |
| **인증 방식** | 로그인·MFA 등 사용자 인증 | 실행 환경 토큰 발급 등 자동 인증 |
| **보안 핵심** | 계정 탈취·피싱·과도한 역할 방지 | 전용 계정 분리, 최소 권한, 키 파일 남발 금지 |

- **전용 계정 사용**: 여러 서비스가 기본 Compute 서비스 계정을 함께 쓰지 않고, 서비스·역할별로 전용 서비스 계정을 만들어 최소 권한만 부여합니다. (최소 권한 원칙 참고)
- **정적 키 파일 최소화**: 외부 반출·유출 위험이 큰 서비스 계정 키(JSON) 생성은 피하고, Cloud Run·GCE 등 실행 환경이 제공하는 네이티브 인증을 우선 사용합니다.

**관련 점검**: IAM-02 (앱이 프로젝트 '마스터키'를 들고 실행 중)
