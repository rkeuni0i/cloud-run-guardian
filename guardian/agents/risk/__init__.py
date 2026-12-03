"""5대 보안 위험 담당 에이전트 — 공통 그래프(base.py) + 영역별 판단 기준(아래)."""
from .base import AreaSpec, build_risk_agent

AREA_SPECS: dict[str, AreaSpec] = {s.area: s for s in [
    AreaSpec("visibility", "무엇이 안 보이는가: 감사 로그·공개 자원 목록·방화벽 로그·위험 변경 알림·비용 알림. "
             "침해가 일어났을 때 알아차리고 추적할 수 있는지가 핵심.", "로그·감사·알림·자산 파악"),
    AreaSpec("misconfig", "공개·기본값·이미지 고정 같은 설정 실수. 공개 웹으로 선언된 서비스의 공개는 의도된 것(오탐)으로 본다. "
             "Cloud Build 기본 버킷처럼 영향이 작은 자원은 우선순위를 낮출 수 있다.", "공개·기본값·이미지 고정"),
    AreaSpec("access", "사람·앱 권한, 키, 시크릿, 외부 도메인. 계정 하나가 뚫렸을 때의 피해 반경(blast radius)으로 판단. "
             "기본 Compute 계정 편집자, 평문 비밀, 키 파일은 피해 반경이 크다.", "권한·키·시크릿·피해 반경"),
    AreaSpec("workload", "이미지 취약점 스캔, 배포 파이프라인(빌드 계정·검증된 이미지), 확장 상한, 방치 자원. "
             "공급망 공격과 비용 폭주를 막는지가 핵심.", "이미지·파이프라인·확장·방치 자원"),
    AreaSpec("compliance", "민감 데이터 위치, 저장 리전, 준수율, 암호화 키, 증적. 조직 정책이 필요한 항목은 관리자 요청으로 처리.",
             "데이터 위치·리전·증적"),
]}

__all__ = ["AREA_SPECS", "AreaSpec", "build_risk_agent"]
