---
id: study-console-project-picker
title: 콘솔에서 Cloud Run 서비스가 안 보일 때
questions:
- 콘솔에서 Cloud Run 서비스 목록이 안 보여
- 콘솔에서 조직을 선택했더니 서비스에 들어갈 수 없어
category: study
risk_area: general
tags:
- console
- 콘솔
- 프로젝트
sources:
- title: 보안 실습 리포트
  ref: 클라우드보안에이전트기획/sa-study/sa-replacement-study-report.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

콘솔 상단의 **프로젝트 선택기**에 조직(학교·회사 도메인)이 선택돼 있으면, Cloud Run처럼 프로젝트 단위로 있는 서비스 목록이 비어 보이거나 권한 오류가 납니다.

1. 프로젝트 선택기를 열어 조직이 아니라 **실제 프로젝트**를 고릅니다.
2. 그래도 안 보이면 그 프로젝트에서 내 계정에 `run.services.list` 권한(예: Cloud Run 뷰어 역할)이 있는지 확인합니다.
3. gcloud에서는 `gcloud config get-value project`로 지금 선택된 프로젝트를 확인합니다.
