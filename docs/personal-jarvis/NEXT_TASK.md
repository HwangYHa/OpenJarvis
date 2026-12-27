# 다음 작업: P0-1 Local-only 기준선 구현 준비

## 목적

Ollama를 선택했을 때 외부 엔진 탐색·cloud fallback·외부 tool egress가 발생하지 않는 실행 profile을 구현한다. 이 작업은 P0 중 J-02/J-03과 테스트 안정화의 선행조건이다.

## 시작 전 확인

1. 활성 사용자 config의 **비밀을 제외한** engine/model/tool 관련 값만 별도 redacted snapshot으로 수집한다.
2. `jarvis doctor`, `/health`, Ollama model list를 격리 log에 기록한다.
3. 현재 Python 3.12 venv와 Node 22.23.5를 사용해 한 파일씩 targeted test baseline을 만든다.

## 첫 구현 단위

- local-only configuration schema/profile을 추가한다.
- discovery가 profile에서 허용한 engine만 instantiate/probe하도록 만든다.
- default engine 장애 시 외부 경계 fallback을 금지한다.
- remote HTTP/MCP/tool dispatch를 policy broker에서 deny한다.
- NIM/cloud/web search가 fake remote endpoint에 요청하지 않는 regression test를 만든다.

## 합격 기준

- Ollama loopback chat/model list는 정상이다.
- NIM, cloud, LiteLLM, web search, connector, telemetry export의 fake remote endpoint 수신 횟수는 0이다.
- policy가 거부한 이유가 CLI/API/UI에 안전하게 표시된다.
- unit + Windows-local slice는 timeout과 잔존 자식 프로세스 없이 종료한다.

## 이후 순서

ARM64와 Hub 테스트에 bounded timeout/cleanup을 적용하고 marker lane을 정리한 뒤, read-only Windows CUA observer(J-04)를 구현한다.

## Phase 2 후속 우선순위

1. central `OutboundNetworkPolicy`를 HTTP client factory, redirect/proxy 검사, MCP/connector/telemetry egress에 연결한다. 외부 AI 차단의 현재 범위는 engine path다.
2. personal profile용 default-deny capability policy와 파일 root/shell allowlist, 승인/audit UI를 구현한다.
3. 실제 Ollama를 호출하지 않는 fake-server integration을 확장한 뒤, 사용자 승인 하에 qwen3.5:9b와 gpt-oss:20b smoke를 각각 단독 실행한다.
4. daemon/checkpoint/SQLite/scheduler 실패는 저장된 node id 또는 제한된 개별 재현부터 진행한다.

## Phase 2.1 이후 우선 작업

## Phase 2.2 이후

## Phase 2.3 이후

1. Tauri/React desktop session 인증자를 `approval_ui_authorizer`에 안전하게
   주입하고 approval panel을 구현한다. 단순 loopback/header 인증은 사용하지 않는다.
2. structured audit schema에 approval decision, emergency stop, process 결과를
   redacted form으로 기록한다.
3. standalone server의 별도 포트 E2E와 GUI E2E는 trusted UI bridge 이후 수행한다.
1. 실제 OpenJarvis standalone server(비충돌 테스트 포트) 및 GUI 채팅 E2E.
2. approval_routes와 Phase 2.1 argument-bound ApprovalManager를 통합하고 UI에
   action/reason/target/risk/expiry를 표시한다.
3. Connector/OAuth의 직접 HTTP 호출을 broker로 단계 이전하고 structured audit을 연결한다.
1. Ollama service readiness 원인(로그/모델 저장소 ACL)을 운영자 승인 하에
   진단하고, qwen3.5:9b → gpt-oss:20b 순차 E2E를 재실행한다.
2. Connector/OAuth/web search의 직접 httpx 호출을 `OutboundNetworkPolicy`
   client로 이전하고 redirect/retry/cancel audit을 연결한다.
3. API/UI가 ApprovalRequest의 action, reason, target, risk, external-transfer
   정보를 표시·결정하도록 만들고 ToolExecutor에 trusted bridge를 주입한다.
4. managed subprocess registry를 실제 shell/process launcher와 scheduler에
   연결하고 Windows job object 격리를 검토한다.
## 다음 우선 작업: Desktop 승인 소비 경계 검증

1. Rust 메모리 세션을 승인 전용 native UI bridge로 제한적으로 전달하되 WebView/Agent에는 노출하지 않는다.
2. bootstrap session 만료·backend 재시작 폐기·Emergency Stop 시 승인 소비 차단을 실제 desktop lifecycle에서 검증한다.
3. protocol mismatch, replay, oversized/partial frame, timeout, child/parent 강제 종료를 Rust transport E2E로 확대한다.
4. 다른 Windows 사용자 SID에서 DACL 거부를 검증할 수 있는 격리 test account/job-object harness를 준비한다.

