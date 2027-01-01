# 진행표

최신 요약: 2026-12-30 (KST). 아래의 오래된 날짜별 항목은 당시의 기록이며 현재 상태는 이 요약을 우선한다.

| 범위 | 확인된 상태 | 남은 완료 조건 |
|---|---|---|
| 환경·로컬 모델·Desktop | Ollama/모델/실제 Desktop 실행과 승인 후 `file_write` 성공 | 배포·복구·백업 및 전체 회귀 |
| Phase 2.3.2 승인 | trusted session, Native Confirmation 및 GUI 파일 생성 검증 | 남은 모든 고위험 작업의 동일한 승인 경계 검증 |
| Phase 2.3.3 HTTP 정책 | RSS, Google 일부, 보호된 Web Search·Hybrid, Ollama/vLLM/LM Studio 경계 대상 회귀 통과 | MCP 도구 호출 승인, 기타 Connector 데이터 API·OAuth·SDK HTTP 전수 연결 또는 보호 런타임 기본 거부 |
| Phase 2.3.4~2.3.5 | 미완료 | 감사/프로세스 격리 및 보안 최종 검증 |
| 이후 화면 인식·PC 제어·기억·음성·모바일 | 미착수 또는 완료 근거 없음 | 각 기능 구현과 통합 E2E |

과거 전체 진행률 58.2%와 STEP 10 95%는 2026-12-16 당시 값이다. 현재 동일 기준으로 재산정하지 않았으므로 최신 완료율로 사용하지 않는다. 운영 Ollama·모델·DB나 GUI 승인 테스트를 이 단계에서 다시 실행하지 않았다.

## 이전 기준선 기록 (2026-12-07 KST)

| 단계 | 상태 | 근거 |
|---|---|---|
| 환경 준비 | 사용자 확인 완료 | Python 의존성, Rust 확장, Ollama/GPU, CLI/API, frontend build/GUI, react-is 수정 커밋 |
| Phase 1 분석 | 완료 | 소스·마스터플랜·제공 로그 분석, 본 폴더 문서 작성 |
| 전체 baseline 안정화 | 진행 전 | 10,267 collected, 제공 실행은 41% 부근 timeout |
| local-only enforcement | 진행 전 | 설계 완료, 코드 변경 미시작 |
| Windows CUA | 진행 전 | 설계만 존재 |
| P1/P2 기능 | 진행 전 | 구현/실측 미확인 |

## 마스터플랜 백로그 상태

엑셀의 J-01~J-23은 모두 `미착수`로 기재되어 있다. 다만 사용자 제공 환경 확인은 J-01의 일부 완료 기준(doctor/health/기본 채팅)을 시사한다. 재현 가능한 명령 로그와 버전 manifest를 수집한 뒤에만 J-01 상태를 `부분 완료`로 변경한다.

## 이번 작업 변경 범위

`docs/personal-jarvis/` 문서만 추가했다. 애플리케이션·테스트·설정·lock 파일은 변경하지 않았다. 네트워크, 유료 API, GitHub push, 전체 테스트 실행은 수행하지 않았다.

## Phase 2 실제 결과 (2026-12-14 KST)

## Phase 2.1 실제 결과 (2026-12-14 KST)

## Phase 2.2 실제 Ollama E2E (2026-12-14 KST)

## Phase 2.3 승인 경계 통합 (진행 중)

- `ApprovalManager`의 pending/cancel 기능과 `/v1/security/approvals` metadata
  API를 추가했다. 승인 token은 API payload에 포함하지 않으며 ToolExecutor만
  소비한다.
- approve/deny/cancel mutation은 `approval_ui_authorizer`가 주입되지 않으면
  HTTP 503 fail-closed다. loopback은 사용자 신원이 아니므로 인증 근거로 쓰지
  않는다. React/desktop trusted-session bridge는 미구현이다.
- 관련 단위 테스트 9 passed, Ruff 통과. J-03은 60%로만 상향한다.
- readiness 복구 확인: 기존 `ollama` listener PID 39644가 11434를 점유하고
  있었으며 `/api/version` 0.09초, `/api/tags` 0.656초로 정상 응답했다.
  이전 테스트용 `serve`의 timeout은 readiness 실패가 아니라 기존 listener와의
  port bind 충돌이었다. 다른 프로세스는 종료하지 않았다.
- 실제 Qwen3.5 9B: cold load 84.455초, 48 token 77.01 tok/s, warm 한국어
  응답 0.203초. 실제 OpenJarvis FastAPI 경로에서 `/health=200`, 허용 모델
  두 개, 비허용 모델 403, Qwen completion 200을 확인했다.
- 실제 GPT-OSS 20B: cold load 167.112초, 32 token 115.27 tok/s, warm 한국어
  응답 0.688초. 단일 모델 로드 정책을 준수해 동시 로드는 하지 않았다.
- 실제 Qwen stream: 4 chunks, done=true, 4.641초. J-02는 85%로 상향하되
  OpenJarvis 외부 포트 E2E 및 GUI 대화는 미검증이다. J-03은 55% 유지.
- 단계 4(capability default-deny): 부분 완료 → 기본 profile 및 runtime 구현.
- 단계 5(secret/audit/approval): 부분 완료 → one-shot approval, 기존 SQLite audit,
  emergency-stop 기반. UI/API approval bridge와 structured audit 확장은 미완료.
- 단계 11(browser/network policy): 부분 완료 → HTTP broker/MCP 경로. legacy
  connector·browser·native 통신은 미통제 경로로 남음.
- J-02 약 75%, J-03 약 55% (실제 E2E와 전 호출점 통합 전까지 완료 처리 금지).
- 전체 17단계 중 완료 2, 부분 완료 7, 미착수 8. J-01 부분 완료, J-02/J-03 부분
  완료, J-04~J-23 미착수다.
- J-02/J-03의 첫 구현을 완료했다. `security.local_only`는 기본 활성화되며 허용 모델은 `qwen3.5:9b`, `gpt-oss:20b`다.
- NIM, cloud, LiteLLM, gemma.cpp는 discovery 전에 제외된다. 허용되지 않은 모델은 API에서 HTTP 403, engine wrapper에서 `LocalOnlyPolicyError`를 반환한다.
- `/v1/models`는 allowlist만 반환한다. MultiEngine은 호출 직전에 실제 route가 hosted backend인지 재검사한다.
- 핵심 회귀: 36 passed, 6 deselected(external), 0 failed. 프런트엔드 production build 성공.
- 실제 Ollama 모델 응답/오프라인 물리망 테스트는 실행하지 않았다. 로컬 Ollama 서비스와 사용자 모델을 건드리지 않기 위한 의도적 미실행이다.

## 17단계 진행표

| 단계 | 상태 |
|---|---|
| 1 환경/빌드 기준선 | 부분 완료 |
| 2 Local-Only inference | 완료 |
| 3 outbound AI engine 차단 | 완료(엔진 경로) |
| 4 capability default-deny profile | 설계/기존 기능 재사용, policy file 미구성 |
| 5 secret/audit/approval | 기존 기능 유지, 통합 검증 대기 |
| 6 테스트 분류/marker | 부분 완료 |
| 7 timeout/process cleanup | ARM64 완료, 전역 적용 대기 |
| 8 Windows observer | 미착수 |
| 9 GUI input/E-stop | 미착수 |
| 10 workflow recovery | 미착수 |
| 11 browser policy | 미착수 |
| 12 planning/verifier | 미착수 |
| 13 coding workspace | 미착수 |
| 14 memory/RAG | 미착수 |
| 15 research/documents/voice | 미착수 |
| 16 UI approval/status | 미착수 |
| 17 operation/backup/benchmark | 미착수 |

## J-01~J-23 현황

J-01 부분 완료(사용자 확인), J-02 부분 완료, J-03 부분 완료, J-04~J-23 미착수다. 완료 0, 부분 완료 3, 미착수 20으로 관리한다. 기존 엑셀 원본 상태는 변경하지 않았다.
## Secure Bootstrap IPC 실제 Windows 검증 결과 (2026-12-15 KST)

- Python protocol core와 Named Pipe child transport, `jarvis serve` desktop bootstrap option, Rust parent Named Pipe/HMAC/PID 검증 코드를 추가했다.
- Tauri 기본 capability에서 일반 WebView의 `process:*`, `shell:*` 권한을 제거했다. bootstrap은 invoke command가 아닌 Rust boot 경로만 사용한다.
- Cargo cache가 동일 사용자 경로(`C:\Users\황용하\.cargo\registry`)에 존재함을 확인했다. frontend production build 후 `cargo check --locked --offline --target x86_64-pc-windows-msvc`가 성공했다.
- 실제 E2E: `cargo test ... desktop_bootstrap`에서 2 passed(정상 Rust parent/Python child handshake 및 forged HMAC 차단). 총 test runtime 0.40초이며 secret/token/proof 출력은 없었다.
- 처음 정상 E2E가 timeout된 원인은 Python이 64 bytes/EOF를 기다린 반면 parent proof 계약은 정확히 32 bytes였기 때문이다. 정확 32-byte 읽기로 수정했다. venv launcher의 client PID 차이는 root-child 후손 검증으로 수정했다.
- J-03 승인 bootstrap 기반은 부분 완료 상태다. 실제 Tauri GUI 승인 세션 소비, child/parent 강제 종료 및 다른 사용자 ACL 침투 시험은 아직 미검증이다.

## Phase 2.3.2-D Desktop approval IPC (2026-12-15 KST)

- dedicated `approval` window, Rust-only session broker, approval IPC commands, React `SecureApprovalPanel`을 추가했다. main WebView의 approval mutation 호출은 Rust window-label 검증으로 거부된다.
- `approval_list`도 trusted UI session을 요구하도록 변경했다. frontend production build, cargo check, security regression 18 passed를 확인했다.
- 실제 Tauri Desktop process 실행과 native dialog 사용자 클릭, backend restart/old-session invalidation, approval-bound test tool execution은 아직 미실행이며 완료 처리하지 않는다.

## Phase 2.3.2-E 실행 검증 (2026-12-15 KST)

- 격리 pytest에서 confirmation-required ToolExecutor가 승인된 harmless workspace file을 한 번만 작성하고, replay·취소·argument 변경·Emergency Stop에서는 파일을 작성하지 않음을 확인했다.
- 빌드한 `frontend/src-tauri/target/debug/openjarvis-desktop.exe`를 실제 Windows에서 실행했다. initial setup 화면은 inference source를 시작하거나 모델을 다운로드하지 않는 상태였고, 테스트 후 프로세스 종료를 확인했다.
- backend bootstrap, trusted session issuance, approval window, native confirmation의 실제 사용자 클릭 E2E는 inference source/backend를 시작해야 한다. 운영 Ollama/backend를 건드리지 않는 원칙상 이번 자동 실행에서는 **미실행**으로 남겼다.

## Phase 2.3.2-G DesktopBootConfig (2026-12-15 KST)

- Rust `DesktopBootConfig`를 추가했다. 기본 profile은 기존 loopback `127.0.0.1:8000`을 유지하며, `OPENJARVIS_DESKTOP_PROFILE=test`에서는 `OPENJARVIS_DESKTOP_TEST_ROOT`와 `OPENJARVIS_DESKTOP_BACKEND_PORT`가 모두 없거나 유효하지 않으면 fail-closed 한다.
- test root는 `J:\Tests\DesktopLifecycle`의 실제 하위 디렉터리만 허용한다. UNC, base root 자체, base 밖 경로, link root, 0/8000 port를 거부한다. test profile 오류 시 production endpoint로 fallback하지 않는다.
- backend spawn, readiness probe, API base, approval IPC, cloud reload, port availability 및 legacy `run_jarvis_command`에 BootConfig를 연결했다. test child에만 `OPENJARVIS_HOME`, `OPENJARVIS_CONFIG`, data/workspace/log root를 전달한다.
- 검증: `cargo test --locked --offline desktop_boot_config` 4 passed, `cargo fmt --check`, `cargo check --locked --offline --target x86_64-pc-windows-msvc`, `git diff --check` 통과. 실제 Desktop lifecycle harness/E2E와 J:\Tests 실경로 profile 실행은 아직 수행하지 않았다.

## Phase 2.3.2-H Desktop Lifecycle Harness (2026-12-15 KST)

- `scripts/test-desktop-lifecycle.ps1`를 추가했다. 매 실행마다 `J:\Tests\DesktopLifecycle\<RunID>` 아래 Config/Data/Workspace/Logs/Results와 WebView용 AppData/LocalAppData/Temp/UserProfile를 만들고, test profile·동적 loopback port를 Desktop child에만 전달한다.
- Rust test profile의 inference setup 저장소를 `<RunRoot>\Config\inference.json`으로 분리했다. custom engine host 설정도 같은 Config root를 사용한다. test bootstrap status는 token·proof·session ID 없이 발급 성공 여부만 Results에 기록한다.
- 실제 harness 실행: `desktop-lifecycle-20261215-213131-34192`. 사전 조건인 기존 `127.0.0.1:11434/api/version` 연결이 거부되어 Desktop/backend는 시작하지 않았다. 운영 Ollama/backend를 시작하거나 종료하지 않았고, 관찰된 테스트 child는 0개이며 cleanup은 통과했다.
- 따라서 동적 port, HTTP health/models, bootstrap session 발급, restart/session revoke E2E는 **미실행**이다. 결과 JSON: `J:\Tests\DesktopLifecycle\desktop-lifecycle-20261215-213131-34192\Results\lifecycle-result.json`.
- 검증: DesktopBootConfig 4 passed, Rust bootstrap 2 passed, Python bootstrap 3 passed, Ruff 통과, rustfmt/cargo check/diff check 통과. pytest cache 권한 경고 1건은 기존 `.pytest_cache` 쓰기 제한이며 테스트 결과에는 영향이 없었다.

## Phase 2.3.2-H 재검증 (2026-12-16 KST)

- Windows PowerShell 5.1에서 `Register-ObjectEvent -Action`이 반환한 `PSEventJob`에는 `.Action` 속성이 없어 cleanup이 실패하고 결과 JSON 기록까지 중단됐다. source identifier와 job 자체를 정리하도록 수정하고 `-SelfTest` 회귀 검증을 추가했다.
- `finally`는 원래 오류와 cleanup 오류를 분리해 JSON에 기록하며, Run ID·stage·line·stack·duration·관리 프로세스를 포함한다. 실제 재실행에서 lifecycle-result.json 생성과 cleanup 통과를 확인했다.
- 두 번째 실제 원인은 PowerShell 5.1 `Set-Content -Encoding utf8`이 test `Config\inference.json`에 BOM을 넣어 Rust JSON parser가 setup을 unconfigured로 판정한 것이다. BOM 없는 UTF-8 작성으로 수정했고 marker에서 `inference_config_loaded`까지 실제 확인했다.
- 이후 backend health는 60/300초 제한 내 준비되지 않았다. marker는 backend child spawn 이전에서 멈췄으며, 운영 Ollama는 유지됐다. test-only boot marker/backend stderr 기록 및 loopback reqwest `no_proxy()`를 추가했으나 전체 lifecycle E2E, session 발급/restart는 아직 미완료다.

## Phase 2.3.2-H Runtime 재사용 (2026-12-16 KST)

- 실제 `.venv\Scripts\python.exe`에서 `openjarvis`, `openjarvis_rust` import와 `.venv\Scripts\jarvis.exe --help`를 확인했다. test profile은 이 검증된 `jarvis.exe serve`를 직접 실행하도록 바꿨고, `uv sync`, 자동 Python/venv 생성, dependency download를 거치지 않는다. production 경로는 기존 uv sync/run 동작을 유지한다.
- test profile은 기존 loopback Ollama가 준비된 경우 새 `ollama serve`를 spawn하지 않는다. test profile runtime 검사 실패는 production runtime으로 fallback하지 않는다.
- 수정 후 cargo check/build는 통과했다. 실제 lifecycle 재실행은 사전 Ollama readiness가 `127.0.0.1:11434` connection refused로 실패하여 Desktop/backend를 시작하지 않았다. Ollama를 임의로 시작하거나 운영 상태를 변경하지 않았다.

