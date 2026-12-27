# 단계별 개발 계획

## Phase 1 — 분석 및 안정화 (현재)

산출물: 이 폴더의 분석 문서, 테스트 분류표, local-only 위협 모델, 변경 후보 목록.  
완료 기준: 애플리케이션 소스 무변경, 원인 미확정 항목은 추정으로 표기, 다음 변경 단위가 작고 검증 가능함.

## Phase 2 — P0 기반

| 순서 | 백로그 | 구현 결과 | 검증 게이트 |
|---|---|---|---|
| 2.1 | J-01 | pinned runtime manifest, doctor report | CLI/API/GUI smoke, git clean |
| 2.2 | J-02+J-03 | `local-only` profile, outbound deny, model allowlist | 외부 endpoint를 mock한 차단 회귀 20건 |
| 2.3 | 테스트 안정화 | marker/timeout/cleanup 정책 구현 | Windows-local suite가 상한 내 종료 |
| 2.4 | J-04 | read-only Windows observer | DPI/다중 모니터 10개 격리 fixture |
| 2.5 | J-05 | 승인형 input adapter + E-stop | Notepad/Explorer/Settings sandbox 10개 |
| 2.6 | J-06+J-07 | action journal, verifier, browser allowlist | 20개 workflow, 부작용 중복 0건 |

## Phase 3 — P1 실사용

J-09→J-10/J-11→J-12/J-13/J-14→J-15→J-16→J-17→J-23 순으로 진행한다. 각 작업은 하나의 기능 flag, 단위/통합/보안 테스트, rollback 문서, benchmark row를 함께 낸다.

## Phase 4 — P2 확장

J-18~J-22는 Phase 3 보안 게이트 후에만 진행한다. 모바일은 VPN/MFA, IoT/로봇은 simulator와 물리 E-stop을 먼저 통과해야 한다.

## 수정 후보 파일 (향후, 이번 단계에서 미수정)

- 추론/탐색: `src/openjarvis/engine/_discovery.py`, `multi.py`, `nim.py`, `cloud.py`, `cli/ask.py`, `cli/serve.py`
- 정책/도구: `src/openjarvis/security/capabilities.py`, `boundary.py`, `runtime.py`, `core/_network.py`, tool dispatch wiring
- 테스트: `pyproject.toml`, `tests/conftest.py`, ARM64·eval dataset tests 및 new policy tests
- Windows worker: 신규 `src/openjarvis/windows_cua/`와 격리된 integration fixtures
- UI: `frontend/src/`의 설정/승인/감사 화면, 필요 시 Tauri command boundary

변경은 P0-1부터 작은 PR/커밋 단위로 하고, 기준 커밋을 덮어쓰거나 push하지 않는다.

## Phase 2.1 반영

J-02는 inference 차단과 loopback broker까지 구현됐다. J-03은 default-deny,
승인 바인딩, workspace path 보호, audit 기존 기반, emergency-stop 기반까지
구현됐다. 다음 우선순위는 legacy Connector HTTP를 broker로 이전하고 approval
UI/API 계약과 structured shell launcher를 연결하는 것이다.
