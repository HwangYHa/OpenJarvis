# Local-only 보안 정책

## 정책 목표

기본 운영은 개인 PC 안의 Ollama와 승인된 로컬 파일만 사용한다. 유료 AI API, 외부 모델, 자동 cloud fallback, 외부 검색/connector/telemetry 전송은 **기본 거부**다. 필요할 때만 UI에서 목적·전송 항목·기간을 보여 주고 세션 단위로 승인한다.

## 현재 코드에서 확인한 위험

- `engine/__init__.py`는 NIM을 항상 import/등록한다. `NIMEngine`의 기본 host는 `https://integrate.api.nvidia.com`이다.
- `discover_engines()`는 등록된 모든 엔진의 `health()`를 병렬 probe한다. 그러므로 `engine.default = "ollama"`라도 외부 NIM endpoint에 health/models 요청을 시도할 수 있다.
- `get_engine()`은 기본 엔진 불가 시 같은 local/cloud class를 우선하되, 후보가 없으면 경계를 넘어 fallback할 수 있다.
- `CapabilityPolicy` 기본은 `default_deny=False`다. 기존 policy가 없는 agent는 전 권한 허용이다.
- credential store와 BoundaryGuard는 존재하지만, BoundaryGuard 기본은 redact이며 전체 outbound egress를 차단하는 central enforcement는 아니다.

## 목표 정책

| 영역 | 기본 | 허용 조건 |
|---|---|---|
| inference | loopback Ollama만 | 명시 allowlisted local/LAN endpoint |
| model discovery | Ollama만 | profile이 enable한 engine만 |
| cloud/NIM/OpenAI/LiteLLM | disabled | one-shot approval + host/model allowlist |
| web search/connectors/MCP | disabled | 목적별 승인 및 tool/host allowlist |
| telemetry/analytics | local log only | export는 별도 승인 |
| file write/shell/CUA | deny | capability, root/command/app scope, user approval |
| secrets | OS credential store 또는 0600 store | log/prompt/export redaction, actual value 미표시 |

## 구현 원칙

1. 설정값 검증과 runtime enforcement를 모두 둔다. UI에서 숨기는 것만으로는 충분하지 않다.
2. `LocalOnlyPolicy`를 engine discovery, engine selection, HTTP/client factory, tool dispatch, MCP registration에 주입한다.
3. `CapabilityPolicy(default_deny=True)`를 Personal JARVIS profile의 기본으로 하고, agent 별 최소 grant를 선언한다.
4. outbound audit에는 destination, 정책 결정, data classification, hash/길이만 기록하고 payload/secret/대화 원문은 기록하지 않는다.
5. `endpoint_is_local_network()`은 DNS rebinding/프록시 우회 방어가 아니므로 실제 연결 직전의 IP/redirect/proxy 정책도 별도 검증한다.

## 검증

NIM/cloud model 목록, cloud fallback, web search, connector, telemetry export, MCP remote server를 fake endpoint로 각각 시도해 0 outbound request를 확인한다. Ollama loopback은 허용되어야 하며, policy override의 승인 만료 후 다시 차단되어야 한다.

## Phase 2 구현 결과

## Phase 2.1 구현 결과 (2026-12-14 KST)

## Phase 2.2 실제 Local-Only 검증

## Phase 2.3 approval API 경계

`GET /v1/security/approvals`는 action/reason/target/argument hash/expiry만
표시하고 원본 실행 인자는 노출하지 않는다. mutation endpoint는 trusted desktop
session authorizer가 없으면 동작하지 않는다. 이 fail-closed 상태는 임시 웹
API를 AI agent가 직접 호출해 자기 승인을 만드는 우회를 막는다.
실제 Ollama loopback에서 허용 모델 두 종만 순차 추론했다. OpenJarvis FastAPI
경로의 `/v1/models`는 `qwen3.5:9b`, `gpt-oss:20b`만 반환했고, 비허용 모델과
`/v1/cloud/reload`의 Local-Only 차단은 기존 단위 검증으로 유지된다. 외부 AI
endpoint에는 실제 요청하지 않았다.
- `OutboundNetworkPolicy`는 HTTP/HTTPS scheme, credential URL, capability,
  host allowlist, DNS 결과의 non-global IP, proxy 환경(`trust_env=False`),
  redirect hop을 검증한다. Local inference는 `127.0.0.1:11434`만 허용한다.
- 외부 AI(`external:api`)는 Local-Only에서 차단한다. 인터넷 읽기/검색은
  별도 capability와 명시적 approval flag가 모두 필요하다.
- Capability enum에 local inference, web/MCP, file delete, shell/process,
  screen/computer, secret/system/export/IoT 권한을 추가했고 개인 기본값은
  default-deny이다. 기본 grant는 memory read/write와 local inference뿐이다.