## Phase 2.3.2-H Runtime startup 성공 (2026-12-16 KST)

- 실제 uv 오류 위치는 test runtime 선택보다 앞선 무조건적 `resolve_bin("uv")`/존재 검사였다. test profile은 이 검사를 건너뛰고 검증된 `.venv\Scripts\jarvis.exe serve`를 직접 실행하도록 수정했다.
- 신규 lifecycle `desktop-lifecycle-20261216-134102-24048` 성공: 기존 Ollama 재사용, dynamic port 65174 health 200, allowlist 두 모델, bootstrap trusted session, 비인가 approval fail-closed, backend restart 후 새 trusted session, test child cleanup이 모두 통과했다. duration 39.874초, uv sync/model download는 수행하지 않았다.
- production은 기본 8000 호환성을 유지하며 `OPENJARVIS_DESKTOP_BACKEND_PORT`로 opt-in port override를 지원한다. 18080은 실행 시점의 listener 검사에서 비점유였다.

## Phase 2.3.2-I Tool Request 통합 (2026-12-16 KST)

- 관리형 Agent SSE 경로의 `ToolExecutor`에 기존 ApprovalManager, Emergency Stop, Capability Policy 및 서버 소유 ApprovalExecutionRegistry를 연결했다. 확인이 필요한 Tool은 즉시 실행하지 않고 정규화된 `ToolCall`을 서버 메모리에 등록한 뒤 argument-bound pending approval을 만든다.
- trusted UI의 approve API는 브라우저가 제공한 Tool/인자를 받지 않으며, 등록된 continuation만 한 번 실행한다. 재개 직전에 `_approval_id`는 서버가 주입하고 ToolExecutor가 action·canonical argument hash·Emergency Stop·capability를 다시 검사한 뒤 one-shot consume한다.
- `file_write`는 이제 confirmation-required Tool이다. 승인 전 실행·replay·변경된 인자·Emergency Stop은 모두 side effect 없이 차단된다. approval 요청·소비·결정/실행 결과는 인자 및 내용 없이 approval ID와 Tool 이름만 AuditLogger에 기록한다.
- `scripts/test-desktop-lifecycle.ps1 -InteractiveApproval`은 격리된 Desktop을 사용자 입력까지 유지한다. 승인 요청 생성·버튼 클릭·Native Dialog 확인은 자동화하지 않으며 사용자 검증 항목으로 남긴다.
- 실제 검증: `tests/security/test_approval_tool_execution.py` 및 `tests/security/test_security_approval_routes.py` 10 passed(격리 SQLite 감사 로그·인자 비저장 포함), Ruff 통과, `cargo fmt --check`, `cargo check --locked --offline`, `cargo build --locked --offline` 통과(Desktop build 2m 11s), frontend production build 통과. 실제 GUI 클릭 E2E는 아직 사용자 직접 검증 대기다.
## Phase 2.3.2-I Chat-to-Tool 실행 경로 보완 (2026-12-16 KST)

- 실제 GUI E2E 실패를 추적한 결과, 기본 Chat은 `POST /v1/chat/completions` → 관리형 Agent 경로를 사용했지만, 기본 tool 목록에 `file_write`가 없었고 일반 Agent executor에 승인 continuation이 주입되지 않았다. `trivial`은 실행 성공 상태가 아닌 complexity 라우팅 등급이다.
- 기본 관리형 Agent에 `file_write`를 등록하고, 실제 승인 필요 tool call은 server-owned, argument-bound one-shot continuation으로만 재개되게 연결했다. production의 capability default-deny는 유지되며, lifecycle test profile에서만 격리 Workspace의 `file_write` 권한을 명시적으로 부여한다.
- 승인 대기 결과는 두 번째 모델 호출을 하지 않고 서버 작성 메시지로 종료한다. `execution_status` SSE 이벤트와 response `execution` 필드로 `pending_approval` 등을 전달하며, UI가 LLM 문장을 실행 증거로 취급하지 않도록 했다.
- Qwen3.5:9b에 실제 Ollama `/api/chat` tool schema를 제공한 결과, `file_write(path="approval-test.txt", content="OpenJarvis approval E2E success")` tool call을 반환했다. 이 검증은 tool을 실행하지 않았고 외부 API를 호출하지 않았다.
- 검증: 격리 `J:\Tests\Pytest\chat-tool-status-6b72c581ae044bb498c91505fedf57f9`에서 127 passed, 8 skipped; Ruff 및 `git diff --check` 통과; frontend production build 통과. 이미 실행 중인 Desktop(PID 38776)/backend(PID 42424)는 이전 코드 인스턴스일 수 있으므로 종료 후 새 interactive harness로 GUI 사용자 클릭 E2E를 다시 검증해야 한다. 자동 클릭은 수행하지 않았다.
## Phase 2.3.2-I Pending Approval Synchronization Fix (2026-12-16 KST)

- Chat의 `pending_approval`은 승인 요청이 App의 권위 있는 `ApprovalManager`에 살아 있고, 같은 App의 `ApprovalExecutionRegistry`에 immutable continuation이 존재할 때만 반환되도록 강화했다. 등록/가시성/continuation 확인이 실패하면 요청을 취소하고 명확한 오류를 반환한다.
- 새 통합 회귀는 단일 FastAPI App에서 Chat tool call → `pending_approval` response → trusted-session approval list의 동일 approval ID → approve → one-shot ToolExecutor 파일 생성까지 검증한다. 결과는 격리 `J:\Tests\Pytest\approval-sync-final-2b1b1dc56a6d4e2392dbd0a1922c7262`에서 102 passed였다.
- Approval Window는 초기 조회 외에도 focus/visibility 즉시 갱신과 2초 제한 polling으로 이미 열린 창의 신규 요청을 갱신한다. 목록 조회 오류는 빈 목록과 별도로 표시하며 token/CSRF/proof는 React에 노출하지 않는다.
- Harness 중복 실행 방지를 추가했다. 실제 결함은 PowerShell의 `$pid`가 대소문자 비구분 내장 읽기 전용 `$PID`와 충돌하고 예외가 catch되어 활성 backend를 놓친 것이었다. `$serverProcessId`로 수정했으며, 활성 `desktop-lifecycle-20261216-204413-48612` backend PID 25888/port 63060이 있을 때 새 Desktop을 시작하지 않고 차단하는 것을 확인했다. 결과: `J:\Tests\DesktopLifecycle\desktop-lifecycle-20261216-211217-52272\Results\lifecycle-result.json`.
- frontend production build, PowerShell parser, Ruff, `git diff --check`를 통과했다. 활성 Desktop은 사용자 소유로 판단하여 종료하지 않았다. 따라서 새 코드의 실제 Desktop GUI 사용자 클릭 E2E는 해당 인스턴스를 정상 종료한 뒤 새 Harness에서 재검증 대기다.

## Phase 2.3.2-I 승인 목록 동기화 재검증 (2026-12-21 KST)

- CLI가 발급한 Desktop 세션과 승인 관리자를 같은 `SecurityContext`로 FastAPI에 전달한다. 기본 Chat과 관리형 Agent가 이 관리자를 사용하며, 승인 목록은 실행 재개 정보가 등록된 뒤 요청을 공개한다. 승인 ID는 서버 내부 실행 인자와 분리한다. 만료된 실행 정보를 청소하고, 비상 정지에서 대기 중인 요청과 실행 재개 정보를 폐기한다.
- 격리 Desktop 프로필에서 Chat과 승인 창이 Rust가 제공한 동일 포트를 사용한다. 기존 UI에서 조회 실패와 빈 목록을 동시에 표시하던 문제를 수정했다. 새 목록을 폴링하고, 승인 창과 Chat 도구 로그에서 같은 요청 ID를 대조할 수 있다. 과거 GUI 실행이 실제로 어떤 포트를 조회했는지는 확인되지 않았다.
- 실제 루프백 Uvicorn(포트 50700) 테스트에서 인퍼런스 응답만 대체했다. Chat SSE가 종료된 뒤 인증된 목록에 같은 ID가 있었고, 실제 `file_write`로 승인 후 파일이 한 번 기록됐다. 승인 전 미생성, 비인가 목록 HTTP 403, 재승인 HTTP 409를 확인했다. Python 회귀 123건과 관리형 Agent 스트리밍 회귀 13건, 프런트엔드 SSE 회귀 1건이 통과했다.
- Ruff, TypeScript, PowerShell 구문 및 정리 자체 테스트, 프런트엔드 `build:tauri`, Rustfmt와 locked offline Cargo 빌드가 통과했다. 새 Desktop 실행 파일은 `frontend/src-tauri/target/debug/openjarvis-desktop.exe`에 있다.
- 실제 Desktop Harness는 Ollama `127.0.0.1:11434` 연결 거부로 사전 검사에서 종료됐다. 시작한 Desktop·Backend 프로세스는 0개다. 결과는 `J:\Tests\DesktopLifecycle\desktop-lifecycle-20261221-170317-29248\Results\lifecycle-result.json`에 있다. Native Confirmation을 포함한 GUI 검증은 Ollama가 준비된 뒤 진행한다.

### 실제 Desktop Backend 확인

- 이후 사용자가 시작한 격리 실행 `desktop-lifecycle-20261221-172726-40180`에서 Ollama 0.40.21, Backend 포트 56162, Trusted Session 발급, health 200, 비인증 승인 목록 403을 확인했다.
- 같은 Desktop Backend에 실제 Qwen Chat SSE를 보내 `pending_approval`과 스트림 종료를 확인했다. 승인 ID `c0371195965844088b0e9355d9d4377c`는 격리 감사 DB의 `approval_requested` 기록과 일치하며 승인 전 `Workspace\approval-sync-live-94e57bbf.txt`는 없었다. 첫 요청은 모델 로드 중 읽기 제한에 걸렸으며 모델 로드 후 재시도가 성공했다.
- 실제 승인 창의 ID 표시와 Native Confirmation은 사용자의 화면 확인을 요청했다.

### Desktop 재시작 및 Named Pipe 검증 (2026-12-21 KST)

- Rust의 연결 대기는 proof 전송 직후 시작했지만 Python은 런처와 CLI 초기화 후 연결을 시도했다. 양쪽의 기존 5초 연결 제한과 단일 `WaitNamedPipe` 호출을 교체했다. Rust의 연결·세션 대기는 각각 30초, proof 프레임은 5초다. Python은 부모가 만들어 둔 파이프에 직접 연결하고 busy 상태만 최대 30초 재시도한다. PID, proof 검증과 승인 차단을 유지했다.
- Harness는 실제 프로세스 핸들을 추적하고 첫 Desktop 및 소유 Backend 종료와 포트 재바인딩을 확인한 뒤 재시작한다. `/health` 전후 리스너 PID를 해당 Desktop의 프로세스 계보 및 `server.json`과 대조한다. 새 Desktop PID가 찍힌 bootstrap 기록의 시각과 인증 결과를 따로 검사한다.
- `J:\Tests\DesktopLifecycle\desktop-lifecycle-20261221-230203-2488\Results\lifecycle-result.json`에서 `success=true`를 확인했다. 포트 62497의 첫 Desktop/Backend PID는 36012/3888, 재시작 PID는 13956/26140이었다. 두 세대 모두 인증됐고 재시작 기록은 14,251ms 늦었다. 종료 후 관리 PID 22개 모두 사라졌고 포트 리스너는 0개였다.
- Python 21건, 실제 Windows Named Pipe Rust 2건, PowerShell 자체 테스트, Ruff, Rustfmt와 offline Cargo build가 통과했다. 테스트 전후 Ollama PID 33080과 설치 모델 2개의 인벤토리 해시가 일치했다. GUI 승인 및 Native Confirmation은 이번 자동 Harness의 검증 범위 밖에 있다.

### Desktop 승인 창 진입 및 번들 캐시 수정 (2026-12-22 KST)

- 메인 화면과 초기화 화면에 별도 Security approvals 버튼을 추가했다. Chat SSE의 pending_approval에도 같은 Rust 창 열기 IPC를 호출한다. Proactive 승인 종 버튼은 별도 목록을 열며, 보안 승인 창은 Native Confirmation 및 기존 Rust IPC를 유지한다.
- 실패 당시 바이너리가 최신 번들 index-CAJjohqH.js를 포함했지만 실제 WebView는 캐시된 index-RtT3YUuV.js를 로드했다. Desktop 빌드의 PWA 등록을 제거하고, 기존 내장 앱 origin에서 이전 sw.js 등록만 해제한다. Harness는 새 WEBVIEW2_USER_DATA_FOLDER를 사용한다.
- 격리 실행 desktop-lifecycle-20261222-155013-13704에서 메인 화면의 실제 버튼을 시험용으로 실행했다. approval WebView가 표시되고 목록 IPC를 호출했다. Ollama 미기동 상태라 인증 목록 조회는 실패했으며 pending_count=null로 빈 목록과 구분됐다. 관리 프로세스는 모두 종료됐다.
- 프런트엔드 회귀 39건, 승인 API 회귀 10건, Desktop 프런트엔드 빌드, offline Cargo check/build, PowerShell 자체 테스트를 통과했다. 실제 사용자 승인 및 파일 생성은 검증하지 않았다.

### Desktop 승인 세션 만료 및 재연결 (2026-12-22 KST)

- 기존 세션은 발급 900초 뒤 만료됐고 Rust는 Backend를 다시 시작할 때까지 발급값을 보관했다. 격리 Desktop PID 38096의 Backend PID 26848은 bootstrap 이후 900초가 지난 뒤에도 포트 60427에서 `/health=200`이었다. 당시 요청의 서버 인증 사유는 보존되지 않아 동일한 만료 403을 2초 TTL API 회귀로 재현했다.
- 서버가 자격 증명을 확인한 만료 요청에만 HTTP 403과 만료 코드를 반환한다. 승인 전용 창에서 재연결하면 Rust가 기존 Desktop 소유 Named Pipe에서만 세션을 교체한다. Python은 Windows가 보고한 파이프 서버가 실행 조상인지 확인하고 교체 또는 연결 종료 시 이전 세션을 폐기한다. 승인 판단은 재시도하지 않는다.
- Python 보안 회귀 42건(Chat 승인 분기 7건 포함), 실제 Windows Named Pipe Rust 3건, 프런트엔드 IPC 테스트 5건, TypeScript·Tauri 프런트엔드 빌드, Ruff, Rustfmt, Windows x64 offline Cargo check/build, PowerShell 자체 테스트를 통과했다. 격리 API의 거절·취소에서는 ToolExecutor 재호출과 파일 생성이 각각 0건이었다.
- Windows 격리 Desktop에서 `-VerifyApprovalSessionExpiry`가 통과했다. 20초 TTL 후 승인 창의 만료 상태가 재연결 버튼을 표시했고, Desktop PID 43400과 Backend PID 42404를 유지한 채 포트 62083에서 목록이 복구됐다. 재시작 후 새 Desktop/Backend PID는 24760/26908이었으며 인증 목록이 다시 로드됐다. 테스트 잔존 PID는 0개, 포트 해제와 비인증 HTTP 403을 확인했다. 기존 Ollama PID 35052는 유지됐다.
- 결과는 `J:\Tests\DesktopLifecycle\desktop-lifecycle-20261222-210900-41080\Results\lifecycle-result.json`에 있다. 이 Windows 실행에서 사용자 승인·거절·취소는 수행하지 않았다.

### Phase 2.3.3 첫 구현 | News/RSS HTTP egress (2026-12-27 KST)

