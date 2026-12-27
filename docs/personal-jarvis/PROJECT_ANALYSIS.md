# Personal JARVIS 프로젝트 분석

기준일: 2026-12-07 (KST)  
대상: `feat/personal-jarvis` / 기준 커밋 `c38a2615`

## 결론

OpenJarvis는 Python 코어, Rust 네이티브 확장, React/Tauri UI, Ollama 엔진, 에이전트·도구·메모리·스케줄러·보안 primitives를 이미 보유한다. 따라서 새 플랫폼을 만드는 대신 기존 경계를 유지한 채 `local-only` 정책 계층과 Windows Computer Use worker를 추가하는 전략이 적절하다. 현재 단계의 가장 큰 위험은 기능 부족보다 **외부 엔진 자동 탐색, 외부 도구 기본 활성화, Windows에서 무제한 대기하는 테스트/프로세스**다.

## 검증한 사실

- 브랜치와 HEAD는 각각 `feat/personal-jarvis`, `c38a2615 fix(frontend): add missing react-is dependency`다. 작업 트리는 분석 시작 시 변경이 없었다.
- 패키지는 Python 3.11–3.13을 지원하며, CLI(`jarvis`), FastAPI, React/Vite, Tauri, Rust/PyO3 확장을 포함한다.
- 모델 엔진에는 Ollama와 NIM이 즉시 등록되고, cloud/litellm 등은 선택 의존성이 설치되면 등록된다.
- 마스터플랜은 23개 백로그(J-01~J-23), P0 7개, P1 10개, P2 6개이며 시작 상태는 모두 `미착수`다. 이는 엑셀 작성 당시 상태다. 사용자가 확인한 설치·빌드·GUI·Ollama 정상 동작은 별도 증거를 갖춘 뒤 진행표에 반영해야 한다.
- 전체 수집은 10,267개다. 제공 로그에는 실제 실패 상세 요약이 남아 있지 않고 중단 전 진행 문자와 timeout dump만 있으므로, 실패 95/108건의 개별 원인은 아직 확정할 수 없다.

## 구조 요약

| 계층 | 현재 구현 | Personal JARVIS 방향 |
|---|---|---|
| UI | `frontend/` React/Vite, `frontend/src-tauri/` Tauri | 한국어 작업 상태·승인·중지 UX 재사용 |
| API/CLI | `src/openjarvis/server`, `cli` | local-only 진단과 정책 상태 표면화 |
| 에이전트 | `agents`, `workflow`, `scheduler`, `sessions` | 체크포인트·idempotency·작업 저널 강화 |
| 추론 | `engine/ollama.py`, `engine/multi.py`, discovery | Ollama allowlist, VRAM-aware 단일 모델 운영 |
| 도구/연동 | `tools`, `connectors`, `channels`, `mcp` | 기본 차단, 명시 승인된 로컬 도구만 노출 |
| 보안 | `security`, `sandbox`, Rust security crate | deny-by-default capability 및 egress broker |
| 메모리/관측 | `memory`, `traces`, `telemetry`, `analytics` | `J:\Memory`, 최소 수집·보존/삭제 정책 |

## 즉시 우선순위

1. J-02/J-03을 결합해 local-only 실행 경계를 먼저 만든다. 모델 선택만 Ollama로 바꾸는 것은 충분하지 않다.
2. 전체 테스트 재실행 대신 Windows-local, 외부/타 플랫폼, Docker를 분리한 baseline을 만든다.
3. ARM64·Hub 정체를 timeout이 있는 단일 재현으로 고정하고, 이후 테스트 자체의 시간 상한과 cleanup 계약을 구현한다.
4. Windows CUA(J-04~J-06)는 별도 저권한 worker와 명시 승인 없이는 시작하지 않는다.

## 증거와 한계

소스, 설정 예시, 네 개의 제공 로그, 마스터플랜을 읽었다. 실제 사용자 홈의 활성 `config.toml`, 자격 증명, 개인 데이터, 모델 파일은 읽지 않았다. 네트워크 호출과 전체 테스트 재실행도 하지 않았다. 따라서 활성 설정·실측 성능·개별 실패 108건의 전수 원인은 **미검증**이다.
