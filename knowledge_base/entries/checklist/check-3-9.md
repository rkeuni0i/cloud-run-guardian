---
id: check-3-9
title: 고권한은 필요할 때만 잠깐 받는다 (JIT, Privileged Access Manager)
questions:
- JIT 권한이 뭐야?
- Privileged Access Manager는 언제 써?
category: checklist
risk_area: access
tags:
- 체크리스트 3-9
- P2
sources:
- title: GCP 보안 체크리스트 3-9
  ref: 클라우드보안에이전트기획/gcp-security-checklist.html
status: active
version: 1
updated: '2026-12-01'
approved_by: seed
---

**왜 필요한가**: 운영자나 개발자 계정에 고권한을 상시로 부여해 두면, 계정 탈취나 작업 실수가 발생했을 때 즉시 큰 피해로 이어질 수 있습니다. **JIT(Just-In-Time) 권한 부여**와 **Privileged Access Manager(PAM)**를 적용하면 평상시에는 최소 읽기 권한만 유지하고, 배포·긴급 조치 등 필요한 시점에만 승인 절차를 거쳐 제한된 시간 동안만 고권한을 사용하게 해 피해 반경을 줄일 수 있습니다.

**확인 방법**: 콘솔: IAM 및 관리자 › Privileged Access Manager - 프로젝트·폴더·조직에 등록된 자격(Entitlement) 목록과 승인·유효 시간 설정을 확인합니다.

```bash
# 콘솔에서 자격(Entitlement) 확인
```

**조치**: 
 1. 고권한 작업을 PAM 자격으로 분리: 배포, 인프라 변경, 보안 설정 수정 등 고권한 역할을 PAM 자격(Entitlement)으로 정의하고, 요청 사유 입력·승인자 검토·최대 유효 시간 제한을 설정합니다.
 2. 상시 권한을 읽기 중심으로 축소: PAM 자격으로 정상적으로 권한 요청·승인이 이루어지는지 먼저 검증한 뒤, 담당자·그룹의 기존 상시 고권한을 회수하고 평상시에는 읽기 전용(Viewer 등) 권한만 남깁니다.
 3. 긴급 장애 대응 예외(Break-glass) 마련: 승인자가 즉시 응답하기 어려운 심야·긴급 장애 상황을 대비해 별도로 통제·감사되는 비상 접근 절차를 함께 준비해 둡니다.

> 보안 체크리스트 3-9 · 우선순위 P2 · 위험 영역: 액세스 관리