| 파일 및 HTTP 호출자 | 목적지 | 중앙 정책 적용 상태 |
|---|---|---|
| `connectors/news_rss.py`의 `NewsRSSConnector.configure/sync`, `_fetch_feed`, `_request_feed` | 설정된 RSS/Atom 호스트, 리디렉션 대상 | 기존 DNS 고정 전송에 `OutboundNetworkPolicy.validate` 연결. 설정과 매 HTTP 연결 전에 검사 |
| `connectors/hackernews.py`의 top stories/item, `weather.py`의 날씨 조회 | Hacker News Firebase, OpenWeather | 직접 HTTPX |
| `connectors/gmail.py`, `gdrive.py`, `gcalendar.py`, `gcontacts.py`, `google_tasks.py`의 API 헬퍼 | Google Gmail, Drive, Calendar, People, Tasks API | 직접 HTTPX. 401 갱신 경로도 별도 |
| `connectors/dropbox.py`, `notion.py`, `slack_connector.py`, `granola.py`, `github_notifications.py`, `oura.py`, `strava.py`, `spotify.py`의 API 헬퍼 | Dropbox API·콘텐츠, Notion, Slack, Granola, GitHub, Oura, Strava, Spotify | 직접 HTTPX |
| `connectors/oauth.py`의 `_exchange_token`, `exchange_google_token`, `refresh_google_token`, `google_auth.py`와 `strava.py`의 갱신 | Google OAuth, Spotify Accounts, Strava 토큰 엔드포인트 | 직접 HTTPX. CLI와 Connector REST callback이 공유하는 교환 함수 포함 |
| `server/connectors_router.py`의 `oauth_start`와 `connectors/oauth.py`의 브라우저 흐름 | Google, Spotify, Strava 사용자 동의 페이지 | 브라우저 탐색. 서버 쪽 토큰 POST와 별개의 경계 |
| `tools/web_search.py`의 `_fetch_url` | 입력 URL과 리디렉션 대상 | 기존 SSRF 검사와 수동 리디렉션. 중앙 브로커 미연결 |
| `tools/web_search.py`의 You.com·Serply·Firecrawl 검색/추출과 Tavily·DDGS 호출 | 제공자 API, 설정 가능한 Firecrawl 호스트, DDGS 제공자 | 직접 HTTPX 또는 SDK. 중앙 브로커 미연결 |
| `connectors/embeddings.py`의 `OllamaEmbedder` probe·embedding | 기존 Ollama 설정 호스트 | 직접 Requests. 이번 RSS 전송 범위에서 제외 |
| `mcp/loader.py`·`mcp/transport.py`, `server/agent_manager_routes.py`의 동적 MCP 탐색 | 구성된 MCP HTTP 서버 | CLI serve는 `mcp:connect` 사전 판정과 외부 기본 거부를 전달. 서버 동적 탐색은 정책을 주입하지 않음 |

- 서버 Connector 라우터는 현재 앱의 정책을 RSS 인스턴스에 주입한다. 독립 동기화에서는 현재 프로세스의 보안 설정과 감사 DB를 사용한다. `network_allowlist`를 설정하면 최초·리디렉션 호스트에 적용한다. 목록이 비어 있으면 해당 피드의 등록 호스트만 따라간다. 검증된 IP로 직접 연결하고 HTTPS의 Host·TLS SNI는 원래 호스트를 유지한다.
- 모의 DNS·전송과 격리 SQLite에서 허용 RSS 파싱, 리디렉션 차단, 프록시 환경변수 무시, 사설 IP가 포함된 DNS 차단, URL 자격 증명 차단, 목록 밖 호스트의 DNS 전 거부를 확인했다. `outbound_network_decision`은 호출 경로, capability, 판정, 사유만 저장한다. 테스트 키 및 응답 본문의 미기록과 감사 체인 검증도 통과했다.
- 최종 확대 회귀 159 통과, 실패·Skip 0. 별도 RSS REST 회귀 2 통과, 실패·Skip 0, 선택 제외 22. 앞선 Connector API·OAuth·Web Search 회귀는 26 통과, 선택 제외 125였다. 변경 Python 파일 Ruff와 `git diff --check` 통과.
- MCP 로더의 토큰 전달, 토큰 미설정, 상대 설정 파일 세 테스트를 개별 재현했다. 세 traceback은 `assert_called_once_with`에서 종료됐고 기존 URL·토큰에 `network_policy=None`, `allow_external=False`가 추가로 전달되는 것이 원인이었다. mock은 전체 계약을 확인하고, 추가 회귀는 서버 설정이 호출자의 기본 거부를 덮어쓰지 못하는 것을 확인한다. CLI serve는 앱 정책과 `allow_external=False`를 함께 주입한다.
- RSS 등록·동기화의 격리 회귀에서 두 경로 모두 `web:read`, 피드 호스트, `allow_external=True`를 브로커에 전달하고 허용 판정을 기록했다. 등록 시 HTTP 요청은 발생하지 않는다. 이 플래그는 등록된 설정을 근거로 하며, Connector REST는 별도의 `CapabilityPolicy.check` 또는 `ApprovalManager` 검사를 호출하지 않는다. 일반 REST API 키 인증은 키를 설정했을 때 적용된다. 사용자·호스트에 바인딩된 별도 승인은 후속 작업이다.

### Phase 2.3.3 News/RSS 권한 경계 (2026-12-27 KST)

- RSS 등록과 수동 동기화의 REST 호출은 승인 요청을 등록한다. 등록과 실제 수동 실행은 기존 Trusted UI 세션의 사용자 ID로 대상 호스트별 `WEB_READ`를 재검사하고, 피드 전체 URL·호스트·행동에 바인딩된 승인을 한 번 소비한 뒤 진행한다. 피드 편집 화면은 승인 ID를 표시하고 기존 Security approvals 창을 연다. 승인 창에 제공하는 대상은 출처(origin)이며, 경로와 쿼리는 서버에서 전체 URL의 일부로 바인딩한다.
- 예약 동기화는 피드 등록에서 시간당 동기화 옵션을 선택해 별도 범위로 승인한다. `rss:scheduler`와 승인 사용자 모두 대상 호스트에 대한 `WEB_READ`가 필요하다. 24시간 동안 현재 Backend 메모리에만 유효하며, URL·설정 변경, 연결 해제, Emergency Stop, Backend 재시작 시 이전 승인으로 연결할 수 없다. 저장된 구형 피드는 보존되며, 저장 상태만으로 자동 동기화가 시작되지 않는다. 해당 피드를 수동으로 읽으려면 별도로 한 번 승인하고, 자동 동기화를 쓰려면 예약 옵션으로 재등록·승인한다.
- HTTP 연결 전 승인, 설정 세대와 권한을 확인하고, DNS 결과를 고정한 뒤 연결 직전에 다시 검사한다. 리디렉션의 대상은 따라가지 않으므로 최종 URL을 등록하고 승인해야 한다. 사설 DNS, URL 자격 증명, 허용 목록 밖 호스트와 프록시 경유를 차단한다. RSS 감사 기록에는 판정과 사유, 호출 종류만 유지하며 토큰·URL 쿼리·본문은 저장하지 않는다.
- 격리 회귀 100 통과, 실패·Skip 0. 실제 FastAPI 승인 API, 수동 및 예약 worker, 승인 만료·거절·URL 변경·권한 거부, RSS·Atom 파싱, DNS·프록시·리디렉션과 감사를 검증했다. RSS 전송은 모의 응답을 사용했다. Ruff, `git diff --check`, TypeScript 및 Tauri 프런트엔드 프로덕션 빌드도 통과했다.
- 중앙 정책 적용을 기다리는 직접 호출은 OAuth 토큰 교환·갱신, Google·Slack 등 서비스별 Connector API, Web Search의 직접 URL 읽기·제공자 SDK, 서버 동적 MCP HTTP 탐색 및 Connector 임베딩의 직접 Ollama 호출이다. 앞선 호출 조사 표를 참조한다.

### Phase 2.3.3 OAuth 전송 선행 작업 (2026-12-27 KST)

- 원격 `feat/personal-jarvis` 커밋 `3a84dfe6`을 별도 Linux 작업 공간에 복제해 중앙 정책 `request()`의 DNS 검증 후 재조회 위험을 수정했다. 검증된 공개 IP로 직접 연결하며 HTTPS의 원래 호스트로 SNI와 인증서 검증을 유지한다. 외부 목적지는 명시된 allowlist 또는 등록 호스트가 없으면 연결 전에 거부한다. OAuth 자격 증명 POST가 리디렉션될 경우 본문과 인증 헤더를 재전송하지 않고 거부한다.
- 격리된 표준 라이브러리 단위 테스트 5건, Python compileall, `git diff --check`가 통과했다. 이 환경에는 pytest와 Ruff가 설치되지 않아 해당 검증은 미실행이다. 운영 Ollama, 모델, DB, GUI 및 실제 외부 OAuth 서비스에는 접근하지 않았다.
- 이번 변경은 중앙 전송 계층의 준비 단계다. `oauth.py`, `google_auth.py`, `strava.py` 및 REST callback의 기존 직접 `httpx` 호출은 아직 이관되지 않았다. 전송 계층만으로 사용자 승인이나 Connector capability를 충족한 것으로 간주하지 않는다.
- 사용자의 Windows 작업 트리에서 해당 패치 적용 후 pytest 5건 및 Ruff가 통과했다. pytest 캐시 쓰기 권한 경고 1건은 남았다.

### Phase 2.3.3 OAuth REST callback 첫 경로 (2026-12-27 KST)

- 보안 정책이 연결된 FastAPI의 OAuth start/callback은 5분짜리 일회성 state를 검증한다. callback에서는 토큰 교환 전에 서버 측 continuation과 `oauth_exchange` 요청을 등록하고 202 승인 안내를 반환한다. 신뢰된 Desktop 승인, 사용자별 `connector:oauth` 호스트 권한, Emergency Stop, 인자 해시 소비 후 고정된 공급자 토큰 URL에만 중앙 전송을 이용한다. TLS 호스트 검증·IP 고정·리디렉션 차단은 전송 계층에 맡긴다. `external:api`의 Local-Only 차단은 유지한다.
- Linux 격리 unittest에서 정책 전송 5건과 승인 callback 2건이 통과했다. FastAPI/TestClient deprecation 경고가 있으며, pytest·Ruff 및 실제 Windows/Desktop OAuth는 이번 코드에 대해 미실행이다. 운영 자격 증명·서비스는 사용하지 않았다.
- Google 자동 갱신, Strava 토큰 갱신, 수동 CLI OAuth 흐름 및 서비스별 Connector API는 아직 직접 HTTP를 사용한다. 보안 정책을 주입하지 않은 기존 임베디드 API 경로는 기존 호출 계약을 유지한다. 승인 UI에서 실제 OAuth 연결 완료 경험과 실패 메시지 정리는 후속 작업이다.

### Phase 2.3.3 Gmail 토큰 갱신 첫 경로 (2026-12-27 KST)

- 보안 정책이 주입된 Connector REST에서 Google OAuth 교환이 승인되면 해당 사용자·공급자 토큰 엔드포인트·클라이언트 ID·refresh token 해시에 묶인 메모리 전용 갱신 권한을 최대 24시간 발급한다. Gmail 인스턴스는 401 후 갱신 시 이 권한, 사용자 capability 및 Emergency Stop을 다시 확인한 뒤 `OutboundNetworkPolicy.request()`로 요청한다. 갱신 토큰이 교체되면 기존 만료 시각을 연장하지 않고 해시만 회전한다. 연결 해제·비상 정지·Backend 재시작 시 권한이 사라진다.
- 격리 unittest는 갱신 권한 부재, 계정 변경, capability 거부, 비상 정지, 재시작 시 요청 0건과 정상 승인/회전을 확인했다. 실제 공급자 요청과 Windows Desktop OAuth/Gmail 자동 갱신은 미검증이다. `google_auth.py` 공용 갱신 경로와 Strava는 여전히 직접 HTTP이므로 해당 Connector API의 전체 보호를 뜻하지 않는다.
- 사용자의 Windows 작업 트리에 Gmail 갱신 패치를 적용해 대상 pytest 44건, Ruff와 `git diff --check`가 통과했다. FastAPI/Starlette deprecated API 경고 21건은 남았다.

### Phase 2.3.3 Google 공용 갱신 경로 (2026-12-27 KST)

- 정책 주입된 FastAPI Connector 인스턴스의 Drive·Calendar·Contacts·Tasks는 Gmail과 같은 OAuth 계정의 메모리 갱신 권한을 `call_with_refresh`에 전달한다. 401 이후 토큰 POST는 `refresh_google_token`의 기존 메모리 권한·호스트별 capability·Emergency Stop 검사와 중앙 전송을 사용한다. 보안 런타임 인자는 데이터 API 함수에 전달하지 않는다.
- 격리 표준 라이브러리 회귀는 공용 401 재시도에서 정상 토큰 교환 1회와 승인 부재 시 네트워크 요청 0건을 검증했다. Windows 대상 pytest·Ruff, 외부 Google 호출과 GUI 연결은 이번 변경에 대해 미실행이다. 데이터 API의 직접 GET/POST는 다음 이관 범위다.
- 사용자의 Windows 작업 트리에서 공용 Google 갱신 경로 회귀 29건 및 Ruff가 통과했다.

### Phase 2.3.3 Google Tasks 데이터 조회 첫 경로 (2026-12-27 KST)

- 정책 주입된 Google Tasks REST 동기화는 승인 대기 ID를 반환하며, 사용자별 `web:read` 호스트 권한과 계정 지문·승인 만료·Emergency Stop을 검사한 후에만 background sync를 시작한다. 기존 connect 자동 동기화는 이 경로에서 멈춰 승인 없는 요청을 방지한다. worker는 페이지마다 승인 조건을 다시 검사하며 데이터 GET은 중앙 정책의 공개 DNS/IP 고정·프록시 비사용·리디렉션 거부를 적용한다. 목록 ID는 URL 경로로 인코딩한다.
- 격리 unittest에서 동기화 API의 승인 대기, 승인 전/취소/권한 거부/비상 정지/계정 변경 시 요청 전 차단, 정상 목록 2회 조회 및 쿼리 인코딩을 검증했다. 실제 Google 서비스와 Windows GUI는 미검증이다. Drive·Calendar·Contacts·Gmail 등 다른 서비스 데이터 API는 아직 직접 HTTP 호출을 사용한다.
- Windows 대상 테스트에서 기존 `params` 키워드 전달 계약을 복구한 뒤 20건이 통과했다. Ruff와 `git diff --check`도 통과했다.

### Phase 2.3.3 Google Drive 데이터 조회 첫 경로 (2026-12-27 KST)

- 보안 정책을 주입한 REST의 Drive 동기화는 기존 자동 시작을 멈추고 승인 대기 ID를 반환한다. 승인 사용자의 `web:read` 권한(`www.googleapis.com`), 계정 지문, 만료 및 Emergency Stop을 승인 소비 전과 데이터 조회마다 재검사한다. 목록·문서 export GET은 고정된 Google 호스트에 중앙 정책 전송을 사용하며 파일 ID는 URL 경로로 인코딩한다.
- export 단계의 `PolicyDenied`를 메타데이터 대체 문서로 숨기지 않도록 변경했다. 정책 없이 직접 생성한 Connector의 기존 동기화 API 계약은 유지한다. 격리 구문 검사·패치 적용 검사·`git diff --check`를 수행했으며 Windows 대상 pytest·Ruff와 실제 Google 서비스 연결은 아직 미검증이다.
- Calendar·Contacts·Gmail의 데이터 API, Web Search, 기타 Connector/MCP 경로는 직접 HTTP가 남아 있다.
- Windows Drive 대상 회귀 15건, Ruff 및 `git diff --check`가 통과했다. 경고 3건은 TestClient/FastAPI의 deprecated API이다.

### Phase 2.3.3 Google Calendar 데이터 조회 첫 경로 (2026-12-28 KST)

- 정책 주입된 REST에서 Calendar 연결 직후 자동 sync를 멈추고, 수동 sync의 서버 측 continuation을 등록한 뒤 승인 대기 ID를 반환한다. 승인 사용자 `web:read`(`www.googleapis.com`)·계정 지문·만료·Emergency Stop을 동기화 시작 전과 각 페이지 조회 전 확인한다. Calendar 목록·이벤트 조회는 중앙 정책의 DNS/IP 검증 및 프록시 미사용 전송을 거치며 calendar ID를 경로 인코딩한다.
- 초대 수락·거절의 기존 직접 PATCH는 보안 정책이 주입된 인스턴스에서 승인 경로가 마련되기 전까지 요청 전에 차단한다. 정책 없는 기존 임베디드 API 계약은 유지한다. 실제 Google API나 운영 데이터는 호출하지 않았다. Windows pytest·Ruff는 아직 미실행이고 구문 검사·패치 적용 검사·`git diff --check`만 확인했다.
- Calendar 초대 변경 전용 승인, Contacts/Gmail 데이터 API, Web Search와 다른 Connector/MCP의 직접 HTTP 호출은 남아 있다.
- Windows 대상 Calendar 회귀 15건, Ruff 및 `git diff --check`가 통과했다. 실제 초대 변경은 수행하지 않았다.

