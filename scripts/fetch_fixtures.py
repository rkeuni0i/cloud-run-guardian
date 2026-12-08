"""실제 Cloud Run 설정을 읽기 전용으로 받아 테스트 데이터(fixture)로 저장한다.

- gcloud describe / get-iam-policy 만 호출한다 (클라우드 설정을 바꾸지 않음).
- 환경변수 값 중 비밀로 보이는 것은 앞 4글자만 남기고 'x'로 가린다.
  (형태는 유지되므로 DATA-01 규칙 테스트는 가능하지만, 실제 키는 파일에 남지 않는다.)
- 실제 프로젝트 ID·프로젝트 번호·Cloud Run 주소 해시는 저장 전에 가짜 값으로 바꾼다.
  (저장소가 공개라서 — 테스트는 가짜 값 sample-project-01 · 987654321098 · abcd1234ef 를 기대한다)

사용법:  python scripts/fetch_fixtures.py <실제 프로젝트 ID>
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from guardian.secrets import looks_secret  # noqa: E402

FAKE_PROJECT = "sample-project-01"
FAKE_NUMBER = "987654321098"
FAKE_RUN_HASH = "abcd1234ef"
PROJECT = ""   # main() 에서 인자로 받음 (실제 ID 를 코드에 적지 않는다)
OUT = ROOT / "tests" / "fixtures"

# (서비스, 리전, [리비전들])  — 수정 전/후 리비전을 함께 저장
TARGETS = [
    ("cafe-core", "asia-northeast3", ["cafe-core-00006-d9r", "cafe-core-00007-xol"]),
    ("gemini-chat", "asia-northeast3", ["gemini-chat-00001-8dj", "gemini-chat-00002-lip"]),
    ("syncspace-360", "asia-northeast3", ["syncspace-360-00006-9g4", "syncspace-360-00007-bud"]),
    ("minutes-agent", "us-central1", []),  # 처음부터 전용 SA를 쓰던 서비스 (비교용)
]

GCLOUD = shutil.which("gcloud") or "gcloud"


def gcloud_json(*args: str) -> dict:
    cmd = [GCLOUD, *args, f"--project={PROJECT}", "--format=json"]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


def redact(value: str) -> str:
    return value[:4] + "x" * max(len(value) - 4, 0)


def redact_env(obj: dict) -> int:
    """리소스 JSON 안의 컨테이너 환경변수 중 비밀로 보이는 평문 값을 가린다."""
    count = 0
    spec = obj.get("spec", {})
    pod_spec = spec.get("template", {}).get("spec", spec)  # service는 template 아래, revision은 바로 spec
    for container in pod_spec.get("containers", []):
        for env in container.get("env", []):
            if "value" in env and looks_secret(env["name"], env["value"]):
                env["value"] = redact(env["value"])
                count += 1
    return count


def anonymize(text: str, project: str, number: str) -> str:
    """실제 프로젝트 ID·번호·*.run.app 주소 해시를 가짜 값으로 바꾼다."""
    text = text.replace(project, FAKE_PROJECT)
    if number:
        text = text.replace(number, FAKE_NUMBER)
    return re.sub(r"(https://[a-z0-9-]+?-)[a-z0-9]{10}(-[a-z]{2}\.a\.run\.app)", rf"\g<1>{FAKE_RUN_HASH}\g<2>", text)


_NUMBER = ""


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = anonymize(json.dumps(data, ensure_ascii=False, indent=2), PROJECT, _NUMBER)
    path.write_text(text, encoding="utf-8")


def main() -> None:
    global PROJECT, _NUMBER
    if len(sys.argv) != 2:
        sys.exit("사용법: python scripts/fetch_fixtures.py <실제 프로젝트 ID>")
    PROJECT = sys.argv[1]
    _NUMBER = gcloud_json("projects", "describe", PROJECT).get("projectNumber", "")
    for service, region, revisions in TARGETS:
        base = OUT / service
        svc = gcloud_json("run", "services", "describe", service, f"--region={region}")
        n = redact_env(svc)
        save(base / "service.json", svc)
        save(base / "iam-policy.json",
             gcloud_json("run", "services", "get-iam-policy", service, f"--region={region}"))
        print(f"[{service}] service.json (redacted {n}), iam-policy.json")
        for rev in revisions:
            data = gcloud_json("run", "revisions", "describe", rev, f"--region={region}")
            n = redact_env(data)
            save(base / f"revision-{rev}.json", data)
            print(f"[{service}] revision-{rev}.json (redacted {n})")


if __name__ == "__main__":
    main()
