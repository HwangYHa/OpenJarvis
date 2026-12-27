# 아키텍처 및 확장 경계

## 현재 요청 흐름

```text
React/Tauri 또는 CLI
        -> FastAPI / server routes
        -> agent / workflow / scheduler
        -> engine discovery -> Ollama 또는 기타 engine
        -> tool dispatch -> capability/security/sandbox
        -> memory, traces, telemetry, sessions
```

Rust workspace는 `openjarvis-security`, `openjarvis-engine`, `openjarvis-workflow`, `openjarvis-tools`, `openjarvis-sessions` 등을 제공하고 Python에서 선택적으로 사용한다. Rust가 없을 때 일부 Python fallback이 존재하므로, security-critical 모드는 Rust 확장 사용 여부를 진단에서 명확히 표시해야 한다.

## 재사용 대상

| 기능 | 주된 경로 | 판단 |
|---|---|---|
| Ollama 추론 | `engine/ollama.py`, `engine/_discovery.py` | 재사용 |
| 다중 엔진 모델 소유권 | `engine/multi.py` | local-only 필터 추가 후 재사용 |
| CLI/serve/GUI lifecycle | `cli`, `server`, `frontend` | 재사용 및 Windows 회귀 보강 |
| 작업 실행/상태 | `agents`, `workflow`, `scheduler`, `sessions` | 체크포인트 계약 확장 |
| capability·비밀·경계 검사 | `security/capabilities.py`, `boundary.py`, `core/credentials.py` | default-deny/egress로 강화 |
| 파일·명령 sandbox | `sandbox`, `security/subprocess_sandbox.py` | CUA worker에도 적용 |
| memory/RAG | `memory`, `tools.storage` | 경로·TTL·삭제 UI 추가 |

## 신규 권장 컴포넌트

1. `LocalOnlyPolicy`: engine, URL, MCP server, connector, telemetry exporter를 한 곳에서 판정한다.
2. `EgressBroker`: loopback/Ollama만 기본 허용하고 외부 DNS/HTTP를 deny한다. 코드의 `endpoint_is_local_network()`은 분류 유틸일 뿐 강제 지점이 아니다.
3. `Windows CUA Worker`: 메인 프로세스와 분리된 저권한 프로세스. action schema, 창/앱 allowlist, DPI-aware 관찰, 취소 token, 감사 저널을 가진다.
4. `Action Verifier`: API 결과→UI Automation tree→화면 기반 순서로 실행 결과를 독립 확인한다.
5. `Operation Journal`: intent, 승인, effect, observation, retry key, 종료 상태를 append-only로 기록한다. 재시도는 idempotency key가 있는 동작만 허용한다.

## CUA 보안 흐름

```text
Plan -> policy classification -> user approval -> worker action
     -> observation/verifier -> journal -> replan or stop
```

UAC secure desktop, CAPTCHA, 비밀번호/OTP 입력, 관리자 권한 상승, 대량 삭제/송금/공개 전송은 자동 우회하거나 자동 실행하지 않는다.

## 파일 경계

`J:\Data`, `J:\Memory`, `J:\Workspace`, `J:\Logs`는 런타임 별 allowlist root로 선언한다. 소스(`J:\OpenJarvis`)는 개발 모드만 write 가능, 백업(`D:\OpenJarvis_Backup`)은 별도 승인된 backup worker만 write 가능하게 설계한다. 환경변수나 사용자 홈에 있는 기존 자격 증명은 자동 import하지 않는다.

## Phase 2.1 보안 실행 경계

`setup_security()` → `SecurityContext`가 LocalOnly engine, default-deny
CapabilityPolicy, OutboundNetworkPolicy, FileAccessPolicy, ApprovalManager,
EmergencyStop을 만든다. ToolExecutor와 MCP transport는 이 context를 명시적으로
주입받아야 한다. 전역 HTTP monkey patch는 우회·호환성 위험 때문에 사용하지 않는다.

`Ollama(loopback)`은 `local:inference`, 일반 웹은 `web:read`/`internet:search`,
외부 API는 `external:api`, MCP는 `mcp:connect`로 분리한다. 모델 출력은 권한을
변경하지 않으며 approval token은 신뢰된 UI/API bridge만 발급한다.
## Desktop trusted-session bootstrap (2026-12-15 KST)

`Tauri Rust parent -> inherited stdin proof -> Python child -> Windows Named Pipe -> Rust parent` 순서로 bootstrap한다. Rust는 세션 token/CSRF를 메모리에만 보관하며 WebView command로 노출하지 않는다. Python `jarvis serve`는 `--desktop-bootstrap-pipe`가 있을 때만 handshake를 수행하고 `SecurityContext.ui_sessions`에서 생성한 session을 pipe에 보낸다. API app은 CLI가 이미 만든 approval manager/session manager를 그대로 받아 중복 인스턴스를 만들지 않는다.

Pipe 생성은 Rust가 수행한다. `CreateNamedPipeW`는 protected SDDL DACL, 첫 instance, asynchronous I/O, byte mode, remote-client reject, non-inheritable handle을 사용한다. CNG proof와 HMAC은 SID ACL이나 동일 사용자 process-tree 검증을 대체하지 않으며 모두 필요한 경계다.

Desktop main window는 `open_approval_window`만 요청한다. 별도 `approval` window의 React panel은 `approval_session_status`, `approval_list`, `approval_decide`, `approval_cancel` IPC만 호출하며, Rust가 caller-window 검사와 loopback broker를 수행한다.

Tool execution은 GUI가 직접 수행하지 않는다. GUI/Rust broker의 결정 뒤에도 Python `ToolExecutor`가 capability, emergency stop, action·argument hash 일치 및 one-shot consume을 다시 확인한다.