### Phase 2.3.3 Calendar 초대 변경 승인 경로 (2026-12-28 KST)

- 정책 주입된 REST의 `POST /v1/connectors/gcalendar/events/respond`는 accept/decline, calendar ID, event ID, 계정 지문을 서버 측 continuation과 5분 승인에 묶는다. Trusted Desktop 승인 사용자가 `web:read`와 `web:write`를 모두 가진 경우에만 승인 후 이벤트를 읽고 `self` 참석자 1명과 ETag를 확인해 If-Match PATCH를 수행한다. GET/PATCH는 중앙 정책의 공개 IP 고정, proxy 우회 및 리디렉션 거부를 적용한다.
- 기존 ProactiveAgent의 별도 승인 저장소는 Desktop trusted session 권한이 아니므로 그 경로의 Calendar accept/decline 실행은 실패 상태로 반환한다. 정책 없는 Connector의 직접 메서드는 기존 계약을 유지하므로 그 독립 실행 경로의 정책 통합은 아직 완료되지 않았다. `OutboundNetworkPolicy.request`에 `web:write`와 JSON body 전송을 추가했고 감사 기록에는 본문·토큰을 포함하지 않는다.
- 실제 Google 계정·운영 서비스는 호출하지 않았다. 이번 변경은 Linux 구문/patch/diff 검사만 수행했으며 Windows pytest·Ruff, 실제 Desktop 승인 UX는 미검증이다. Contacts/Gmail 등의 직접 HTTP 호출은 남아 있다.
- Windows에서 Calendar 초대 변경 및 관련 대상 회귀 33건, Ruff와 `git diff --check`가 통과했다. 실제 Desktop에서 Google 초대를 변경한 E2E는 여전히 미검증이다.

### Phase 2.3.3 Google Contacts 데이터 조회 (2026-12-28 KST)

- 정책 주입된 REST의 Contacts 연결 직후 자동 동기화를 멈추고 수동 sync를 trusted UI 일회성 승인에 묶는다. 승인 사용자에게 `people.googleapis.com`의 `web:read` 권한이 있어야 하며 계정 지문·승인 만료·Emergency Stop을 시작 전과 각 페이지에서 재검사한다. People API GET은 중앙 정책의 DNS/IP 검증, IP 고정, proxy 비사용, redirect 거부를 적용한다.
- 정책이 없는 임베디드 Connector의 기존 직접 호출 계약은 유지한다. 실제 Google 계정·운영 데이터는 호출하지 않았다. 이번 수정은 구문/patch/diff 검사까지만 수행했고 Windows pytest·Ruff는 아직 미검증이다. Gmail 데이터 API와 Web Search/MCP 등 직접 HTTP 호출은 남아 있다.
- Windows Contacts 대상 회귀 14건, Ruff 및 `git diff --check`가 통과했다. 실제 Google 계정 조회는 미검증이다.

### Phase 2.3.3 Gmail 데이터 조회 (2026-12-28 KST)

- 정책 주입된 REST의 Gmail 연결 직후 자동 sync를 멈추고 수동 동기화를 Trusted Desktop의 일회성 승인으로 등록한다. 승인 사용자 `web:read`(`gmail.googleapis.com`)·계정 지문·만료·Emergency Stop을 최초 조회, 각 메시지 조회 및 quota 재시도 직전에 확인한다. GET은 중앙 정책의 공개 IP 고정·proxy 비사용·리디렉션 거부를 적용한다.
- 보관·휴지통 POST는 이번 읽기 승인에 포함되지 않는다. 정책 주입된 Gmail 인스턴스의 직접 메서드와 별도 ProactiveAgent 텍스트 승인 실행을 차단한다. 정책 없는 임베디드 Connector의 기존 호출 계약은 유지한다. 실제 Google 계정·운영 메일은 호출하지 않았다. Windows 대상 pytest·Ruff는 미검증이며 구문/패치/diff 검사를 먼저 수행했다.
- Gmail 보관·삭제의 별도 승인/`web:write` 경로와 Web Search·MCP·기타 Connector의 직접 HTTP는 후속 범위다.
- Windows Gmail 조회 회귀 43건, Ruff와 `git diff --check`가 통과했다. 실제 Google 계정 조회는 미검증이다.

### Phase 2.3.3 Gmail 보관·휴지통 승인 (2026-12-28 KST)

- 정책 주입된 REST의 `POST /v1/connectors/gmail/messages/action`은 `archive` 또는 `trash`, 메시지 ID 및 계정 지문을 서버 측 일회성 continuation에 묶는다. Trusted Desktop 승인 사용자의 `web:write`(`gmail.googleapis.com`)·계정·만료·Emergency Stop을 소비 전과 전송 직전에 다시 확인한다. 보관은 `INBOX` 라벨 제거 JSON POST, 휴지통은 메시지별 trash POST로 고정하고 중앙 정책의 DNS/IP 고정·proxy 비사용·리디렉션 거부를 적용한다.
- ProactiveAgent의 별도 텍스트 승인은 Gmail 변경을 수행하지 않으며, 정책 주입된 직접 메서드도 이전처럼 차단한다. 비보안 임베디드 Connector 직접 호출의 기존 계약은 보존한다. 운영 메일·실제 Google 계정은 호출하지 않았다. 이번 변경은 구문/patch/diff 검사까지만 수행했고 Windows 대상 회귀·Ruff는 아직 미검증이다.
- Web Search, MCP 동적 탐색, 기타 Connector HTTP, 실제 Gmail 사용자 승인 E2E가 후속 범위다.

### Phase 2.3.3 Web Search 호출 경계 조사 (2026-12-28 KST)

| 호출자 | 목적지 | 현재 정책 |
|---|---|---|
| `WebSearchTool._fetch_url` | 사용자 URL 및 최대 5회 리디렉션 | `check_ssrf` 후 `httpx.Client.get`; 중앙 정책/IP 고정 없음 |
| `_youcom_search`, `_youcom_extract` | `api.you.com` 검색·URL 추출 | `httpx.get/post` 직접 호출. 추출은 원본 URL을 공급자에게 전달 |
| `_serply_search` | `api.serply.io` | `httpx.get` 직접 호출 |
| `_firecrawl_search`, `_firecrawl_extract` | 기본 API 또는 `FIRECRAWL_API_URL` | `httpx.post` 직접 호출. 추출은 원본 URL을 공급자에게 전달 |
| `_tavily_search`, `_duckduckgo_search` | 공급자 SDK가 선택하는 목적지 | SDK 내부 전송. 중앙 정책 미연결 |

- `jarvis serve`는 `web_search`를 기본 도구로 생성하지만 `SecurityContext.network_policy`를 주입하지 않는다. 기존 `network:fetch` capability 확인만으로 HTTP 목적지별 승인이나 IP 고정이 이루어지지 않는다. 실패한 검색 제공자는 DuckDuckGo SDK로 fallback할 수 있으므로 첫 제공자만 브로커로 변경해도 우회가 남는다.
- URL 읽기는 엔진에 따라 You.com/Firecrawl 추출 API로 원본 URL을 먼저 보내고, 실패하면 로컬 fetch로 fallback한다. 따라서 URL 목적지와 추출 공급자 모두 승인 범위에 포함해야 한다. 현재 일반 검색·URL 읽기의 안전한 일회성 continuation이 없으므로 이번 조사에서 승인 없는 정책 플래그를 임의로 `True`로 설정하지 않았다.
- You.com 추출 실패 경고에서 원본 URL을 제거했다. URL 쿼리에 들어간 자격 증명이 로그에 남을 수 있었기 때문이다. 외부 요청·운영 데이터는 사용하지 않았고, 웹 전체 정책 이관은 아직 완료되지 않았다.
- 사용자의 Windows 작업 트리에서 Web Search 대상 회귀 119건, Ruff, `git diff --check`가 통과했다.

### Phase 2.3.3 보호된 You.com 검색 첫 경로 (2026-12-28 KST)

- `jarvis serve`의 보안 컨텍스트를 `web_search` 인스턴스에 전달하고, FastAPI 앱의 동일한 승인 관리자와 일회성 실행 등록소를 연결했다. Chat 도구 호출은 서버 측에서 쿼리와 결과 수를 승인 해시에 묶고 `pending_approval`을 반환한다. 승인 창은 전송할 검색 쿼리와 결과 수를 포함한 대상 URL을 표시한다. Trusted Desktop 승인 뒤 사용자 `internet:search` 권한(`api.you.com`), Emergency Stop과 만료를 확인하고 승인을 소비한다.
- 첫 경로는 You.com 검색 GET만 중앙 `OutboundNetworkPolicy.request()`로 전송한다. 공개 DNS 검증·IP 고정·프록시 비사용·리디렉션 거부와 구조화된 목적지 감사가 적용된다. 보호된 도구의 URL 읽기, You.com/Firecrawl 추출, Tavily·DDGS·Serply·Firecrawl 검색은 승인과 전송 범위가 정의될 때까지 요청 전에 거부한다. 보안 컨텍스트가 없는 기존 독립 `WebSearchTool` 호출 계약은 유지한다.
- 격리 표준 라이브러리 회귀 5건과 구문 검사·`git diff --check`가 통과했다. 이 실행 환경에는 pytest·Ruff가 없어 Windows 회귀는 아직 필요하다. 실제 외부 검색, 승인 창 클릭, 운영 서비스 호출은 수행하지 않았다. 관리자 권한 없는 별도 채널 도구는 승인 등록소가 없어 요청 전에 거부한다.
- 사용자의 Windows 작업 트리에서 대상 pytest 152건이 통과했고 FastAPI/Starlette 폐기 예정 API 경고 77건이 출력됐다. Ruff는 신규 테스트 파일의 `socket`·`unittest` import 순서 1건을 지적했으며, 다음 수정에서 정렬했다. Windows에서 Ruff 재검증은 아직 필요하다. `git diff --check`는 통과했다.
- 사용자가 Ruff `--fix` 후 전체 변경 파일 Ruff와 `git diff --check` 통과를 확인했다. 실제 You.com 외부 요청이나 GUI 승인 클릭은 아직 수행하지 않았다.

### Phase 2.3.3 보호된 직접 URL 읽기 (2026-12-28 KST)

- 보안 프로필의 `web_search`가 URL을 받으면 서버 측 원본 질의·정규화 URL을 일회성 승인 인자에 묶고 정확한 URL을 승인 창에 표시한다. 승인된 Desktop 사용자의 목적지 호스트별 `web:read` 권한, 만료 및 Emergency Stop을 검사한 뒤 중앙 `OutboundNetworkPolicy.request()`를 사용해 검증 공개 IP로 GET한다. 기존 HTML/PDF 텍스트 처리 계약은 공통 함수로 재사용한다.
- 검증되지 않은 리디렉션은 전송 계층이 거부한다. 최종 URL을 읽으려면 새 주소에 대해 별도 승인이 필요하다. 보안 프로필에서는 You.com/Firecrawl 외부 추출 API로 사용자 URL을 전달하지 않고 SDK/기존 HTTPX 직접 fetch로 fallback하지 않는다. URL 자격 증명은 승인 요청 전에 거부한다. 현재 URL 첫 연결·리디렉션 차단·사설 DNS·허용 목록 밖 호스트의 요청 전 차단을 모의 연결로 확인했다.
- 격리 표준 라이브러리 회귀 10건과 구문 검사·`git diff --check`가 통과했다. 이 환경에는 pytest·Ruff가 없어 Windows 회귀는 미실행이다. 실제 외부 URL/운영 서비스와 GUI 승인 클릭은 수행하지 않았다. 제공자별 검색/추출 추가 경로는 별도 과제다.
- 사용자의 Windows 작업 트리에서 대상 pytest 136건, Ruff와 `git diff --check`가 통과했다. 실제 외부 URL 읽기와 GUI 승인은 여전히 미검증이다.

### Phase 2.3.3 보호된 Serply 검색 (2026-12-28 KST)

- Serply 검색은 기존 You.com과 같은 서버 소유 일회성 승인 경계를 사용한다. 쿼리·결과 수·제공자가 승인 해시에 묶이고, 승인 창은 검색어가 포함된 `api.serply.io` 대상 URL과 설정된 두 글자 지역 코드를 표시한다. 승인 Desktop 사용자의 `internet:search`(`api.serply.io`) 권한, 만료, Emergency Stop을 재검사한 뒤 고정 Serply 검색 GET을 중앙 `OutboundNetworkPolicy.request()`에 보낸다.
- 승인 전·취소·키 부재·권한 거부에는 외부 요청이 없다. 모의 공개 DNS의 검증 IP로 직접 전송하므로 프록시 환경변수를 사용하지 않는다. 구조화 감사 기록은 공급자 키, 쿼리, 응답 본문 없이 호출 종류·capability·판정·사유를 기록한다. 실패 시 DuckDuckGo SDK로 fallback하지 않는다. URL 추출과 Tavily·DDGS·Firecrawl은 보호된 실행에서 계속 차단한다.
- 격리 표준 라이브러리 회귀 13건과 구문 검사·`git diff --check`가 통과했다. Windows pytest·Ruff와 실제 공급자/GUI 검증은 아직 미실행이다. 운영 자격 증명이나 실제 외부 API는 사용하지 않았다.
- 사용자의 Windows 작업 트리에서 Serply 대상 pytest 139건, Ruff와 `git diff --check`가 통과했다. 실제 Serply API 및 GUI 승인 클릭은 미검증이다.

### Phase 2.3.3 보호된 Firecrawl 고정 검색 (2026-12-28 KST)

- 기본 `https://api.firecrawl.dev/v2/search`에 API 키가 있을 때만 서버 소유 일회성 검색 승인을 등록한다. 승인 창의 사유에 검색어를 표시하고 POST 목적지를 고정한다. 승인한 Desktop 사용자의 `internet:search`(`api.firecrawl.dev`)·만료·Emergency Stop을 확인한 뒤 중앙 전송으로 JSON POST를 보낸다. 결과 포맷과 credits 메타데이터는 기존 계약을 유지한다.
- 보안 프로필에서는 커스텀/자체 호스팅 Firecrawl URL(기존 Basic Auth URL 포함)과 키 없는 설정을 요청 전에 차단한다. 직접 URL 추출은 활성화하지 않으며 Tavily·DDGS SDK fallback도 사용하지 않는다. 격리 모의 전송에서 공개 IP 고정·프록시 변수 비사용, 감사 기록의 API 키·검색어·본문 미기록을 확인했다.
- 격리 표준 라이브러리 회귀 17건과 구문 검사·`git diff --check`가 통과했다. Windows pytest·Ruff와 실제 Firecrawl 서비스/GUI는 미검증이다. 운영 키·서비스는 호출하지 않았다.
- 사용자의 Windows 작업 트리에서 Firecrawl 대상 pytest 143건, Ruff 및 `git diff --check`가 통과했다. 실제 Firecrawl 외부 호출과 GUI 승인은 미검증이다.

### Phase 2.3.3 NativeOpenHands 자동 URL 읽기 경계 (2026-12-28 KST)

- NativeOpenHands의 암묵적 URL 미리읽기가 새 `WebSearchTool()`을 생성해 보안 컨텍스트에서 직접 HTTP를 호출할 수 있는 경로를 확인했다. 앱이 중앙 네트워크 정책을 agent executor에 전달하고, 미리읽기도 그 정책이 적용된 도구를 사용하도록 바꿨다. 승인 재개 정보가 없는 이 암묵적 작업은 외부 요청 전에 거부한다. 기존 보안 컨텍스트 없는 독립 실행 동작은 보존한다.
- 격리 수동 회귀에서 `network:fetch`가 허용돼도 직접 HTTP와 고정 IP 전송 호출이 모두 0건임을 확인했다. 구문 검사는 통과했다. Windows pytest/Ruff는 아직 미실행이다. Hybrid Agent가 별도 생성하는 검색 도구 경로는 후속 정책 연결 대상이다.
- 사용자의 Windows 작업 트리에서 NativeOpenHands·Web Search 대상 50건, Ruff 및 `git diff --check`가 통과했다.