5. 실제 Tauri Desktop에서 approval window만 command를 호출하는지, session expiry/restart/Emergency Stop이 approve/consume을 차단하는지 격리 backend로 E2E 검증한다.
6. 고위험 요청 native confirmation과 Computer Use approval-window exclusion은 사용자 상호작용이 필요한 별도 단계로 구현한다.

7. 별도 포트·임시 config/data path로 Tauri backend lifecycle harness를 만들고 bootstrap→session→approval window→approve/deny→restart/session revoke를 E2E로 검증한다. 이 단계는 운영 Ollama/backend와 분리한다.

## 다음 작업: Desktop lifecycle harness

1. `J:\Tests\DesktopLifecycle` 아래에 매 실행마다 새 root와 비점유 port를 만들고 `OPENJARVIS_DESKTOP_PROFILE=test`으로 Tauri가 관리하는 Python child만 실행하는 harness를 작성한다.
2. bootstrap 성공·실패, readiness, backend 재시작 뒤 session 폐기, approval fail-closed, child 종료 및 격리 Config/Data/Workspace/Logs 사용을 실제 Windows E2E로 검증한다.
3. 운영 `J:\Data`, `J:\Workspace`, `J:\Logs`, 기존 Ollama 및 기존 backend에는 연결하거나 종료하지 않는다.

## Lifecycle Harness 재실행 조건

1. 사용자가 관리하는 Ollama를 `127.0.0.1:11434`에서 준비한 뒤 `powershell -ExecutionPolicy Bypass -File .\scripts\test-desktop-lifecycle.ps1 -TimeoutSeconds 300`을 실행한다. harness는 Ollama를 시작·종료하지 않는다.
2. 성공 시 dynamic port health, `/v1/models` allowlist, 비밀 비노출 bootstrap status, unauthenticated approval fail-closed, test child 정리까지 확인한다.
3. 다음 확장 단계에서 Desktop 재시작 뒤 새 bootstrap/session 발급 및 이전 session/미소비 approval 무효화를 native approval IPC 경계에서 E2E로 검증한다.

## Desktop boot 미해결 진단

1. test-only boot stage를 Ollama 준비·모델 조회·uv sync 전후까지 세분화하여 `inference_config_loaded` 이후 backend child가 생성되지 않는 실제 blocking 지점을 확정한다.
2. 확정 전에는 health timeout을 성공으로 처리하지 않으며, test root의 backend stderr와 lifecycle-result.json만 사용해 원인을 기록한다.

## Runtime 재사용 E2E 재개 조건

1. 사용자가 관리하는 Ollama가 `127.0.0.1:11434/api/version`과 `/api/tags`에 응답하는 상태에서 harness를 재실행한다. harness는 Ollama를 시작하거나 종료하지 않는다.
2. 다음 실행에서 `runtime_validation_completed` → `backend_spawn_started` → `backend_child_spawned` marker와 `/health`를 확인한다. 실패 시 새 Run ID의 Results/backend stderr만 사용한다.

## Desktop production port 사용

AutoSellerAI와 8000 충돌을 피하려면 OpenJarvis Desktop을 시작하는 사용자 프로세스에만 `OPENJARVIS_DESKTOP_BACKEND_PORT=18080`을 설정한다. 기본 8000을 사용하는 기존 설정은 변경하지 않는다.

## 다음 작업: 사용자 직접 Tool Approval E2E

1. 최신 Desktop을 `-InteractiveApproval` lifecycle harness로 시작하고, 격리 Workspace 안에 `approval-test.txt`를 생성하도록 관리형 Agent에 요청한다.
2. dedicated approval window의 action·purpose·target·expiry를 검토하고 Approve, Deny, Cancel을 각각 직접 검증한다. Native dialog 확인 뒤 승인된 요청이 한 번만 실행되는지 파일과 Audit DB로 확인한다.
3. Backend 재시작·Emergency Stop 이후 이전 pending approval이 실행되지 않는 실제 GUI E2E를 별도 Run ID에서 검증한다. 자동 승인 API나 브라우저 기반 privileged token을 추가하지 않는다.
## 즉시 다음 작업: Chat-to-Tool 사용자 E2E

