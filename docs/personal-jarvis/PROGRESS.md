# 진행표

갱신일: 2026-12-07 (KST)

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