### Phase 2.3.3 Hybrid Tavily 도구 경계 (2026-12-28 KST)

- Hybrid Agent의 표준 `run()` 안에서 생성하는 `WebSearchTool`에 보호 프로필을 적용했다. `network:fetch` 권한을 가진 실행에서도 승인 브리지가 없는 암묵적 Tavily 검색은 외부 HTTP 전에 거부한다. 비보호 독립 실행의 기존 검색 계약은 유지하며, 보호 실행의 차단 판단은 중앙 정책 감사에 남긴다.
- 격리 `unittest` 1건, 구문 검사와 모의 HTTP 호출 0건을 확인했다. Windows 대상 pytest/Ruff는 미실행이다. provider 호스팅 검색과 Hybrid의 별도 `requests` 전송은 이 범위에 포함되지 않으며 후속 경계로 남는다.
- 사용자의 Windows 작업 트리에서 Hybrid 대상 pytest 35건, Ruff 및 `git diff --check`가 통과했다. FastAPI/Starlette 폐기 예정 API 경고 77건이 출력됐다.

### Phase 2.3.3 SkillOrchestra retriever 직접 POST 경계 (2026-12-28 KST)

- SkillOrchestra `run_search`의 설정된 `retriever_url`은 `network:fetch` 확인 뒤 `requests.post`를 직접 호출했다. 보호된 agent에서 승인 브리지가 없는 이 검색을 요청 전에 차단하고, 앱 소유 네트워크 정책이 있으면 대상·쿼리·본문 없이 `approval_bridge_unavailable`을 감사한다. 정책 없는 독립 실행의 기존 POST 인자와 결과 처리는 유지한다.
- 격리 모의 실행에서 보호 호출 POST 0건과 감사 1건을 확인했다. 이 환경에는 pytest·Ruff·requests가 없어 Windows 대상 회귀와 Ruff가 필요하다. provider 호스팅 검색과 별도 Hybrid HTTP 호출은 여전히 조사 대상이다.
- 사용자의 Windows 작업 트리에서 대상 pytest 11건, Ruff 및 `git diff --check`가 통과했다.

### Phase 2.3.3 Hybrid provider 호스팅 검색 경계 (2026-12-28 KST)

- 보호된 Hybrid 표준 `run()`에서 Anthropic web_search 단일/반복 호출, OpenAI Responses 호스팅 검색, Gemini Google Search grounding을 SDK 호출 전에 거부하도록 연결했다. 앱 소유 네트워크 정책이 있으면 쿼리·프롬프트·자격증명 없이 차단 사유를 감사한다. 일반 텍스트 모델 호출과 정책 없는 독립 실행의 기존 계약은 유지한다.
- 격리 `unittest` 1건의 4개 공급자 분기에서 SDK import 전에 `PolicyDenied`와 감사 4건을 확인했다. Windows pytest/Ruff는 아직 미실행이다. 이 경계는 Hybrid 표준 실행에 한정되며 직접 헬퍼 호출, 외부 SDK 자체 호출, 다른 Connector HTTP는 계속 남아 있다.
- 사용자의 Windows 작업 트리에서 대상 pytest 19건 및 하위 테스트 4건, Ruff와 `git diff --check`가 통과했다.

### Phase 2.3.3 Spotify·Strava 레거시 OAuth/Sync 경계 (2026-12-28 KST)

- 보안 프로필의 `/v1/connectors/{id}/connect`에서 Spotify·Strava의 직접 코드 교환/토큰 처리 경로를 확인했다. client credential 쌍을 저장하는 기존 OAuth 시작 계약은 유지하고, 직접 교환이 가능한 단일 코드·토큰 입력만 승인된 OAuth callback 경로로 유도하며 HTTP 전에 거부한다.
- 같은 두 Connector의 연결 직후 자동 동기화와 수동 `/sync`는 권한·승인·중앙 정책을 통과하는 읽기 경로가 아직 없어 시작 전에 차단한다. 차단 감사에는 자격증명·응답 본문을 남기지 않는다. 비보호 독립 실행은 기존 동작을 유지한다.
- 격리 FastAPI 회귀 2건은 승인되지 않은 코드/토큰/Sync에서 외부 실행이 0건임을 확인했다. Windows pytest/Ruff와 실서비스 호출은 미실행이다. 이 변경은 해당 두 Connector의 보호 모드 동기화를 활성화하지 않는다.
- 사용자의 Windows 작업 트리에서 대상 pytest 21건과 하위 테스트 6건, Ruff 및 `git diff --check`가 통과했다.

### Phase 2.3.3 Spotify·Strava 승인된 읽기 (2026-12-29 KST)

- 두 Connector의 수동 `/sync`를 앱의 일회성 승인/재개 경로로 연결했다. 고정 API 호스트·Connector·액세스 토큰 해시를 승인 요청에 묶고, Desktop 사용자의 호스트별 `web:read`, 만료, Emergency Stop, 계정 변경을 재개 전과 백그라운드 HTTP 직전에 다시 검사한다. 보호 실행의 원래 `.sync()`는 승인 없이 거부한다.
- 승인된 GET은 중앙 정책의 DNS 공개 IP 검증·IP 고정·프록시 비사용·리디렉션 거부와 구조화 감사에 따른다. 인자와 토큰 본문은 감사에 저장하지 않는다. 보안 정책 없는 기존 독립 동기화 계약은 유지한다. 일반 `/connect`의 자동 Sync 차단은 유지한다.
- 격리 FastAPI 회귀 3건에서 승인 전·취소·재생·계정 변경·권한 거부·만료·비상 정지의 요청 0건과 승인 후 고정 호스트 요청을 확인했다. Windows pytest/Ruff와 실제 서비스 호출은 미실행이다. Strava 토큰 갱신은 이 읽기 경로에 포함하지 않았으며 별도 승인 경계가 필요하다.

### Phase 2.3.3 Spotify·Strava 직접 OAuth callback 경계 (2026-12-29 KST)

- 승인된 REST OAuth callback과 별도로 Connector 객체의 `handle_callback(code)`가 `_exchange_token`을 직접 호출할 수 있었다. 앱 정책이 연결된 객체에서는 코드 교환 전에 거부하고 `trusted_callback_required`를 자격증명·코드 없이 감사한다. 정책 없는 독립 실행의 기존 callback 계약은 보존한다.
- 격리 테스트에서 두 Connector의 보호된 직접 호출이 토큰 교환 0건으로 차단되는 것을 확인했다. Windows 대상 회귀와 Ruff는 아직 미실행이다. 사용되지 않는 Strava refresh helper와 Google의 독립 OAuth flow는 후속 범위다.

### Phase 2.3.3 Connector 임베딩의 로컬 HTTP 경계 (2026-12-29 KST)

- Strava `_strava_refresh_token`은 현재 호출자가 없고 Google `run_oauth_flow`는 보호된 REST 경로의 호출자가 없다. 실제 Connector 동기화의 `default_embedder()`는 Ollama `requests` 호출이 프록시 환경변수와 리디렉션을 따를 수 있었다.
- 보호된 Connector 동기화에는 앱의 `OutboundNetworkPolicy`를 전달한다. `/api/tags` 및 `/api/embeddings`는 configured loopback Ollama endpoint 검사 후 프록시 환경을 무시하고 리디렉션을 거부한다. 로컬 프로브·임베딩 실패는 기존처럼 사용 불가/`None`으로 처리한다. 독립 실행의 기존 원격 호스트 설정은 유지한다.
- 격리 회귀 3건에서 원격·사설 IP·URL 자격증명 차단, 프록시 비사용, 리디렉션 거부, 정상 루프백 결과와 내용 비포함 감사 기록을 확인했다. Windows 대상 pytest/Ruff는 아직 미실행이다. 동기화 외부의 query-side 임베딩 및 다른 Ollama 클라이언트는 별도 경로다.

### Phase 2.3.3 Research 조회 임베딩 정책 연결 (2026-12-29 KST)

- `/api/research`는 매 요청 `OllamaEmbedder()`를 새로 만들었으며 보호된 앱의 중앙 정책을 전달하지 않았다. 앱이 소유한 `OutboundNetworkPolicy`를 `app.state`를 통해 연구 라우트와 임베딩 인스턴스에 전달한다. 별도 독립 실행의 임베딩 생성은 기존 호출 계약을 유지한다.
- HTTP 클라이언트의 루프백/프록시/리디렉션 검사는 앞선 임베딩 경계를 재사용한다. 앱 정책이 있는 연구 요청은 조회 쿼리의 임베딩 전송에도 같은 로컬 제한을 받는다. Windows 대상 연구 라우트와 보안 factory 회귀, Ruff는 아직 미실행이다.

### Phase 2.3.3 Ollama 추론 클라이언트 Local-Only 전송 경계 (2026-12-29 KST)

- 실제 `OllamaEngine`의 동기 `httpx.Client`와 스트리밍 `httpx.AsyncClient`는 프록시 환경변수를 따를 수 있었다. Local-Only 래퍼는 엔진·모델 이름을 검사했지만 직접 Ollama 주소의 원격 호스트나 URL 자격증명을 차단하지 않았다.
- 직접 Ollama 엔진을 Local-Only로 감쌀 때 주소를 HTTP 루프백 IP로 고정하고 두 클라이언트의 환경 프록시를 비활성화한다. 리디렉션은 허용하지 않는다. 요청 전 주소 변경을 다시 검사한다. 독립 실행의 원격 Ollama 설정은 유지하며 MultiEngine 내부 Ollama 경로는 별도 후속 검사 대상이다.
- 격리 `unittest` 3건에서 원격·사설 IP·URL 자격증명·잘못된 포트가 요청 전에 차단되고 동기·비동기 클라이언트에 프록시 비사용 설정이 전달됨을 확인했다. Windows 대상 pytest/Ruff와 운영 Ollama 호출은 미실행이다.

### Phase 2.3.3 MultiEngine 발견·재라우팅 Local-Only 경계 (2026-12-29 KST)

- CLI는 초기 엔진의 `setup_security` 이후 `discover_engines`로 다른 엔진을 수집해 MultiEngine을 생성했다. 발견 시 Ollama `health()`는 보안 래핑 전에 호출될 수 있었고, 새 MultiEngine은 초기 Local-Only 엔진 래퍼 밖에서 생성됐다. 환경에 클라우드 키가 있으면 별도 CloudEngine 상태 확인도 실행될 수 있었다.
- Local-Only 프로필에서는 발견용 Ollama 엔진을 상태 확인 전에 루프백·프록시 제한으로 설정하고, MultiEngine을 만든 뒤 전체 모델 라우팅에도 Local-Only 래퍼를 적용한다. 클라우드 키로 시작하는 별도 상태 확인과 클라우드 엔진 추가를 생략한다. 보호되지 않은 기존 발견 경로는 유지한다.
- 격리 테스트 5건에서 발견 전 원격 Ollama 주소 차단과 루프백 고정, MultiEngine의 모델·호스팅 재라우팅 차단을 확인했다. Windows 대상 CLI/Discovery/MultiEngine 회귀와 Ruff는 미실행이다. 다른 로컬 호환 엔진(vLLM·LM Studio 등)의 주소·프록시 검사와 다른 초기화 경로는 후속 과제다.
- Windows 대상 회귀에서 엔진 등록소에 의존하던 테스트를 격리한 뒤 35건과 하위 테스트 4건이 통과했다. Ruff와 `git diff --check`도 통과했다.

### Phase 2.3.3 프로그램 방식 MultiEngine Ollama 경계 (2026-12-29 KST)

- Local-Only 래퍼에 전달된 MultiEngine의 Ollama 자식은 래퍼 생성 시 루프백·프록시 제한으로 고정하고, 모델 라우팅 직전과 목록/상태 확인 전에 주소 변경을 재검사한다. 호스팅 엔진이 자식 목록에 있으면 래퍼 생성을 거부한다.
- 격리 unittest 7건 통과. Windows 대상 회귀와 Ruff는 미실행이다. MultiEngine 생성자 자체의 `list_models()`는 래퍼 생성 전에 실행되므로, 프로그램 방식 호출자는 생성 전에 엔진의 전송 경계를 설정해야 한다. 다른 로컬 호환 엔진의 주소·프록시 제한도 후속 범위다.
- Windows 대상 회귀 37건, 하위 테스트 4건, Ruff 및 `git diff --check` 통과.

### Phase 2.3.3 MultiEngine 생성 전 모델 조회 경계 (2026-12-29 KST)

- Local-Only CLI의 MultiEngine 생성에 정책을 전달하고 생성자의 첫 `list_models()` 전에 호스팅 자식 엔진을 거부하고 Ollama 자식을 루프백으로 고정한다. 이후 재조회, 캐시된 모델 실행, 상태 확인 직전에도 정책과 Ollama 주소를 다시 검사한다. 별도로 만드는 MultiEngine에는 `local_only_policy`를 명시적으로 전달해야 생성 전 경계를 적용한다.
- 격리 unittest 9건 통과. Windows 대상 회귀·Ruff는 미실행이다. vLLM·LM Studio 등 다른 로컬 호환 엔진의 실제 주소·프록시 검사는 아직 적용되지 않았다.
- Windows 대상 회귀 39건, 하위 테스트 4건, Ruff 및 `git diff --check` 통과. 최초 Ruff 줄 길이 오류 2건은 테스트 파일 포맷으로 해결했다.

### Phase 2.3.3 vLLM·LM Studio Local-Only 전송 경계 (2026-12-29 KST)

- 두 엔진의 공통 OpenAI 호환 HTTP 클라이언트에서 Local-Only 주소를 루프백 IP로 고정하고 환경 프록시·리디렉션을 끈다. 초기 발견과 MultiEngine 생성의 모델 목록 조회 전에 원격·URL 자격증명을 차단한다. 직접 래퍼와 모델 재조회·실행 전에 주소 변경을 재검사한다. 승인되지 않은 키·본문을 별도로 기록하지 않는다.
- 격리 unittest 4건 통과. Windows 대상 회귀와 Ruff는 미실행이다. 공통 엔진의 다른 등록 키는 아직 이 Local-Only 가드를 연결하지 않았으며, 운영 vLLM·LM Studio 요청도 실행하지 않았다.
- Windows 대상 pytest 98건, 하위 테스트 10건, Ruff 및 `git diff --check`가 통과했다. 운영 서버 호출은 미실행이다.

### Phase 2.3.3 서버 동적 MCP HTTP 탐색 경계 (2026-12-29 KST)

- Agent Manager가 설정에서 동적으로 생성하는 MCP Streamable HTTP 전송에 앱 소유 `OutboundNetworkPolicy`와 `allow_external=False`를 전달한다. 정책이 있는 서버에서는 최초 initialize를 포함한 모든 POST의 목적지를 요청 전에 검사한다. 외부 MCP의 별도 capability·사용자 승인 재개 경로가 없어 기본 거부를 유지한다. 설정 기반 stdio와 정책 없는 임베디드 실행 계약은 유지한다.
- 전송의 정책 판단을 `mcp.transport`로 구조화 감사하며 URL 쿼리·자격증명·요청 본문은 감사 필드에 기록하지 않는다. 새 격리 테스트는 URL 자격증명·외부·루프백 대상을 모두 HTTP 전에 차단하고 기존 서버 캐시·종료 회귀를 대상으로 삼는다. Windows 대상 pytest·Ruff는 아직 미실행이다.
- Windows 대상 pytest 47건, Ruff와 `git diff --check` 통과. 외부 MCP 승인·재개 경로는 아직 연결하지 않았고 기본 거부를 유지한다.

### Phase 2.3.3 MCP 고정 IP 전송 기반 (2026-12-29 KST)