1. 사용자가 현재 실행 중인 Desktop을 직접 종료한 뒤, `powershell -ExecutionPolicy Bypass -File .\scripts\test-desktop-lifecycle.ps1 -InteractiveApproval -TimeoutSeconds 300`로 새 격리 Desktop을 시작한다. 스크립트가 출력하는 실제 Workspace 경로를 사용한다. `<Workspace>` placeholder는 유효한 경로가 아니며 명시적 입력 오류로 차단된다.
2. Chat에 다음과 같이 요청한다: `J:\Tests\DesktopLifecycle\<RunID>\Workspace\approval-test.txt 파일에 OpenJarvis approval E2E success라는 내용을 써 주세요. 승인 전에는 완료라고 표시하지 말고 승인 대기 상태를 알려 주세요.`
3. 승인 전 file 미생성, Security approvals 창의 target/tool/expiry, Native Confirmation을 확인한 뒤 사용자가 Approve once를 직접 누른다. 승인 후 파일 1회 생성, approval panel의 `completed`, 격리 audit DB의 실행 이벤트를 확인한다. 별도 파일명으로 Deny와 Cancel을 검증하고 두 경우 모두 미생성이어야 한다.
4. 사용자 클릭이 필요한 Native Confirmation/GUI E2E는 현재 미검증으로 유지한다. 이전 GUI 런에서 본 LLM의 파일 생성 성공 문구는 실행 증거가 아니므로 성공 처리하지 않는다.
## 즉시 다음 작업: Pending Approval 실제 Desktop 재검증

자동 재시작 검증과 격리 Desktop 보안 승인 창 열기가 각각 통과했다. 최신 Desktop은 메인 화면에 Security approvals 버튼이 있으며 pending_approval을 받아도 창을 연다. Ollama가 준비된 환경에서 새 파일명으로 인증 목록의 승인 ID와 실제 사용자 승인 결과를 확인한다.

1. Ollama가 `http://127.0.0.1:11434/api/version`에 응답하는지 확인하고 최신 Desktop 바이너리를 사용한다. `-VerifyApprovalWindow`를 추가하면 격리 Harness가 창 표시와 인증 목록 로드를 검사한다.
2. `J:\OpenJarvis`에서 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-desktop-lifecycle.ps1 -InteractiveApproval -TimeoutSeconds 300`을 실행한다. 기존 Desktop이나 격리 Backend가 실행 중이면 해당 창을 정상 종료한 뒤 다시 실행한다.
3. Chat에서 `approval-test.txt`에 `OpenJarvis approval E2E success`를 쓰도록 요청한다. 승인 전 파일이 없는지, Chat 도구 로그와 Security approvals의 Approval ID가 같은지 확인한다. 사용자가 Approve와 Native Confirmation을 누른 뒤 `completed` 및 격리 Workspace의 실제 파일을 확인한다.
4. 거절과 취소는 별도 파일명으로 검증한다. 사용자 확인이 끝나면 Harness 터미널에서 Enter를 눌러 종료 절차를 진행하고 결과 JSON과 격리 감사 기록을 확인한다.

## Desktop 승인 세션 만료 후속 검증

- `powershell.exe -NoProfile -File .\scripts\test-desktop-lifecycle.ps1 -VerifyApprovalSessionExpiry -TimeoutSeconds 90`로 20초 실시간 만료, 동일 Backend에서 인증 목록 복구, 재시작과 프로세스 정리를 재현할 수 있다.
- 만료 이후 실제 사용자 결정까지 확인해야 하면 별도 격리 GUI 실행에서 서로 다른 파일명으로 거절·취소를 검증한다. 격리 API에서 ToolExecutor 재호출과 파일 미생성은 이미 확인했다.

## Phase 2.3.3 후속 작업

1. News/RSS에 적용한 목적지 판정과 감사 형식을 재사용해 OAuth `_exchange_token`의 고정 토큰 엔드포인트를 이관한다. 자격 증명 POST의 목적지와 TLS를 고정하고 리디렉션에서 요청이 재전송되지 않도록 확인한다. 그 뒤 Google과 Strava의 갱신 경로를 통합한다.
2. Web Search의 직접 URL 읽기와 제공자 검색을 각각 이관한다. 외부 추출 서비스에 URL을 전달하거나 SDK로 fallback하는 경우도 기존 capability와 승인 계약을 적용해 검증한다.
3. 동적 MCP HTTP 탐색에 같은 앱의 정책을 연결하고 CLI serve와 동일한 승인 경계를 검증한다. MCP 로더 mock 3건은 정책 인자를 명시적으로 검증하도록 갱신했고, News/RSS·Local-Only를 포함한 확대 회귀는 159 통과, 실패·Skip 0이었다.

## 보호된 RSS 사용

- `security.capabilities.policy_path`가 가리키는 정책의 `agents` 목록에서 `desktop`에 승인할 피드 호스트를 `pattern`으로 하는 `web:read`를 부여한다. 시간당 예약이 필요한 경우 같은 호스트에 대해 `rss:scheduler`에도 `web:read`를 부여한다. 기존 정책 항목에 필요한 부여만 합친다.
- Desktop의 Data Sources에서 피드 등록 또는 Sync Now를 요청하고, 표시된 ID를 Security approvals에서 확인한다. 예약은 등록 시 24시간 옵션을 명시적으로 선택한다. Backend 재시작이나 만료 이후에는 피드를 재승인한다.
