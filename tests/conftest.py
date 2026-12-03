import os
import sys
from pathlib import Path

# tests 에서 guardian 패키지를 import 할 수 있게 프로젝트 루트를 경로에 추가
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# 테스트가 실제 지식 후보 DB(data/guardian.db)를 건드리지 않게 메모리 DB 를 쓴다
os.environ["GUARDIAN_DB"] = ":memory:"