- MCP 보호 전송은 이전에 목적지를 `validate`한 후 일반 `httpx.Client.post()`에서 DNS를 다시 조회했다. 정책이 주입된 전송의 모든 POST를 중앙 `OutboundNetworkPolicy.request()`로 바꿔, 승인된 외부 전송을 나중에 열더라도 DNS의 공개 IP 판정·IP 고정·프록시 비사용·리디렉션 거부가 같은 요청에 적용되게 했다. 정책 없는 임베디드 HTTP 클라이언트 계약은 유지한다.
- 외부 접근은 아직 `allow_external=False`이며 사용자 승인 재개·MCP 도구별 권한 검사는 미구현이다. 격리 수동 점검에서 기본 거부와 공개 IP 고정 허용을 모의 전송으로 확인했다. Windows 대상 MCP 회귀·Ruff는 미실행이다.
- Windows 대상 회귀 56건, Ruff 및 `git diff --check` 통과(사용자 실행 결과).

### Phase 2.3.3 동적 MCP 정책 누락 기본 거부 (2026-12-29 KST)

- 관리 에이전트의 동적 MCP 탐색은 앱 소유 OutboundNetworkPolicy가 없을 때 HTTP 전송을 생성하지 않는다. 일반 임베디드 StreamableHTTPTransport 계약은 유지하며, 명시적 앱 정책이 있는 경우 기존 목적지 검사를 그대로 적용한다.
- 정책 누락 시 전송·클라이언트 생성 0건 회귀를 추가했다. Windows 대상 회귀·Ruff는 사용자 환경에서 확인 대기 중이다. 외부 MCP 승인 재개와 도구별 호출 권한은 후속 작업이다.

### Phase 2.3.3 MCP HTTP 오류 메시지 비밀 제거 (2026-12-29 KST)

- 동적 MCP 정책 누락 기본 거부의 Windows 회귀 50건과 Ruff 통과, 작업 트리 정리 및 `feat/personal-jarvis` 동기화 확인.
- MCP 전송 연결·시간 초과 오류에서 URL 사용자 정보·쿼리와 원본 예외 문구가 응답 메시지에 포함되지 않도록 수정하고, 두 오류 유형을 회귀 테스트에 추가했다. Windows 대상 테스트·Ruff는 아직 확인 전이다. 외부 MCP 승인 재개 및 개별 도구 호출 권한은 계속 기본 거부 상태에서 설계한다.

### Phase 2.3.3 외부 MCP 목록 조회와 도구 실행 분리 (2026-12-30 KST)

- 정책이 주입된 MCP 전송에서 `allow_external=True`인 연결은 `initialize`, `notifications/initialized`, `tools/list`만 전송할 수 있게 제한했다. `tools/call` 등 다른 메서드는 네트워크 요청 전 차단하고 `mcp:execute`의 구조화된 차단 사유만 감사 기록에 남긴다.
- 외부 MCP는 서버 동적 탐색에서 여전히 `allow_external=False`로 기본 거부한다. 목록 조회 승인 재개와 인자에 묶인 도구별 승인·실행은 아직 연결되지 않았다. Windows 대상 회귀와 Ruff 확인 대기 중이다.

- Windows 대상 MCP 메서드 경계와 전송 회귀 23건 및 Ruff 통과(사용자 실행 결과, 2026-12-30 KST).

### Phase 2.3.3 신뢰된 MCP 단일 서버 목록 조회 승인 (2026-12-30 KST)

- 신뢰된 Desktop 승인 세션만 `POST /v1/security/approvals/mcp/{server_name}/discover`로 설정된 HTTPS 서버 한 곳의 목록 조회 승인을 등록한다. URL 사용자 정보·쿼리·중복 이름은 요청 전에 차단하며 URL·호스트·설정 토큰 지문과 승인 요청자에 일회성 승인을 바인딩한다.
- 승인 소비 직전에 설정 재조회, 사용자 `mcp:connect` 권한과 Emergency Stop을 검사하고 `initialize`·`tools/list`만 수행한 다음 클라이언트를 닫는다. 승인 없이 외부 요청하지 않고, 이 연결을 관리 에이전트 도구 캐시에 추가하지 않는다. `tools/call`은 여전히 별도 승인 구현 전까지 차단된다.
- 격리 unittest 3건에서 승인 전 연결 0건, 정상 목록 조회 1회, 설정 변경·권한 철회·거절·URL 자격증명 시 연결 0건을 확인했다. Windows 대상 회귀·Ruff와 실제 GUI 클릭은 미검증이다.

- Windows 대상 승인 회귀 32건 및 하위 테스트 2건, Ruff 통과(사용자 실행 결과). Desktop UI 진입점은 미구현이다.

### Phase 2.3.3 MCP 승인 UI용 서버 목록 (2026-12-30 KST)

- 신뢰된 Desktop 승인 세션에만 `GET /v1/security/approvals/mcp/servers`로 등록된 HTTPS MCP 서버의 이름·대상만 반환한다. 중복·잘못된 이름, URL 자격증명·쿼리, `mcp:connect` 권한 없는 대상은 표시하지 않는다. 목록 조회는 외부 HTTP 요청을 만들지 않는다.
- 격리 unittest 4건 통과. Windows 대상 회귀·Ruff·UI 명령은 아직 검증 전이다.

### Phase 2.3.3 Desktop MCP 목록 조회 요청 (2026-12-30 KST)

- 전용 Security approvals 창에 권한이 있는 MCP 서버 이름·대상을 표시하고, 명시적 버튼 클릭으로 한 서버의 일회성 탐색 승인을 등록한다. React는 서버 이름만 Rust IPC에 전달한다. Rust는 승인 창 레이블과 신뢰 세션을 확인하고 이름 형식을 검사한 뒤 백엔드의 서버 목록 GET·탐색 POST를 호출한다. 기존 Native Confirmation과 승인 목록의 대상 검토를 재사용한다.
- 브리지의 서버 이름 검증·IPC 인수 회귀를 추가했다. Windows TypeScript/Vitest, Tauri 빌드·Rustfmt, 최신 백엔드 목록 테스트와 실제 GUI 클릭은 아직 확인 전이다. 외부 MCP 도구 실행은 계속 차단한다.

- Windows 최신 브랜치에서 MCP 승인·동적 정책 Python 14건과 하위 테스트 2건, 프런트엔드 브리지 Vitest 7건, TypeScript·Vite 프로덕션 빌드 및 Cargo 오프라인 검사가 통과했다(사용자 실행 결과). Rustfmt 한 줄 차이는 후속 커밋 `ff2cc29d`에서 수정했으며 재검사 대기 중이다. 실제 GUI 승인 클릭·Tauri 프로덕션 빌드는 미검증이다.

- Rustfmt 수정의 Windows 재검사가 통과했고 `git status --short`가 비어 있다(사용자 실행 결과). 다음 도구 호출 승인 설계 점검에서, 현재 승인된 탐색은 도구 개수만 반환하며 클라이언트를 닫는다는 선행 조건을 확인했다. 검토 가능한 도구 목록·인자 표시와 일회성 호출 경계는 아직 미구현이다.

### Phase 2.3.3 승인된 MCP 도구 메타데이터 (2026-12-30 KST)

- 앱 소유 메모리 catalog는 승인된 `tools/list` 성공 후 도구 이름과 최상위 입력 필드 이름·타입·필수 여부만 5분간 보관한다. 설명·기본값·토큰·요청 인자·응답 본문은 보관하지 않는다. 신뢰된 Desktop 세션의 `GET /v1/security/approvals/mcp/{server_name}/tools`만 읽고, 사용자·현재 서버 설정 지문·`mcp:connect`·Emergency Stop을 다시 확인한다.
- 승인 전·다른 사용자·설정 토큰 변경·TTL 만료·거절 시 빈 목록, 원본 비밀 제거 및 `tools/call` 0건 회귀를 추가했다. 로컬에서 catalog Python 문법 검사와 단독 smoke 통과. Windows 전체 대상 pytest·Ruff 및 Desktop UI 표시는 확인 대기 중이다. 도구 실행은 계속 기본 거부다.

### Phase 2.3.3 승인된 MCP 도구 목록의 Desktop 표시 (2026-12-30 KST)

- MCP catalog Windows 회귀 16건·하위 테스트 2건, Ruff 통과 및 작업 트리 깨끗함(사용자 실행 결과).
- 전용 승인 창의 Rust IPC에 MCP 도구 메타데이터 GET을 추가하고 서버 이름만 전달한다. 승인된 서버별 도구 이름과 필드 이름·타입·필수 여부를 표시하며, 조회는 창 전용 신뢰 세션을 사용한다. 승인 완료 후 다시 읽고 30초 간격으로 갱신하여 만료된 메타데이터를 화면에서 제거한다. 도구 실행 버튼·호출 인자 전송은 추가하지 않았다.
- Windows Vitest·TypeScript/Vite 빌드·Rustfmt/Cargo 오프라인 검사 및 실제 GUI 표시 확인 대기 중이다.

### Phase 2.3.3 미이관 Connector REST 기본 거부 (2026-12-30 KST)

- Desktop MCP 도구 메타데이터 표시의 Windows Vitest 9건, TypeScript/Vite 빌드, Rustfmt, Cargo 오프라인 검사 통과(사용자 실행 결과). 빌드가 추적된 `frontend/tsconfig.tsbuildinfo`를 수정했다. 운영 GUI 승인 클릭은 미검증이다.
- 보호된 Connector REST에서 Hacker News, Weather, Dropbox, Notion, Slack, Granola, GitHub Notifications, Oura의 연결·수동 동기화·자동 동기화를 직접 HTTP 이관 전까지 요청 전에 차단한다. Connector 인스턴스와 동기화 스레드를 만들기 전에 고정 사유 `unmigrated_http_connector`만 구조화 감사한다. 정책 없는 임베디드 호출은 기존 계약을 유지한다.
- 8개 대상의 연결·동기화 403, 인스턴스 생성 0건, 감사 사유·비밀 비노출 회귀를 추가했다. Windows 대상 pytest·Ruff 미검증. 직접 CLI/스케줄러, 나머지 서비스 API와 SDK 내부 호출, MCP `tools/call`은 별도 조사·이관이 필요하며 Phase 완료로 판단하지 않는다.

- 프런트엔드 빌드 때마다 추적 파일 `frontend/tsconfig.tsbuildinfo`가 변경되던 문제는 해당 생성 파일을 Git 추적에서 제거하고 `.gitignore`에 추가했다. 기존 로컬 수정은 pull 전에 이 파일만 복원해야 한다.

- 후속 경로 확인: Connector REST의 예약 `SyncScheduler`는 현재 RSS만 `_start_rss_sync`에 등록한다. CLI `jarvis connect --sync`는 아직 미구현이지만 CLI OAuth 연결은 `run_connector_oauth`를 직접 호출하므로 중앙 승인·목적지 정책 경계가 없다. 보호된 REST 기본 거부만으로 직접 CLI·독립 Connector 호출까지 완료했다고 보지 않는다.

- Windows 재검증에서 미이관 Connector 기본 거부·OAuth 기존 회귀 27건과 하위 테스트 6건, Ruff가 통과했고 작업 트리는 깨끗하다(사용자 실행 결과). 기존 OAuth 테스트 픽스처가 최초 패키지 import 때 자동 등록된 Connector를 다시 등록하던 순서 의존성을 수정했다. Phase 2.3.3 완료 조건인 CLI/직접 호출 경계 및 MCP 도구별 승인 검증은 남아 있다.

### Phase 2.3.3 CLI 외부 Connector 연결 기본 거부 (2026-12-30 KST)

- `jarvis connect`의 OAuth 및 개인 토큰 연결은 신뢰된 Desktop 승인 세션이 없는 CLI에서 Connector 인스턴스 생성·비밀 입력·OAuth 브라우저/콜백 전에 차단한다. 로컬 filesystem 연결 경로는 유지한다.
- CLI 회귀에서 두 인증 유형의 생성·프롬프트·OAuth 실행 0건을 검증하도록 추가했다. Windows pytest·Ruff는 아직 확인 전이다. `--list`의 상태 조회, 직접 Connector API 호출 및 기타 CLI 경로는 계속 조사한다.

- CLI 외부 Connector 설정 Windows 회귀 6건과 Ruff 통과(사용자 실행 결과). 후속으로 `--list` 상태 조회가 외부 Connector 생성자를 실행하지 않도록 바꾸고, `--disconnect` 및 알 수 없는 인증 유형도 Desktop 승인 경로로 제한했다. 로컬 filesystem 인스턴스와 해제는 유지한다. 이 확대 변경의 Windows 회귀·Ruff는 아직 미검증이다.

- Windows에서 CLI 목록·연결·해제 기본 거부 및 미이관 REST 회귀 16건, Ruff 통과, 작업 트리 깨끗함(사용자 실행 결과). 직접 Connector 호출·검색 SDK·MCP `tools/call` 승인 경계와 확대 회귀는 아직 종료 조건이다.

### Phase 2.3.3 범용 HTTP 도구 보호 기본 거부 (2026-12-30 KST)

- `HttpRequestTool`의 기존 Rust/httpx 직접 전송에는 중앙 OutboundNetworkPolicy의 IP 고정·프록시 차단 및 Desktop 승인 재개가 없다. 보호된 서버 앱과 `jarvis serve`가 이 도구를 만들 때 보호 플래그를 부여하고, 실행 시작 전에 고정된 오류만 반환하도록 했다. URL·헤더·본문은 결과에 포함하지 않으며 네트워크/SSRF 전처리도 실행하지 않는다. 정책 없는 독립 임베디드 도구 호출은 기존 계약을 유지한다.
- 도구 단독·앱 팩토리 회귀를 추가했다. Windows pytest·Ruff 및 전체 도구 구성 경로 확대 검증은 미실행이다. 승인 가능한 범용 HTTP 전송은 별도 승인·목적지 바인딩 구현 전까지 닫혀 있다.

- Windows에서 범용 HTTP 도구·앱 팩토리·serve 대상 회귀 54건, Ruff 통과, 작업 트리 깨끗함(사용자 실행 결과). custom spec 래퍼와 독립 Connector 호출 경계는 아직 확인 전이다.

- 보호 앱의 범용 HTTP 도구 주입을 실행 도구의 표시 이름이 아닌 실제 인스턴스 기준으로 바꿨다. custom spec이 이름을 바꿔 `_SpecOverrideTool`로 감싸도 원본 `HttpRequestTool`을 기본 거부하며, 별칭 호출의 외부 요청 0건 회귀를 추가했다. Windows 대상 회귀·Ruff 검증 대기 중이다.

- Windows 최신 커밋 `66175cad`에서 custom spec HTTP 래퍼 포함 대상 회귀 55건, Ruff 통과 및 작업 트리 깨끗함(사용자 실행 결과). 래퍼의 별칭 도구 호출은 원본 HTTP 구현을 보호하는 회귀로 확인했다.

### Phase 2.3.3 미이관 Connector 상태 조회 기본 거부 (2026-12-30 KST)

- 보호된 REST의 `GET /v1/connectors`가 미이관 HTTP Connector 8종을 상태 조회 중 생성하지 않고 정적 `connected=false`로 표시한다. 개별 `GET /v1/connectors/{id}`는 인스턴스·OAuth URL·도구 조회 전 403으로 거부한다. 정책 없는 임베디드 라우터 계약은 유지한다.
- 8종의 목록·상세 조회 생성 0건 회귀를 추가했다. Windows 대상 pytest·Ruff는 확인 대기 중이다. 나머지 Connector 직접 호출과 MCP 도구 실행의 승인은 미완료다.

- Windows 최신 브랜치에서 미이관 Connector 목록·상세 조회와 OAuth 기존 회귀 35건 및 하위 테스트 6건, Ruff 통과, 작업 트리 깨끗함(사용자 실행 결과).

- 보호 REST의 미이관 HTTP Connector 8종에 대해 해제, OAuth 시작·콜백, 동기화 상태 조회도 인스턴스 생성 전에 403으로 닫았다. 코드·토큰을 응답에 넣지 않는 회귀를 추가했다. Windows 대상 pytest·Ruff는 확인 대기 중이며 독립 호출과 다른 Connector 경계는 미완료다.

- Windows 최신 브랜치에서 미이관 Connector 전체 REST 경로 대상 회귀 43건·하위 테스트 6건, Ruff 통과 및 작업 트리 깨끗함(사용자 실행 결과).

