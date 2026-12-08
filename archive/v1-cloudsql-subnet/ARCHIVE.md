# 보관본: v1 — Cloud SQL · VPC 서브넷 점검 포함 (2026-11-30)

Cloud Run 외에 **Cloud SQL 인스턴스**와 **VPC 서브넷**까지 점검하던 시점의 전체 사본입니다.
범위를 Cloud Run 으로 좁히면서 따로 보관했습니다. 이 폴더는 실행 코드에서 import 되지 않고,
기본 `pytest` 실행에도 포함되지 않습니다 (상위 폴더의 `pytest.ini` 가 `tests/` 만 지정).

## 이 보관본에만 있는 것

| 파일 | 내용 |
|---|---|
| `guardian/rules/cloudsql.py` | SQL-01 TLS 미강제 · SQL-02 공개 IP(0.0.0.0/0 이면 CRITICAL) · SQL-03 백업·삭제 보호 |
| `guardian/rules/network.py` | NET-05 VPC Flow Logs (프록시 전용 서브넷 제외) |
| `guardian/models.py` | `SqlInstanceSnapshot`, `SubnetSnapshot` |
| `guardian/snapshot.py` | `sql_from_json()`, `subnet_from_json()` |
| `guardian/collect.py` | Cloud SQL · 서브넷 조회 구간 |
| `tests/test_cloudsql_network.py` | 위 규칙 테스트 8개 |
| `tests/fixtures/cloudsql/` | tumbler-db **재구성** 데이터 (원본 삭제됨, 파일 안 `_reconstructed` 참고) |
| `tests/fixtures/subnets/` | 실제 서브넷 JSON (us-south1, Flow Logs 켠 뒤) |

## 보관본 그대로 실행해 보기

```bash
cd archive/v1-cloudsql-subnet
python -m pytest -q tests          # 49개
python -m guardian scan-live --project sample-project-01 --public cafe-core,gemini-chat,syncspace-360
```

## 다시 합치려면

위 표의 파일·함수를 상위 프로젝트에 복사하고, `guardian/rules/__init__.py` 맨 아래 import 에
`cloudsql, network` 를 추가한 뒤 `collect.py` 의 Cloud SQL·서브넷 구간을 되살리면 됩니다.
