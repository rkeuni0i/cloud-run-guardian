# Cloud Run Guardian — 룰 엔진 v1

Cloud Run · Cloud SQL · VPC 서브넷 보안 설정을 **결정론적 규칙**으로 점검하고 100점 만점 점수를 매깁니다.
(기획안: `../클라우드보안에이전트기획/cloud-run-security-agent-plan.md`, 코드 구조 설명: `docs/architecture.html`)
사실 판단은 코드가 하고, 설명·우선순위는 나중에 LLM 계층이 맡습니다.

## 규칙 (9개)

| ID | 리소스 | 점검 | 심각도 | 점수 영역 |
|---|---|---|---|---|
| IAM-01 | Cloud Run | `allUsers`/`allAuthenticatedUsers` 에 호출 권한 | HIGH | IAM |
| IAM-02 | Cloud Run | 기본 Compute 서비스 계정 사용 | HIGH | IAM |
| DATA-01 | Cloud Run | 환경변수 평문 비밀 (이름 패턴 + 값 패턴) | CRITICAL | 데이터 |
| SUP-02 | Cloud Run | 서비스 템플릿 이미지를 태그로 참조 | MEDIUM | 공급망 |
| NET-01 | Cloud Run | `ingress: all` | MEDIUM | 네트워크 |
| SQL-01 | Cloud SQL | TLS 미강제 (`sslMode`) | HIGH | 데이터 |
| SQL-02 | Cloud SQL | 공개 IP (승인된 네트워크에 `0.0.0.0/0` 이면 CRITICAL) | MEDIUM/CRITICAL | 네트워크 |
| SQL-03 | Cloud SQL | 자동 백업 또는 삭제 보호 꺼짐 | MEDIUM | 가용성·감사 |
| NET-05 | 서브넷 | VPC Flow Logs 꺼짐 (프록시 전용 등 제외) | LOW | 가용성·감사 |

SQL-01~03, NET-05 는 SCC 실습(2026-11-30)에서 손으로 고친 항목을 옮긴 것입니다.
IAM-01/NET-01 은 '의도'를 코드로 알 수 없어, 공개 서비스는 `--public` 으로 알려 줍니다.

## 점수 (100점)

배점: IAM 30 · 네트워크 25 · 데이터 20 · 공급망 15 · 가용성·감사 10 (기획안 2.2절)
영역 점수 = 배점 × 통과 가중치 ÷ 전체 가중치 (CRITICAL 4 · HIGH 3 · MEDIUM 2 · LOW 1).
점검할 리소스가 없는 영역은 빼고 100점으로 환산합니다.

## 실행 (이 폴더에서)

```bash
python -m pytest -q                                                    # 테스트 (49개)

# 프로젝트 전체 실시간 점검 + 점수 (gcloud 로그인 필요, list/get-iam-policy 만 호출 = 읽기 전용)
python -m guardian scan-live --project sample-project-01 --public cafe-core,gemini-chat,syncspace-360
python -m guardian scan-live --project sample-project-01 --json

# 저장된 fixture 로 Cloud Run 서비스 하나 점검
python -m guardian scan tests/fixtures/gemini-chat --revision gemini-chat-00001-8dj
```

종료 코드: 위반이 있으면 1, 없으면 0 (CI 에서 배포 차단용).

## 테스트 데이터 (`tests/fixtures/`)

| 폴더 | 출처 |
|---|---|
| `cafe-core/`, `gemini-chat/`, `syncspace-360/`, `minutes-agent/` | 실제 gcloud JSON (서비스 계정 교체 전/후 리비전). 비밀 값은 앞 4글자만 남기고 가림 |
| `subnets/default-us-south1.json` | 실제 gcloud JSON (Flow Logs 켠 뒤). '켜기 전'은 테스트에서 로그 설정만 제거해 재구성 |
| `cloudsql/tumbler-db-*.json` | **재구성**: 인스턴스를 삭제해 원본이 없으므로 실습 중 기록한 값으로 작성 (파일 안 `_reconstructed` 참고) |

`python scripts/fetch_fixtures.py` 로 실제 데이터를 다시 받을 수 있습니다 (조회만, 설정 변경 없음).

## 다음 단계

- 3주차: 배포 이벤트(Eventarc)로 자동 실행, Cloud Run 에 에이전트 배포 (읽기 전용 서비스 계정)
- 4주차: LLM 이 서비스 유형 추론(공개 의도) + 한국어 설명·우선순위