### Phase 2.3.3 별칭 검색 도구의 승인 경계 (2026-12-30 KST)

- 보호 서버 앱 팩토리는 custom spec으로 이름이 바뀐 `WebSearchTool`도 원본 구현 기준으로 찾아 앱 소유 OutboundNetworkPolicy·capability·Emergency Stop·승인 관리자/재개 레지스트리를 주입한다. 검색 SDK로 바로 넘어가는 별칭 우회를 막고, 승인 대기 전 외부 HTTP 0건 회귀를 추가했다.
- Windows 대상 회귀·Ruff는 확인 대기 중이다. 독립 임베디드 검색 계약은 유지하고 MCP 도구별 실행 승인은 별도 미완료다.

- Windows 별칭 WebSearch 회귀 159건 중 158건 통과, 1건은 테스트 mock 경로가 실제 모듈에 없는 `web_search.httpx`여서 실행 전 설정 단계에서 실패했다(사용자 실행 결과). 앱 주입의 두 단언은 통과했다. mock을 앱 소유 `OutboundNetworkPolicy.request`로 교체했으며 Windows 재검증 대기 중이다. Ruff는 통과했다.

- 별칭 검색 재검증에서도 158건 통과·1건 실패했다. 이번 실패는 테스트가 EmergencyStop을 제공하지 않아 `WebSearchTool`이 의도적으로 승인 불가 결과를 반환한 데 따른 `pending` 기대 불일치였다. 테스트에 EmergencyStop을 명시해 보호 승인 생성 조건을 맞췄으며 Windows 재실행 대기 중이다. Ruff는 통과했다.

- Windows 최신 커밋 `759f82b1`에서 별칭 WebSearch 단일 회귀 1건 통과(사용자 실행 결과). 관련 3개 파일의 확대 회귀 및 Ruff 재검사는 아직 확인 전이다.

- Windows 최신 커밋 `86ece336`에서 별칭 WebSearch 포함 확대 회귀 159건, Ruff 통과 및 작업 트리 깨끗함(사용자 실행 결과). 검색 별칭의 승인 전 외부 요청 0건 회귀가 통과했다.

- MCP 경계 재점검: 승인된 목록 조회 전송에서도 `tools/call`·`resources/read`·`ping`은 `method_requires_approval`로 차단하는 대상 회귀가 이미 존재한다(`test_mcp_dynamic_policy.py`). 승인된 탐색은 클라이언트를 닫고 도구 메타데이터만 보관한다. 도구별 인자 바인딩 승인·호출 재개는 아직 구현되지 않았다.

### Phase 2.3.3 MCP 호출 인자 바인딩 기반 (2026-12-31 KST)

- 도구 이름과 JSON 인자를 4 KiB 이내로 정규화·복사하고 SHA-256으로 묶는 순수 함수를 추가했다. 중첩 깊이·비문자열 키·NaN·비JSON 값·잘못된 이름을 거부하며 해시에는 본문을 넣지 않는다. 승인 뒤 호출이 검토 시점의 인자와 같은지 재검사하는 기반이다.
- 순서 무관 해시, 도구 이름 변경, 원본 객체 변경 및 거부 사례 회귀를 추가했다. Windows pytest·Ruff는 확인 대기 중이다. 승인 등록·전송의 일회성 `tools/call`은 아직 구현되지 않아 외부 도구 실행 기본 거부를 유지한다.

### Phase 2.3.3 MCP 도구별 일회성 실행 승인 (2026-12-31 KST)

- 신뢰된 Desktop 창에서 승인된 도구의 JSON 인자를 검토하고 호출 승인을 요청한다. 서버는 사용자·서버 URL/설정 지문·도구 이름·정규화 인자 해시와 짧은 TTL 도구 목록에 묶인 일회성 continuation을 등록하며 등록 시 외부 요청하지 않는다.
- 승인 소비 직전에 Emergency Stop, 현재 설정 지문, 사용자별 `mcp:connect` 및 `mcp:execute`(호스트/도구), 인자 해시와 탐색 메타데이터를 재검사한다. 새 전송에서 초기화·목록을 수행하고 필터 적용 후 도구의 최상위 필드 메타데이터가 동일할 때에만 `tools/call`을 한 번 허가한다. 거절·취소·재호출·설정 또는 권한 변경은 기본 거부한다. 결과 본문은 승인 API로 반환하지 않는다.
- Python 경계 테스트와 Windows TypeScript/Vitest·Rustfmt·Cargo 검증, 실제 GUI 승인 클릭은 아직 확인 전이다. 승인 창의 검토 이유에는 최대 4KiB로 제한된 JSON 인자가 포함되므로 민감한 인자를 넣지 않는 운영 정책과 비밀 비노출 재검토가 필요하다. 관리 에이전트의 동적 MCP 경로는 여전히 외부 도구 실행을 기본 거부한다.

- 선행 MCP 인자 정규화 경계는 사용자 Windows 환경에서 pytest 18건·하위 테스트 8건과 Ruff가 통과했고 작업 트리가 깨끗했다(2026-12-31 KST). 이번 도구 호출 승인 구현에 대한 Windows 회귀 결과와는 구분한다.

### Phase 2.3.3 CLI·별도 예약 실행의 SystemBuilder 경계 (2026-12-31 KST)

- `jarvis agents run` 및 별도 scheduler가 사용하는 SystemBuilder는 보호 서버의 정책 주입 경로와 달랐다. 보호 모드에서는 HTTP 도구 별칭의 원본 구현에 보호 상태를 적용하고 WebSearchTool에 앱 보안 정책을 주입한다. 헤드리스 승인 continuation이 없는 검색은 승인 전 기본 거부하며, 아웃바운드 정책이 없으면 검색 도구를 실행 목록에서 제외한다. 두 ToolExecutor에 승인 관리자와 Emergency Stop을 연결했다.
- SystemBuilder의 외부 HTTP MCP 전송에는 보호 정책과 `allow_external=False`를 주입한다. 정책 자체가 없으면 클라이언트 생성 전 거부한다. 명시적으로 보안을 끈 임베디드 빌더 계약은 유지한다. 대상 회귀를 추가했으며 Windows pytest·Ruff는 아직 확인 전이다.
- MCP 승인 Native Confirmation에 서버로 도구 이름과 JSON 인자가 전송된다는 사실을 표시하고, 목록 조회도 외부 서버 접촉으로 설명한다. 승인 직전 설정·권한·catalog를 한 번 더 검사하고 설정의 include/exclude 필터를 등록 단계에도 적용한다. Windows GUI·Rust 검증은 대기 중이다.

- Windows 대상 CLI/MCP 회귀 첫 실행은 31건 통과·1건 실패(하위 테스트 2건 통과)였다. 실패는 승인 없는 `tools/call`의 기존 기본 거부 메시지보다 새 인자 검증이 먼저 실행된 순서 회귀였다. 등록되지 않은 호출은 먼저 `method_requires_approval`로 거부하고, Rustfmt가 지적한 3곳의 형식을 수정했다. Ruff 및 Cargo 오프라인 검사는 첫 실행에서 통과했으며 수정 후 Windows 전체 재검증은 대기 중이다.

- Windows 재검증에서 SystemBuilder/MCP 승인 경계 pytest 32건·하위 테스트 2건과 `cargo fmt --check` 통과(사용자 실행 결과, 2026-12-31 KST). Cargo check 및 Ruff는 수정 전 실행에서 통과했으며 수정 후 결과와 전체 보호 회귀는 별도 확인이 필요하다.

### Phase 2.3.3 jarvis ask의 직접 도구 생성 경계 (2026-12-31 KST)

- `jarvis ask --agent`는 SystemBuilder를 통하지 않고 로컬 도구와 MCP 서버를 직접 생성했다. 보호 설정에서는 검색·HTTP 도구의 원본 구현에 같은 정책을 적용하고, 신뢰 Desktop continuation이 없는 검색 실행은 기본 거부한다. 앱 아웃바운드 정책이 없을 때 검색 도구와 외부 MCP 로더를 건너뛰며, 정책이 있을 때 MCP에는 `allow_external=False`를 주입한다. 명시적으로 보안을 끈 실행의 기존 계약은 유지한다.
- 대상 회귀를 추가했으며 Windows 테스트·Ruff는 확인 대기 중이다. 나머지 Connector/OAuth의 독립 호출과 전체 확대 회귀를 계속 점검한다.

### Phase 2.3.3 jarvis chat 직접 MCP 로더 경계 (2026-12-31 KST)

- 대화형 CLI는 직접 등록 도구와 MCP 로더를 사용하므로 보호 설정에서 앱 보안 정책을 도구 원본과 MCP 로더에 주입한다. 아웃바운드 정책이 없으면 MCP 로더 실행 전 기본 거부하고, 정책이 있어도 HTTP MCP 외부 전송은 `allow_external=False`로 제한한다. 기존 chat MCP 테스트는 정책 인자 전달과 기본 거부 값을 검증하도록 갱신했다. Windows 대상 회귀·Ruff는 확인 대기 중이다.

### Phase 2.3.3 Deep Research CLI 직접 Connector 경계 (2026-12-31 KST)

- `jarvis deep-research-setup`은 토큰 기반 Notion/Granola/Slack/IMAP/Outlook 소스를 별도 승인 없이 직접 연결·동기화할 수 있었다. 보호 설정에서는 이관되지 않은 원격 토큰 소스 탐색·연결을 건너뛰고 로컬 Notes/iMessage/Obsidian만 대상으로 한다. 보호 ingest API의 원격 소스는 Connector 및 임베더 생성 전에 기본 거부하고, 정책이 없으면 로컬 ingest도 시작하지 않는다. 로컬 임베더에는 아웃바운드 정책을 주입한다.
- 기존 명시적 비보호 임베디드 ingest는 유지한다. 신규 대상 회귀와 기존 CLI 테스트의 Windows pytest·Ruff는 아직 확인 전이다. 원격 소스 재활성화는 서비스별 승인·중앙 전송 이관 후 진행한다.

### Phase 2.3.3 CLI 회귀 및 SDK digest 경계 (2026-12-31 KST)

- Windows의 ask/chat/deep-research 대상 회귀 90건 및 Ruff 통과, 작업 트리 깨끗함(사용자 실행 결과). Local-Only 모의 모델 허용과 구형 도구 확인 프롬프트 테스트의 권한 설정을 각 테스트에만 명시했다.
- 독립 Python SDK의 `Jarvis.ask_full(..., agent=..., tools=...)`는 CLI/SystemBuilder를 건너뛰고 도구를 생성했다. SDK가 보안 컨텍스트를 보관하고 보호 모드 도구에 공용 정책을 연결한다. 검색은 정책이 없으면 제외되고, HTTP 도구는 보호 모드로 표시한다.
- `morning_digest`가 직접 생성하는 `DigestCollectTool`은 임의 Connector를 직접 만들어 sync했다. 보호 런타임에서는 이 경로를 기본 거부해 Connector 생성 전 멈춘다. 관리형 승인/동기화 경로가 준비되기 전까지 보호 실행의 digest 수집은 사용할 수 없다. 신규 회귀는 Windows 확인 전이다.

- SDK 확대 회귀에서 신규 보호 경계 4건은 통과했고 기존 SDK 9건은 모의 `test-model`/`custom-model`이 Local-Only 허용 목록에 없어 실패했다(사용자 Windows 결과: 35 통과, 9 실패). 테스트 구성에 해당 두 가상 모델만 명시해 재검증 대기 중이다.
- 프로그램 방식 `create_app`으로 미리 만든 도구 사용 에이전트의 digest 도구도 보호 표시하도록 수정했다. 서버 팩토리와 SDK, digest 회귀는 Windows 확인 전이다.

### Phase 2.3.3 SDK·IMAP 경계 Windows 검증 (2026-12-31 KST)

- SDK 모의 모델 설정 수정, 보호 SDK 검색/HTTP 및 digest 직접 Connector 동기화 차단, 사전 생성 서버 digest 도구 보호, 미이관 IMAP 3종(`gmail_imap`, `imap`, `outlook`)의 보호 REST 생성 전 차단을 묶은 Windows 대상 회귀 120건과 하위 테스트 6건 통과, Ruff 통과, 작업 트리 깨끗함(사용자 실행 결과).
- 보호 모드 digest의 원격 Connector 수집은 관리형 승인·동기화 경로가 준비될 때까지 기본 거부한다. 직접 IMAP 소켓은 아직 승인 전송으로 이관되지 않았다. Phase 2.3.3 종료 전 Desktop MCP 실제 GUI 승인 흐름, 프런트엔드/Cargo 최신 검증, 보호 경로 확대 회귀 및 감사 비밀 비노출 점검이 남았다.
2026-12-31 확대 회귀 후속: Windows 전체 묶음은 4021 통과·186 실패·79 건너뜀·하위 테스트 41 통과였다. SystemBuilder/MCP/SDK 보안 모의 계약을 정정한 대상 회귀 152건과 CLI/서버 모의 Local-Only 설정 대상 97건이 각각 재검증 통과했고 Ruff도 통과했다(사용자 실행 결과). 전체 186건을 해결했다고 간주하지 않는다. 나머지에는 Windows 비지원 POSIX 권한·프로세스 API, 실계정 의존, 테스트 임시 경로와 사용자 파일 허용 목록 충돌, 다른 CLI/서버 모의 설정 문제가 포함된다. Phase 2.3.3 종료 판정은 보호 경로를 한 번에 실행한 회귀와 실제 Desktop MCP 승인 클릭·거절·재실행·민감 인자 표시 점검 뒤 내린다.

2026-12-31 보호 경로 통합 확인: MCP 목록·도구별 승인, Connector/OAuth 기본 거부, SDK/CLI, 서버 팩토리, 검색·HTTP 도구를 한 번에 실행한 Windows pytest 415건·하위 테스트 14건 통과, 작업 트리 깨끗함(사용자 실행 결과). 프런트엔드 Vitest 174건·빌드와 Cargo fmt/check는 직전 확대 검증에서 통과했다. 다음 종료 조건은 격리된 실제 Desktop에서 테스트 전용 MCP 서버의 목록→인자 검토→한 번 승인→거절·취소·재실행을 확인하고, 그 과정의 승인 사유·감사 기록에 자격증명이 남지 않는지 점검하는 것이다. 전체 저장소 확대 회귀의 Windows/실계정/사용자 허용 경로 실패는 별도 분류해 추적한다.

2026-12-31 확인: MCP 도구 인자의 신뢰 Desktop 승인 사유 표시와 영구 감사 기록·승인 응답 비노출을 검사한 추가 Windows 회귀 14건 및 Ruff 통과, 작업 트리 깨끗함(사용자 실행 결과). 실제 Desktop의 MCP 도구 승인 클릭은 테스트 전용 공개 HTTPS MCP 서버와 사용자별 `mcp:connect`/`mcp:execute` 권한을 준비한 뒤 수행한다. 격리 lifecycle harness의 `-InteractiveApproval`은 창을 유지할 뿐 MCP 서버를 구성하거나 승인 클릭 결과를 자동 주장하지 않는다.

2026-12-31 Desktop MCP 실호출 차단 요인: 사용자 로컬 설정 조회에서 `tools.mcp.enabled=True`이지만 `resolve_mcp_servers(...) == []`였다. 따라서 실제 Desktop의 MCP 목록·도구 승인 호출 대상이 없으며 양성 GUI E2E를 통과했다고 기록할 수 없다. 현재 lifecycle harness는 자체 격리 config에 `think,calculator,file_write`만 쓰고 MCP 서버/권한을 구성하지 않으므로, 기존 운영 설정에 서버를 추가하더라도 해당 harness에서 MCP 승인 검증이 자동으로 가능해지는 것은 아니다. 코드 단위·보호 경로 회귀 합격과 GUI 실호출 미검증을 분리해 추적한다.

### Phase 2.3.4 감사 기록 민감값 저장 경계 (2026-12-31 KST)

