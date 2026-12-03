---
id: rule-iam-01
title: 'IAM-01: 누구나 호출할 수 있게 공개됨'
questions:
- IAM-01가 뭐야?
- IAM-01 위반은 어떻게 고쳐?
- Cloud Run 서비스에 allUsers 호출 권한이 있으면 위험해?
category: rule
risk_area: misconfig
tags:
- IAM-01
- guardian 규칙
related:
  checklist:
  - 2-4
  entries:
  - concept-run-invoker
  - concept-allusers
  - concept-blast-radius
sources:
- title: guardian 규칙 설명 (knowledge.py)
  ref: guardian/guardian/knowledge.py
- title: SCC·서비스 계정 교체 실습 리포트
  ref: 클라우드보안에이전트기획/sa-study/sa-replacement-study-report.html
status: active
version: 2
updated: '2026-12-02'
approved_by: seed
---

Cloud Run 서비스 호출 권한(`roles/run.invoker`)에 `allUsers`가 포함되어 있어, 인터넷의 누구나 인증 없이 이 서비스를 호출할 수 있는 상태입니다.

**쉽게 말하면**
가게 문을 24시간 활짝 열어 둔 상태입니다. 손님을 맞는 매장(의도된 공개 웹)이라면 정상이지만, 직원 전용 창고(내부 API·관리용 서비스)라면 위험합니다.

**왜 위험한가**
* **무인증 접근 가능:** 내부용 API나 미보호 엔드포인트가 열려 있으면 스캐너·자동화 봇이 접근해 데이터 조회·변경이나 오작동을 유발할 수 있습니다.
* **영향 범위 확대:** 외부에서 아무 제약 없이 호출할 수 있어 비정상 트래픽에 따른 비용 증가나 서비스 부하로 이어질 수 있습니다.

**괜찮은 경우**
일부러 인터넷에 공개하도록 설계한 서비스라면 정상입니다. 이 경우 취약점 상세의 **'일부러 공개한 서비스예요 → 공개 지정하고 다시 판정'** 버튼을 누르면 통과로 처리됩니다.

**고치는 순서**
1. **공개 대상 여부 확인:** 이 서비스가 일부러 공개한 웹/서비스인지, 내부·특정 대상만 호출해야 하는 API인지 먼저 구분합니다.
2. **기존 호출자 점검:** 내부·제한용이라면 최근 7일 요청 로그를 확인해 인증 없이 들어오는 정상 사용자, 웹훅, 배치나 외부 연동이 있는지 파악합니다. (외부 웹훅처럼 인증 헤더를 붙이기 어려운 호출원이 있다면 별도 인증·중계 방식이 필요한지도 함께 확인합니다.)
3. **권한 먼저 부여 후 `allUsers` 제거:** 실제로 호출해야 하는 서비스 계정·사용자·그룹에만 `roles/run.invoker`를 **먼저** 부여하고, 정상 호출 경로를 확인한 뒤 `allUsers`를 제거합니다.

**주의**: `allUsers`를 제거하는 즉시 인증 없이 접속하던 브라우저 사용자, 스크립트, 웹훅은 `403` 오류를 받게 됩니다. 반드시 필요한 호출 권한을 먼저 반영한 뒤 제거하세요.

**명령 예시** (설명용 · 실행 전 영향 범위를 꼭 확인)
```bash
gcloud run services remove-iam-policy-binding <SERVICE> --region=<REGION> --member="allUsers" --role="roles/run.invoker"
```