- 위험 tool은 인자 canonical hash와 action에 바인딩된 one-shot approval을
  요구할 수 있고, 인자가 달라지면 approval은 무효화된다. UI/API bridge가
  없는 호출은 fail-closed이다.
- 파일 정책은 `J:/Workspace` root 밖, UNC, ADS, sensitive 파일을 차단한다.
  EmergencyStop은 신규 tool 작업을 막고 등록된 OpenJarvis subprocess만
  terminate한다.
- MCP HTTP transport는 broker가 주입된 serve 경로에서 proxy를 쓰지 않고
  `mcp:connect` 정책을 재검증한다. 레거시 connector의 직접 HTTP 호출은
  아직 broker로 모두 이전되지 않았다.

제한: Python HTTP broker는 네이티브 DLL, 별도 브라우저, 이미 실행된 외부
프로세스의 통신을 강제할 수 없다. Windows 방화벽/격리 정책은 변경하지 않았으며,
이 경로는 향후 OS 수준 sandbox 과제다.
- `LocalOnlyPolicy`와 `LocalOnlyEngine`을 추가했다. hosted engine key(`nim`, `cloud`, `litellm`, `gemma_cpp`)는 생성·health probe·모델 조회 전에 거부한다.
- `setup_security()`가 모든 보안 구성 engine을 wrapper로 감싼다. 따라서 CLI/serve/system/agent가 이 표준 security wiring을 쓰는 경우 generation과 stream도 모델 allowlist를 우회할 수 없다.
- `/v1/chat/completions`는 forbidden model에 403을 반환하고, `/v1/models`는 allowlist 밖 model을 숨긴다.
- 모델 추론 정책과 일반 `network:fetch` capability는 분리했다. 이번 변경은 웹 검색을 제거하지 않는다.

남은 범위: 일반 HTTP client, redirect/proxy, MCP/connector, telemetry exporter에 대한 중앙 egress broker는 아직 구현하지 않았다. capability의 personal default-deny profile과 승인 UI도 다음 단위다.
## Secure Bootstrap IPC (2026-12-15 KST)

- Desktop Rust parent는 고유 Windows Named Pipe의 첫 인스턴스를 만들고, Python 자식 PID와 연결된 pipe client PID를 비교한다.
- 256-bit proof는 자식의 상속 stdin으로 단 한 번 전달한다. 명령행, 환경 변수, HTTP, WebView 및 로그에는 넣지 않는다.
- HMAC-SHA256 challenge-response는 protocol version, instance ID, nonce에 바인딩되며 frame은 4 KiB, 연결/응답은 5초로 제한된다.
- 인증 뒤에만 Python이 메모리 기반 Trusted UI session을 보호된 pipe로 Rust에 전달한다. bootstrap 실패에는 승인 세션을 만들지 않으며 일반 채팅은 유지한다.
- `CreateNamedPipeW`에 현재 process token 사용자 SID, `SYSTEM`, `Administrators`만 허용하는 protected DACL을 적용했다. `Everyone` 및 `Anonymous` ACE는 없으며 remote client를 거부하고 handle 상속도 끈다. Security descriptor는 pipe 생성 직후 `LocalFree`로 해제한다.
- 실제 Windows `cargo test`에서 Rust parent와 분리된 Python child의 정상 handshake 및 forged HMAC 거부를 확인했다. venv/uv launcher가 Python을 재실행하는 경우에는 pipe client PID가 Rust가 시작한 root child의 최대 32단계 후손인지 Toolhelp snapshot으로 확인한다.

## Desktop approval IPC boundary (2026-12-15 KST)

- 일반 `main` WebView는 approval decision command를 실행할 수 없다. Rust command는 caller window label이 `approval`인지 확인하고, request ID도 32자리 hex로 검증한다.
- session/token/CSRF/proof는 Rust memory에만 두며 React에는 전달하지 않는다. Rust만 fixed loopback `/v1/security/approvals` endpoint에 no-proxy, 5초 timeout으로 metadata/결정을 중계한다.
- approval 목록도 trusted session이 없으면 HTTP 403으로 fail-closed 한다. 이 창은 사용자 존재를 암호학적으로 증명하지 않으므로 native confirmation 및 Computer Use exclusion은 후속 hardening 항목이다.

- 2026-12-15 격리 실행 검증에서는 approval-bound ToolExecutor가 승인된 harmless write만 수행하고, replay·취소·변조·Emergency Stop에서는 실행 전 차단됨을 확인했다. Native confirmation dialog는 아직 구현되지 않았으므로 이 검증을 실제 사용자 승인으로 해석하지 않는다.