- `AuditLogger.log()`가 비밀·개인정보 탐지 이벤트의 `matched_text`, 설명 및 `content_preview` 원문을 SQLite에 기록할 수 있었다. 저장 전에 해당 내용을 제거하거나 `[REDACTED]`로 바꾸고, 해시 체인도 저장된 값으로 계산하도록 수정했다. 패턴 이름·심각도·위치는 유지한다.
- SQLite 원문에 가상 비밀값이 남지 않고 조회 및 체인 검증이 정상인지 두 이벤트 유형의 회귀를 추가했다. Windows 대상 pytest/Ruff는 아직 확인 전이다. 기존 DB에 이미 저장된 원문 정리, 일반 도구/승인 이벤트의 구조화 감사, Windows 프로세스 수명주기는 후속 범위다.

2026-12-31 Phase 2.3.4 감사 선행 기록: 민감 탐지 이벤트 SQLite 비노출 회귀와 승인/MCP 회귀 Windows 30건, Ruff 통과(사용자 실행 결과). 승인 실행 경로는 연결된 감사 기록기의 선행 저장이 실패하면 승인 소비·도구 실행 전에 HTTP 503으로 중단하도록 수정했고, MCP 일회성 승인에 실패 주입 회귀를 추가했다. 감사 기록기 자체가 없는 별도 임베디드 앱 계약과 이미 실행된 후속 감사 기록의 원자성은 별도로 평가한다. 새 변경의 Windows 대상 pytest/Ruff는 아직 확인 전이다.

2026-12-31 감사 선행 기록 Windows 재검증: audit/approval/MCP 대상 pytest 31건 및 Ruff 통과, 작업 트리 깨끗함(사용자 실행 결과). `setup_security()`에서 활성 보안의 감사 로거 초기화 오류를 더 이상 삼키지 않고 시작을 중단하도록 변경했다. 개인·공유·서버 프로필 실패 주입 회귀를 추가했으며 Windows pytest/Ruff 확인 대기 중이다. 명시적으로 감사 로거가 없는 `SecurityContext`를 주입하는 임베디드 앱 계약은 별도 평가 대상이다.

2026-12-31 감사 경계 추가 확인: 감사 로거 초기화 실패의 Windows 대상 회귀 55건 및 Ruff 통과, 작업 트리 깨끗함(사용자 실행 결과). 승인 실행의 선행 감사에서 로거가 `None`이면 503으로 중단해 일회성 승인과 MCP 호출을 보존하도록 수정하고 회귀를 추가했다. Windows 재검증 전이며 감사 로거가 없는 임베디드 앱의 읽기·취소 및 비보호 계약은 변경하지 않았다.

2026-12-31 감사 로거 누락 회귀 Windows 확인: 승인/MCP pytest 22건 및 Ruff 통과, 작업 트리 깨끗함(사용자 실행 결과). 실행 완료 뒤 `tool_completed` 감사 저장이 실패하는 경우 이미 일어난 외부 호출을 되돌릴 수 없다. 기존 응답은 완료로 유지하고 재승인에서 같은 호출이 재실행되지 않는지 실패 주입 회귀를 추가했다. 선행 `approval_execution_started`는 기록되어야 하며, 완료 상태의 영속적인 별도 기록·복구는 아직 구현되지 않았다. 새 회귀 Windows 확인 전이다.

2026-12-31 Desktop MCP 검증 준비: 완료 감사 실패 회귀 Windows pytest 23건·Ruff 통과, 작업 트리 깨끗함(사용자 실행 결과). 격리 Desktop lifecycle 스크립트에 opt-in `-McpServerUrl`/`-McpToolName`을 추가했다. 명시한 깨끗한 HTTPS URL을 격리 MCP 설정에 쓰고 Desktop 사용자에게 해당 호스트 연결과 한 도구 실행 권한만 준다. 기본 harness 설정은 유지한다. 외부 서버의 안전성과 실제 GUI 승인/거절/재실행 결과는 검증하지 않았으며, Windows PowerShell 구문 확인과 테스트용 서버 확보가 남았다.

2026-12-31 Desktop MCP harness 구문 수정: 최초 Windows Parser에서 예상 외 `)`·`}` 세 건이 나왔고 287줄이 변경되는 잘못된 치환을 확인했다(사용자 실행 결과). 마지막 정상 원본에서 옵션 부분만 다시 구성해 변경량을 45줄로 줄였다. 새 커밋의 Windows Parser 재확인 전이므로 MCP GUI 테스트를 아직 진행하지 않는다.

2026-12-31 Desktop MCP harness 재검증: 사용자의 Windows PowerShell Parser 오류 0건, 기존 lifecycle `-SelfTest` 통과, 작업 트리 깨끗함. opt-in `-McpServerUrl`/`-McpToolName` 분기는 아직 실제 실행되지 않았다. 테스트 전용 공개 HTTPS MCP 서버가 설정되지 않아 Desktop GUI 승인 E2E 합격은 보류한다.

2026-12-31 Windows shell Job Object 구현 초안: `shell_exec`가 Windows에서 stdin 명령을 기다리는 부트스트랩을 시작하고, kill-on-close Job을 생성·연결한 뒤에만 명령을 전달하도록 변경했다. 할당 실패 시 명령을 전송하지 않고 프로세스·핸들을 정리한다. 타임아웃과 정상 종료 시 Job을 닫아 자손을 종료한다. Windows 전용 자손 지연 쓰기·할당 실패 회귀를 추가했으며 Linux Python AST 구문 검사만 통과했다. Windows pytest/Ruff와 실제 Win32 핸들 동작은 확인 전이다. 기존 별도 `subprocess_sandbox`는 아직 이 경로로 이관하지 않았다.

2026-12-31 Windows Job 회귀 첫 실행: 19 통과·8 실패, Ruff 통과. Python을 호출하는 명령들이 종료 코드 9009로 실패해, stdin을 통한 Python 부트스트랩 방식이 기존 shell 명령 계약을 깨는 것을 확인했다(사용자 Windows 결과). Windows 셸 자체를 `CREATE_SUSPENDED`로 시작하고 Job 할당 후 단일 기본 스레드를 재개하도록 변경했다. 재개 실패 기본 거부 회귀를 추가했다. Linux AST 구문 확인 통과, Windows 재검증 전이다. 수정 결과를 확인하기 전까지 보호 shell 경계를 합격으로 표시하지 않는다.

2027-01-01 Windows Job 재실행 결과: 사용자 Windows에서 shell 전체 pytest 20 통과·8 실패, Ruff 통과, 작업 트리 깨끗함. 8건이 모두 Python 명령의 9009 종료로 동일해 Job 자손 종료 계약은 아직 검증되지 않았다. `get_python_executable()`의 Windows 우선순위를 `python`으로 변경하고 해당 유닛 테스트를 추가했다. shell 회귀의 `_python_cmd`는 경로 탐색 대신 pytest 실행 중인 `sys.executable`을 사용한다. Windows 재검증 전이며 원인은 가설이다.

2027-01-01 Windows Job Python 실행 재검증 완료: 사용자 Windows에서 `tests/core/test_utils.py` 및 `tests/tools/test_shell_exec.py` 46 통과·2 건너뜀, Ruff 통과, 작업 트리 깨끗함. `sys.executable`로 실행한 테스트에서 Windows Job 정상 종료·타임아웃 뒤 자손 정리와 할당/재개 실패 기본 거부 회귀가 통과했다. 이 결과는 `shell_exec` 경로에 한정된다. 별도 `subprocess_sandbox`는 아직 POSIX `os.setsid`/`killpg`에 의존하며 Windows 종료 계약 확인이 남았다.

2027-01-01 `subprocess_sandbox` Windows 경계 초안: `run_sandboxed()`의 Windows 경로에서 일시 중지한 셸을 kill-on-close Job에 등록한 뒤 재개하고, 정상 종료·타임아웃·예외에서 Job 및 프로세스를 정리한다. Windows 실행에 필요한 기본 환경 변수를 전달하고, 기존 PID-only `kill_process_tree`는 Windows에서 최선 노력 정리로 분기했다. Windows 자손 지연 쓰기·할당 실패 테스트 및 기존 테스트 명령의 플랫폼 적응을 추가했다. 두 수정 파일의 Python AST와 88자 검사만 통과했으며 Windows pytest/Ruff는 아직 미검증이다.

2027-01-01 Windows sandbox 첫 대상 실행: 사용자 Windows에서 40 통과·2 실패, Ruff import 정렬 1건 실패, 작업 트리 깨끗함. `cd` 결과 `C:\\temp`와 임시 폴더 `C:\\Temp`의 대소문자 차이는 Windows 경로 비교를 정규화했다. Job 할당 실패 시 일시 중지된 셸은 Job 밖에 있어 `job.terminate()`로 종료되지 않고 5초 대기가 실패했다. 실패 정리에서 프로세스 핸들을 직접 `kill()`한 뒤 대기하도록 수정했다. 새 변경 Windows 재검증 전이다.

2027-01-01 스킬 실행 경로 점검: `src/openjarvis/skills/executor.py`의 manifest 단계는 직접 `subprocess.Popen`을 호출하지 않고 `ToolExecutor.execute(ToolCall)`로 위임한다. `SkillTool`도 이 실행기를 사용한다. 따라서 스킬 단계에 `shell_exec`가 지정되면 해당 보호 도구의 Windows Job 경계를 지나지만, 임의 도구 전체에 같은 종료 계약이 적용됐다는 뜻은 아니다. `docker_shell_exec`는 활성 Linux 작업 컨테이너에서만 `docker exec`로 실행하며 호스트 셸의 대체 경로가 아니다. `subprocess_sandbox` 수정의 Windows 재검증은 아직 기다리는 중이다.

2027-01-01 Windows sandbox 재검증: 사용자 Windows에서 `tests/security/test_subprocess_sandbox.py` 14건 모두 통과. Ruff는 테스트 파일 import 뒤 빈 줄 1건(I001)만 실패했고 해당 형식을 수정했다. 형식 수정 후 Windows Ruff 재확인 전이며, 작업 트리 확인 결과는 아직 받지 못했다. `shell_exec` 대상 46 통과·2 건너뜀은 별도 이전 실행 결과다.

2027-01-01 Windows sandbox 형식 최종 확인: 사용자 Windows에서 수정 후 `subprocess_sandbox.py` 및 테스트 Ruff 통과, 작업 트리 깨끗함. 바로 앞 Windows sandbox pytest 14건 통과와 함께 대상 경계를 확인했다. 기존 `shell_exec` 대상 46 통과·2 건너뜀도 확인됨. Desktop MCP 승인 GUI E2E는 서버 목록이 비어 있어 아직 실행되지 않았고, 전체 Phase 2.3.3 완료 판정은 남아 있다.

2027-01-01 보호 경로 CI 확대: Windows CI의 셸 대상에 `test_subprocess_sandbox.py`를 추가하고, MCP 승인·Connector/OAuth·SDK/CLI outbound·검색 및 서버 factory 경계 회귀를 별도 Windows 단계로 묶었다. 해당 CI는 `main` 푸시/PR에서 실행되므로 현재 feature 브랜치의 Windows CI 통과 결과는 없다. 범위 점검에서 스킬 manifest 실행은 `ToolExecutor`를 경유하지만 외부 스킬 소스 동기화(`git pull/clone`)와 `code_interpreter` 등 별도 subprocess 경로는 존재한다. 이들을 `shell_exec` Job 경계로 검증했다고 표시하지 않는다.

2027-01-01 Windows `code_interpreter` 자손 종료 초안: 기존 Windows `subprocess.run` 단독 실행을 일시 중지 Python 프로세스→Job 할당→재개→타임아웃/예외 정리로 변경했다. 정상 출력은 임시 파일로 읽고 민감한 호스트 환경은 기존 최소화에 Windows 실행 필수 변수만 추가했다. Job 할당·재개 실패 시 코드 실행 0건 회귀를 추가하고 Windows CI shell 경계 단계에 포함했다. Python AST 및 CI YAML 구문 확인 통과, Windows pytest/Ruff 전이다. AST 검증과 Job은 컨테이너 격리와 동일한 보안 경계가 아니다.

2027-01-01 Windows `code_interpreter` 대상 검증: 사용자 Windows에서 26건 통과, Ruff 통과, 작업 트리 깨끗함. Job 할당·재개 실패 0회 실행 회귀와 기존 정상·오류·타임아웃 계약을 포함한다. Windows CI 경계 단계는 워크플로 YAML 구문만 확인했으며 CI 실행 결과는 아직 없다.

2027-01-01 외부 스킬 소스 Git 호출 분류: `SourceResolver._sync_git_cache`의 `git pull/clone`은 CLI `jarvis skill install/sync/search/update`에서 resolver.sync()를 호출할 때 사용된다. 스킬 manifest 실행은 별도 `ToolExecutor` 경로다. 이 Git 호출은 현재 `OutboundNetworkPolicy`의 IP 고정 HTTP 전송을 경유하지 않고, 임의 HTTPS/SSH URL을 허용하는 generic GitHub source와 기존 원격 Git 설정을 사용한다. CLI 사용자가 명시적으로 시작하는 경로로 확인했지만 프로필별 네트워크 정책을 만족한다고 단정하지 않는다. 이번 조사에서 Git 동기화 코드는 변경하지 않았다.

2027-01-01 Phase 2.3.3 결합 회귀 러너: `scripts/test_phase233_protected.py`를 추가해 MCP/승인·Connector/OAuth·검색·SDK/CLI·감사 및 Windows Job 관련 27개 테스트 파일과 변경 경로 Ruff를 한 명령으로 실행한다. 실행마다 별도 pytest 임시/캐시 경로를 사용하고 테스트 실패 시 Ruff로 넘어가지 않는다. 파일 존재·Python AST·88자 검사 통과, Windows 실제 실행 전이다. Desktop MCP GUI E2E는 테스트 서버 응답 대기 중이다.

2027-01-01 Phase 2.3.3 결합 회귀 첫 실행: 사용자 Windows에서 518 통과·5 실패(서브테스트 12 통과), 작업 트리 깨끗함. 실패는 MCP discovery 승인 4건(2개 서브케이스 포함)과 chat 승인 1건이 모두 503을 반환한 경우로, 승인 선행 감사 필수 계약을 fixture가 충족하지 않았다. `test_mcp_discovery_approval.py`의 app state 및 `test_security_factory_wiring.py`의 chat SecurityContext에 감사 로거 mock을 추가하고 러너의 Ruff 대상에 두 fixture를 포함했다. 수정 후 Windows 재검증 전이며 런타임의 503 기본 거부는 유지한다.

2027-01-01 Phase 2.3.3 결합 회귀 재검증: 사용자 Windows에서 승인 fixture 대상 12 통과·서브테스트 2 통과, 이어 `scripts/test_phase233_protected.py` 전체 521 통과·서브테스트 14 통과 및 Ruff 통과, 작업 트리 깨끗함. 앞선 503 실패는 fixture 보완으로 해결됐고 제품의 선행 감사 실패 시 503 기본 거부 계약은 유지된다. 실제 Desktop MCP 승인 GUI E2E는 테스트 전용 공개 HTTPS MCP 서버와 안전한 도구가 없어 아직 미검증이다. Windows CI의 main 대상 실행 결과도 아직 확인하지 않았다.

2027-01-01 외부 스킬 Git 동기화 경계 초안: `SourceResolver._sync_git_cache`에서 plain HTTPS URL만 수용하고, 캐시의 `origin`이 요청 소스와 다르면 pull 전에 거부한다. Git clone/pull은 HTTPS 프로토콜만 허용하고 HTTP 리디렉션 및 credential helper를 끈다. 실패 시 기존 cache fallback 계약은 유지한다. 새로운 소스·origin·프로토콜 회귀를 추가했으며 Python AST만 통과했다. Windows pytest/Ruff 결과를 받기 전에는 합격으로 표시하지 않는다. 직접 Git 전송은 여전히 `OutboundNetworkPolicy`를 경유하지 않는다.

2027-01-01 외부 스킬 Git 첫 Windows 회귀: 46 통과·19 실패, Ruff I001 1건. 실패는 원격 주소 mock에 실제 줄바꿈 대신 리터럴 `\\n`이 붙어 HTTPS URL 검증에서 거부된 한 가지 fixture 원인이다. mock의 줄바꿈 표현과 base.py import 순서를 수정했다. 재검증 전이며 실제 Git 전송 경계 합격으로 표시하지 않는다.
