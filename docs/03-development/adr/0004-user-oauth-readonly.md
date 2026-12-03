# ADR-0004 · 사용자 본인 Google 계정의 읽기 전용 권한으로 조회

- 상태: **채택**
- 날짜: 2026-12-01

## 배경
여러 사용자가 쓰게 되면서, 서버 PC의 gcloud 계정(ADC) 하나로 모든 프로젝트를 조회하면 남의 프로젝트도 볼 수 있게 된다.

## 결정
Google OAuth(OIDC)로 로그인하고 **읽기 전용 범위**(`cloud-platform.read-only`, `run.readonly`, `compute.readonly`, `devstorage.read_only`)만 받는다. 조회는 사용자 토큰으로 `gcloud`를 실행한다(빈 `CLOUDSDK_CONFIG` + 호출마다 임시 토큰 파일). → 2026-12-02부터는 같은 사용자 토큰으로 Google API를 REST로 직접 부른다([ADR-0009](0009-rest-reader.md)). 토큰은 메모리에서 요청 헤더로만 쓴다. 토큰은 서버 메모리 세션에만 두고 디스크·DB에 저장하지 않는다.

## 검토한 대안
| 대안 | 장점 | 단점 |
|---|---|---|
| **사용자 OAuth 읽기 전용 (선택)** | 사용자가 볼 수 있는 것만 보임, 권한 분리 | 일부 API는 읽기 전용 범위가 없어 '수동 확인'으로 남음 |
| 서버 ADC 하나 | 구현 단순 | 권한 분리 불가, 교육기관 계정 권한 노출 |
| IAP | 배포 환경에 적합 | Cloud Run 배포가 먼저 필요 (Phase 7) |

## 결과
- Cloud Run API는 `cloud-platform.read-only`를 받지 않아 `run.readonly`를 따로 요청해야 했다.
- IAM 서비스 계정·Secret Manager·Cloud SQL·SCC·Asset 등은 맞는 읽기 전용 범위가 없어 '수동 확인'으로 표시하고 이유·해결 방법을 함께 보여 준다.
