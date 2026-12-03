---
id: rule-data-01
title: 'DATA-01: API 키·비밀번호가 평문으로 노출됨'
questions:
- DATA-01가 뭐야?
- DATA-01 위반은 어떻게 고쳐?
- 환경변수에 API 키가 평문으로 있으면 왜 문제야?
- DATA-01은 왜 CRITICAL 등급이야?
category: rule
risk_area: access
tags:
- DATA-01
- guardian 규칙
related:
  checklist:
  - 3-5
  entries:
  - concept-secret-manager
  - concept-resource-level-binding
  - concept-version-pinning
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

환경변수에 API 키, 비밀번호, 토큰 같은 비밀 값이 **암호화되지 않은 평문**으로 그대로 들어 있는 상태입니다.

**쉽게 말하면**
모니터에 비밀번호를 적은 포스트잇을 붙여 둔 것과 같습니다. 서비스 설정을 볼 수 있는 사람이면 누구나 키 값을 읽을 수 있습니다. 반면 **Secret Manager**는 허락된 계정만 정해진 비밀만 꺼내 쓰게 해 주는 금고입니다.

**왜 CRITICAL 등급인가**
다른 규칙은 '공격 경로가 넓어지는' 문제지만, 평문 비밀 값은 노출되는 순간 그 키로 할 수 있는 일을 공격자가 **바로** 할 수 있습니다(외부 API 무단 사용·과금, 데이터베이스 접근 등). 또 값을 지워도 이미 복사된 키는 그대로 쓰여서 **키를 새로 발급해야만** 피해가 멈춥니다. 그래서 guardian 규칙 중 가장 높은 CRITICAL 로 판정합니다.

**왜 위험한가**
* **열람 범위가 너무 넓음:** 서비스 설정 조회 권한만 있어도 비밀 값이 그대로 보일 수 있습니다.
* **유출 경로가 많음:** 설정 내보내기, 디버그/실행 로그, 화면 공유나 캡처 과정에서 쉽게 새어 나갑니다.
* **추적과 교체가 어려움:** 평문 환경변수는 어디서 어떻게 쓰였는지 관리하기 어렵고, 유출 시 영향 범위를 파악하기 힘듭니다.

**고치는 순서**
1. **기존 시크릿 확인 및 생성:** Secret Manager에 이미 같은 값의 시크릿이 있는지 먼저 확인합니다. 없다면 새 시크릿을 만들고 값을 저장합니다.
2. **최소 권한 부여:** 앱이 사용하는 **전용 서비스 계정**에 **해당 시크릿 리소스 하나만 읽을 수 있는 권한(`secretAccessor`)**을 줍니다. 전체 시크릿이나 다른 서비스 계정과 공유하지 않도록 주의합니다.
3. **시크릿 참조 및 버전 고정:** 환경변수의 평문 값을 지우고 Secret Manager 참조로 바꿉니다. 이때 예기치 못한 변경을 막기 위해 `latest` 대신 **특정 버전 번호(`1`, `2` 등)**로 고정합니다.
4. **무중단 검증 후 트래픽 전환:** 새 설정을 반영한 뒤 **트래픽 0%(또는 소량 테스트)** 상태에서 앱이 정상 인증·동작하는지 먼저 확인하고, 문제가 없으면 실제 트래픽을 전환합니다.
5. **이전 리비전 정리 및 키 교체:** 기존 배포 리비전에는 여전히 평문 환경변수가 남아 있을 수 있습니다. 롤백이 필요 없어지면 이전 리비전을 정리하고, 기존에 노출되었을 가능성이 있는 **API 키·비밀번호 자체도 새 값으로 교체**합니다.

**주의**: 시크릿 값이 기존 평문과 같으면 앱 동작은 그대로 유지됩니다. 단, 서비스 계정에 `secretAccessor` 권한이 없거나 지정한 시크릿/버전이 없으면 배포가 실패합니다. 이미 평문이 노출된 적이 있다면 동작 확인 후 키를 재발급해 새 시크릿 버전으로 교체하는 것이 안전합니다.

**명령 예시** (설명용 · 실행 전 영향 범위를 꼭 확인)
```bash
gcloud secrets add-iam-policy-binding <ENV_NAME> --member="serviceAccount:<SERVICE>-runtime@<PROJECT_ID>.iam.gserviceaccount.com" --role="roles/secretmanager.secretAccessor"
gcloud run deploy <SERVICE> --region=<REGION> --image=<IMAGE>@sha256:<DIGEST> --remove-env-vars=<ENV_NAME> --set-secrets=<ENV_NAME>=<ENV_NAME>:1 --no-traffic --tag=sa-test
```
