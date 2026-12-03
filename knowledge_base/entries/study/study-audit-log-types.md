---
id: study-audit-log-types
title: Cloud Audit Logs 종류 (관리 활동 · 데이터 액세스)
questions:
- 관리 활동 로그와 데이터 액세스 로그는 뭐가 달라?
- 감사 로그는 어떤 종류가 있어?
- Admin Activity 로그와 Data Access 로그는 어떻게 달라?
category: study
risk_area: visibility
tags:
- 로그
- audit log
- 감사
related:
  checklist:
  - 1-2
  - 1-6
  - 5-3
sources:
- title: 보안 실습 리포트
  ref: 클라우드보안에이전트기획/scc-study/scc-misconfig-study-report.html
status: active
version: 2
updated: '2026-12-02'
approved_by: seed
---

- **관리 활동(Admin Activity)**: 설정·권한 변경 기록. 항상 켜져 있고 끌 수 없으며 무료입니다.
- **데이터 액세스(Data Access)**: 데이터나 설정을 '읽은' 기록과 사용자 데이터 쓰기. 대부분 서비스에서 기본으로 꺼져 있고, 켜면 로그 양만큼 비용이 생깁니다.
- **시스템 이벤트(System Event)**: Google이 자동으로 한 작업 기록.
- **정책 거부(Policy Denied)**: 보안 정책 때문에 거부된 요청 기록.

한 줄로 비교하면: **관리 활동(Admin Activity)** 로그는 '누가 무엇을 **바꿨나**'(설정·권한 변경)를, **데이터 액세스(Data Access)** 로그는 '누가 무엇을 **읽었나**'(데이터·시크릿 조회)를 남깁니다.

침해 조사에서 "누가 시크릿을 읽었나"를 알려면 데이터 액세스 로그가 필요합니다. 관리 활동·시스템 이벤트는 `_Required` 버킷(400일), 나머지는 기본적으로 `_Default` 버킷(30일)에 보관됩니다.
