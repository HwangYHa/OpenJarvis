# 다음 작업: Phase 2.3.3 HTTP 경계 종료 조건

최신 요약 (2026-12-30 KST): MCP 탐색 승인과 메타데이터 표시까지 구현·대상 검증했다. 직접 HTTP가 남은 Connector 8종은 보호 REST에서 기본 거부로 묶는 중이다. Phase 2.3.3 완료 전 CLI·예약 실행·기타 Connector/OAuth/SDK 호출의 우회 여부와 MCP 도구 실행의 독립 승인 계약을 확인한다. 이후 Phase 2.3.4 감사/Windows Job Object와 Phase 2.3.5 보안 최종 검증으로 넘어간다.

2026-12-29 추가: 서버 동적 MCP 기본 거부의 Windows pytest 47건, Ruff와 `git diff --check`가 통과했다. 다음 변경은 정책 적용 MCP POST를 중앙 IP 고정 전송으로 교체한다. Windows 대상 회귀가 통과하면 URL·호스트·자격증명 해시·MCP 서버와 도구 범위를 바인딩한 Trusted Desktop 승인 재개 계약을 설계한다. 그 전에는 외부 MCP를 활성화하지 않는다.

2026-12-29 추가: 중앙 IP 고정 MCP 전송의 Windows pytest 56건, Ruff와 `git diff --check`가 통과했다. 다음은 동적 탐색에서 앱 소유 OutboundNetworkPolicy가 빠진 경우 HTTP 전송을 생성하지 않는 기본 거부 회귀다. 이후 서버 설정과 사용자 권한에 바인딩한 승인 재개 및 각 도구 호출 권한을 설계한다. 현재 외부 MCP 활성화는 허용하지 않는다.

## 이전 작업 계획 (기록)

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

중앙 `OutboundNetworkPolicy.request()`는 검증한 공개 IP로 연결하고 OAuth 자격 증명 리디렉션을 거부한다. 보안 정책이 주입된 REST callback의 `_exchange_token`은 이제 Trusted Desktop 승인 뒤 중앙 전송을 사용한다. `connector:oauth` 권한은 승인 사용자 ID와 공급자 토큰 호스트에 명시적으로 부여해야 한다. 기존 직접 실행/비보안 임베디드 경로 및 자동 갱신은 아직 이관되지 않았다.

1. Windows 작업 트리에서 정책 적용 REST callback의 대상 회귀와 Ruff를 실행하고, 실제 Desktop의 OAuth 승인 UX를 별도 격리 계정으로 검증한다. 다음 이관은 Google과 Strava의 자동 갱신이다. 자동 갱신은 기존 승인 만료/재시작 정책과 별도의 갱신 권한 범위를 정의한 뒤 연결한다.
   Gmail의 `refresh_google_token`은 승인된 Google 계정의 24시간 메모리 권한으로 첫 이관했다. 다음 순서는 `google_auth.refresh_access_token`을 사용하는 Drive/Calendar/Contacts/Tasks의 동일 경계 연결, Strava 갱신 호출자 유무 확인, 모든 Connector 데이터 API의 직접 HTTP 호출 이관이다. Windows 대상 회귀와 Ruff, 실제 OAuth 제공자 테스트는 아직 필요하다.
   Google 공용 `call_with_refresh`의 네 Connector 호출부에도 같은 승인 권한 전달을 추가했다. Windows 대상 회귀와 Ruff를 우선 확인한다. 다음 범위는 실제 서비스 데이터 API의 직접 GET/POST, Strava 갱신 함수의 미사용 여부 및 CLI OAuth 경로다. 사용자 자격 증명으로 실서비스를 호출하지 않는다.
   Windows의 공용 갱신 회귀 29건과 Ruff가 통과했다. Google Tasks 데이터 조회의 키워드 `params` 계약 수정 후 대상 회귀 20건이 통과했다. 다음 Drive 목록·문서 export GET 패치의 Windows 대상 회귀와 Ruff를 실행한다. 그 후 Calendar/Contacts/Gmail 데이터 API의 직접 HTTP 호출을 순차 이관한다. 기존 테스트 계정/실제 Google 서비스는 호출하지 않는다.
   Drive 데이터 API 대상 회귀 15건·Ruff가 Windows에서 통과했다. Calendar 동기화의 GET을 승인·중앙 전송에 연결하고 초대 수락/거절 PATCH를 정책 주입 시 차단했다. Calendar 대상 회귀·Ruff를 Windows에서 검증한 다음 초대 변경용 별도 승인 계약을 설계하고 Contacts/Gmail 데이터 API를 이관한다.
   Calendar 조회 대상 회귀 15건·Ruff가 Windows에서 통과했다. 초대 수락·거절 전용 승인과 `web:write` 중앙 PATCH 패치의 Windows 대상 회귀·Ruff를 확인한다. 그 다음 실제 Desktop 사용자 승인을 격리 계정으로 한 번 검증하고 Contacts/Gmail 데이터 API를 이관한다. 기존 ProactiveAgent 텍스트 승인 경로는 신뢰된 Desktop 세션이 아니므로 Calendar 변경을 차단한다.
   Calendar 초대 변경 승인 대상 회귀 33건·Ruff가 Windows에서 통과했다. 실제 Google 초대 변경은 미검증이다. Contacts People API GET·승인 패치의 Windows 대상 회귀·Ruff를 확인하고, 이어 Gmail 데이터 API를 이관한다. GUI와 실제 Google 계정 검증은 별도 격리 단계에서만 수행한다.
   Contacts 데이터 조회 대상 회귀 14건·Ruff가 Windows에서 통과했다. Gmail 목록·본문 조회와 quota 재시도 전 승인 검사를 연결한 패치의 Windows 회귀·Ruff를 확인한다. 다음은 Gmail 보관·휴지통 별도 승인 경계, Web Search와 MCP 동적 탐색이다. 실제 Google 계정과 운영 메일은 사용하지 않는다.
   Gmail 데이터 조회 대상 회귀 43건·Ruff가 Windows에서 통과했다. Gmail 보관·휴지통 일회성 승인과 중앙 `web:write` POST 패치의 Windows 대상 회귀·Ruff를 확인한다. 그 다음 Web Search와 MCP 동적 탐색의 외부 경계를 조사한다. 운영 메일·실제 Google 계정 및 GUI 클릭은 별도 격리 승인 없이는 시험하지 않는다.
2. Web Search의 직접 URL 읽기와 제공자 검색을 각각 이관한다. 외부 추출 서비스에 URL을 전달하거나 SDK로 fallback하는 경우도 기존 capability와 승인 계약을 적용해 검증한다.
3. 동적 MCP HTTP 탐색에 같은 앱의 정책을 연결하고 CLI serve와 동일한 승인 경계를 검증한다. MCP 로더 mock 3건은 정책 인자를 명시적으로 검증하도록 갱신했고, News/RSS·Local-Only를 포함한 확대 회귀는 159 통과, 실패·Skip 0이었다.

## Web Search 다음 구현 단위 (2026-12-28 KST)

1. `jarvis serve`가 만든 `WebSearchTool`에 현재 `SecurityContext`를 주입한다. 서버 측 일회성 승인 continuation과 사용자·호스트별 `internet:search` 또는 `web:read` 권한을 먼저 연결한다. 모델 입력의 승인 ID나 `allow_external` 값은 신뢰하지 않는다.
2. URL 읽기는 처음 목적지뿐 아니라 각 리디렉션에서 목적지·DNS를 다시 승인 범위와 대조하고 검증 IP로 연결한다. You.com/Firecrawl의 외부 URL 추출은 추출 공급자와 전달 URL을 모두 승인 대상으로 바인딩한다.
3. 검색 제공자 You.com·Serply·Firecrawl을 중앙 전송으로 옮기고, Tavily·DDGS SDK fallback은 브로커로 대체하거나 보안 프로필에서 요청 전에 차단한다. 승인 실패 또는 정책 거부를 fallback으로 삼지 않는다.
4. URL 자격 증명, 사설 DNS, 프록시 변수, 리디렉션, 허용 목록 밖 호스트, 공급자 오류 및 승인 취소를 모의 전송과 구조화 감사 로그로 확인한다. 현재 Gmail 보관·휴지통 Windows 회귀·Ruff 결과도 아직 받아야 한다.

### You.com 첫 보호 경로 검증 후

- 기본 You.com 검색의 Trusted Desktop 승인·`internet:search`·중앙 전송 패치는 격리 단위 테스트까지 작성했다. Windows에서 새 보호 경로와 기존 Web Search·serve 도구·승인 API 회귀, Ruff 및 `git diff --check`를 실행한다. 기존 GUI나 운영 Ollama/외부 검색 API는 사용하지 않는다.
- 정책 사용 시 에이전트 실행에는 기존 `network:fetch` 권한이, 승인하는 Desktop 사용자에게는 `api.you.com` 대상 `internet:search` 권한이 각각 필요하다. 승인 목록에 표시된 쿼리·결과 수를 확인해야 한다. 보안 설정에 별도 `network_allowlist`가 있으면 `api.you.com`도 포함한다.
- 다음 구현은 직접 URL 읽기의 전체 리디렉션/호스트 승인과 You.com·Firecrawl 추출 서비스로 원본 URL을 보내는 별도 전송 승인이다. 이후 Serply·Firecrawl 검색을 중앙 전송으로 옮기고 Tavily·DDGS의 SDK 전송을 브로커로 교체한다. 현재 보호된 도구는 이 미이관 경로를 요청 전에 차단한다.

### 직접 URL 읽기 첫 보호 경로 검증 후

- 직접 URL 읽기는 정확한 URL 일회성 승인과 `web:read`를 통과한 뒤 중앙의 IP 고정 GET을 이용한다. 현재 리디렉션은 자동 추적하지 않는다. HTML/PDF 처리와 미승인·사설 DNS·허용 목록 밖·URL 자격 증명 차단의 Windows 대상 회귀와 Ruff를 확인한다.
- 보안 정책에 `network_allowlist`가 있다면 읽을 최종 호스트도 포함하고 Desktop 사용자에게 호스트별 `web:read`, agent에게 기존 `network:fetch`를 부여한다. URL의 쿼리는 사용자에게 표시되는 승인 대상에 포함된다. 운영 브라우징과 GUI 클릭 검증은 별도의 안전한 격리 환경에서 진행한다.
- 다음 구현은 외부 URL 추출 서비스로 원본 URL을 전송하는 별도 승인과 제공자별 검색 브로커, 그리고 리디렉션 호스트별 독립 승인 UX다. Tavily·DDGS SDK fallback은 보호된 실행에서 계속 차단한다.

### Serply 검색 첫 보호 경로 검증 후

- 직접 URL 읽기의 Windows 대상 회귀 136건과 Ruff가 통과했다. Serply 검색 패치의 Windows 대상 회귀와 Ruff를 확인한다. `api.serply.io`에 대한 승인 사용자의 `internet:search`, agent의 `network:fetch`와 중앙 `network_allowlist`(설정된 경우)가 필요하다. 기존 운영 API 키와 실제 검색 서비스는 테스트에 사용하지 않는다.
- 다음으로 Firecrawl의 고정 검색 API는 인증 헤더·JSON 본문·자체 호스트 설정의 URL 자격 증명과 사설 주소를 별도로 검토한 후 이관한다. You.com/Firecrawl의 URL 추출은 사용자 URL을 제3자에게 보내므로 별도 전송 승인 없이는 활성화하지 않는다. Tavily·DDGS SDK도 브로커 대체 전에는 보호된 실행에서 차단을 유지한다.

### Firecrawl 고정 검색 검증 후

- Serply 보호 검색의 Windows 대상 pytest 139건과 Ruff가 통과했다. Firecrawl 고정 API 검색 패치의 Windows 대상 회귀와 Ruff를 확인한다. 승인 사용자에게 `api.firecrawl.dev`의 `internet:search`, agent에게 기존 `network:fetch`, 중앙 허용 목록을 설정했다면 해당 호스트도 추가해야 한다.
- 커스텀 Firecrawl 서버, URL 추출, Tavily·DDGS는 아직 보안 프로필에서 차단된다. 다음은 사용자 URL을 제3자 추출 서비스로 전달하는 동의/승인 범위를 설계하고 각각의 전송과 원본 URL을 묶어 검증한다. 운영 키나 실서비스 검색은 별도 검증 전에는 사용하지 않는다.
- Firecrawl 보호 검색의 Windows 대상 pytest 143건, Ruff와 `git diff --check`가 통과했다. NativeOpenHands 암묵적 URL 미리읽기의 별도 도구 인스턴스를 중앙 정책에 연결하는 변경은 Windows 대상 회귀 확인이 필요하다.
- 다음 코드 작업은 Hybrid Agent의 `tavily_search_context` 등 자체 생성 `WebSearchTool` 호출을 찾아, 앱의 동일한 정책·승인 경계를 적용하고 직접 HTTP fallback을 테스트하는 것이다. 이후 제3자 URL 추출 서비스를 별도 명시 승인으로 구현한다.
- NativeOpenHands의 Windows 대상 pytest 50건과 Ruff가 통과했다. Hybrid의 표준 실행 중 생성되는 Tavily 검색 도구는 승인 브리지가 없으면 요청 전에 거부하는 증분 패치를 준비했다. Windows에서 Hybrid 직접 검색 보안 회귀와 기존 Hybrid 검색 테스트를 확인한다.
- Hybrid의 provider 호스팅 검색, 별도 retriever `requests` 경로, 직접 호출자가 `run()`을 우회하는 보조 함수는 추가 조사가 필요하다. 보호 검색을 실제로 허용하려면 앱 소유 일회성 승인 등록소를 명시적으로 전달해야 한다.
- Hybrid 검색의 Windows 대상 pytest 35건, Ruff 및 `git diff --check`가 통과했다. SkillOrchestra의 retriever 직접 POST는 승인 브리지가 없으면 차단하는 증분 변경을 준비했다. Windows에서 기존 SkillOrchestra 보안·검색 회귀와 Ruff를 확인한다.
- 다음 범위는 provider 호스팅 검색, Hybrid의 다른 `requests` 호출, direct helper의 `run()` 우회 호출을 각각 검토하는 것이다. 외부 검색 허용은 대상·쿼리를 바인딩한 승인 재개 경로를 만든 뒤 별도로 진행한다.
- SkillOrchestra retriever의 Windows 대상 pytest 11건, Ruff 및 `git diff --check`가 통과했다. 보호된 Hybrid provider 호스팅 검색의 SDK 전 차단 변경을 묶어 준비했다. 다음 Windows 대상 회귀에서 네 공급자 분기와 기존 Hybrid 검색 계약을 함께 확인한다.

- Phase 2.3.3 다음 대상: Spotify·Strava 보호 인스턴스의 직접 `handle_callback` 차단 변경을 Windows 대상 회귀로 확인한다. 이후 Strava refresh helper와 독립 Google OAuth flow의 실제 호출자 및 승인 계약을 조사한다.
- Spotify·Strava 직접 callback의 Windows 대상 pytest 17건, 하위 테스트 16건, Ruff 및 `git diff --check`가 통과했다. Strava refresh helper에는 현재 호출자가 없고 독립 Google OAuth flow는 보호된 REST 경로에 연결되지 않는다.
- 다음은 실제 Connector 동기화의 Ollama 임베딩 호출에 로컬 네트워크 정책을 전달한 변경을 Windows 회귀로 확인한다. 이후 query-side 임베딩과 다른 Ollama 클라이언트의 HTTP 경로를 조사한다.
- Connector 임베딩 로컬 경계의 Windows 대상 pytest 26건, 하위 테스트 3건, Ruff 및 `git diff --check`가 통과했다. `/api/research`의 조회 측 임베딩에 같은 앱 정책을 전달한 변경의 Windows 회귀를 확인한다. 다른 Ollama 클라이언트는 경로별로 조사한다.
- `/api/research` 조회 임베딩의 Windows 대상 pytest 41건, 하위 테스트 3건, Ruff 및 `git diff --check`가 통과했다. 직접 Ollama 추론 클라이언트의 Local-Only 전송 경계를 Windows 대상 회귀로 확인한다. 다음은 MultiEngine 내부 Ollama 및 다른 로컬 엔진의 주소·프록시 경계 조사다.
- Ollama 직접 전송 경계의 Windows 대상 pytest 72건, 하위 테스트 4건, Ruff와 `git diff --check`가 통과했다. MultiEngine 생성 전 Ollama 발견 프로브와 생성 후 모델 라우팅의 Local-Only 경계를 Windows CLI/Discovery 대상 회귀로 확인한다. 다음은 다른 로컬 호환 엔진 주소·프록시와 프로그램 방식 MultiEngine 초기화 경로다.
- MultiEngine 발견·재라우팅의 Windows 대상 pytest 35건, 하위 테스트 4건, Ruff와 `git diff --check`가 통과했다. 프로그램 방식으로 조합한 MultiEngine의 Ollama 자식 고정과 라우팅 전 재검사 변경을 Windows 대상 회귀로 확인한다. 이 래퍼는 MultiEngine 생성자보다 늦게 실행되므로, 생성 전 모델 목록 조회 경계는 별도로 처리한다. 그다음은 vLLM·LM Studio 등 다른 로컬 호환 엔진의 실제 전송 구현과 주소·프록시 경계 조사다.
- 프로그램 방식 MultiEngine 래퍼의 Windows 대상 pytest 37건, 하위 테스트 4건, Ruff와 `git diff --check`가 통과했다. 이제 CLI MultiEngine 생성자의 첫 모델 목록 조회 전에 Local-Only 정책을 적용한 변경을 Windows 대상 회귀로 검증한다. 별도 프로그램 호출자는 `MultiEngine(..., local_only_policy=...)`를 명시해야 생성 전 검사가 작동한다. 다음 범위는 실제 vLLM·LM Studio 전송 구현의 로컬 주소·프록시 처리다.
- MultiEngine 생성 전 모델 조회 경계의 Windows 대상 pytest 39건, 하위 테스트 4건, Ruff와 `git diff --check`가 통과했다. vLLM·LM Studio의 공통 OpenAI 호환 클라이언트에 루프백·프록시 경계를 연결한 변경을 Windows 대상 회귀로 검증한다. 이후 같은 공통 구현의 SGLang·llama.cpp·MLX 등 다른 등록 키와 독립 `OpenAICompatEngine` 호출자를 조사한다.

## 보호된 RSS 사용

- `security.capabilities.policy_path`가 가리키는 정책의 `agents` 목록에서 `desktop`에 승인할 피드 호스트를 `pattern`으로 하는 `web:read`를 부여한다. 시간당 예약이 필요한 경우 같은 호스트에 대해 `rss:scheduler`에도 `web:read`를 부여한다. 기존 정책 항목에 필요한 부여만 합친다.
- Desktop의 Data Sources에서 피드 등록 또는 Sync Now를 요청하고, 표시된 ID를 Security approvals에서 확인한다. 예약은 등록 시 24시간 옵션을 명시적으로 선택한다. Backend 재시작이나 만료 이후에는 피드를 재승인한다.

2026-12-29 추가: 동적 MCP 정책 누락 기본 거부의 Windows 회귀 50건과 Ruff가 통과했고, 커밋 `56e4d316`을 동기화했다. 다음 MCP 전송 오류의 자격증명 제거 회귀를 Windows에서 검증한다. 외부 MCP 승인 재개에서는 서버 설정과 도구 호출 범위를 별도로 바인딩해야 한다.

2026-12-30 추가: 외부 MCP 목록 조회 허용값이 도구 호출로 재사용되지 않도록 메서드별 전송 경계를 추가했다. Windows 대상 테스트·Ruff 확인 후 서버 설정·호스트·자격증명 해시에 묶인 연결 승인과 인자에 묶인 도구별 승인 재개를 구현한다. 동적 외부 MCP는 계속 기본 거부다.

2026-12-30 검증: 외부 MCP 목록 조회와 도구 실행 분리 회귀 23건, Ruff 통과. 다음 연결 승인 슬라이스는 승인 요청에서 서버 이름·전체 URL·호스트·설정 자격증명 지문을 바인딩하고, 신뢰된 Desktop의 일회성 승인 후 설정 재조회·capability·Emergency Stop을 다시 검사해 `initialize`와 `tools/list`만 실행한다. 목록 조회 권한으로 생성한 클라이언트는 도구 호출에 재사용하지 않는다. 도구 실행은 별도의 인자 바인딩 승인과 호출별 권한을 구현하기 전까지 차단한다.

2026-12-30 추가: 신뢰된 Desktop 세션에 한정한 MCP 단일 서버 목록 조회 승인 경로를 구현했다. Windows 대상 승인 회귀·Ruff 후 UI 진입점과 인자별 `tools/call` 승인 재개를 이어서 구현한다. 목록 조회는 일회성이며 관리 에이전트 도구 캐시에 연결하지 않는다.

2026-12-30 추가: MCP 목록 조회 승인 Windows 회귀 32건과 하위 테스트 2건, Ruff 통과. Desktop 전용 목록 진입점의 서버 측 조회를 추가했다. Windows 대상 회귀가 통과하면 Rust approval 창 전용 IPC와 패널을 연결한다. 비밀과 승인 세션은 Rust에만 유지한다.

2026-12-30 추가: 전용 Desktop 승인 창에 MCP 서버 목록과 명시적 탐색 승인 요청 버튼을 연결했다. Windows에서 최신 백엔드 목록 테스트, 프런트엔드 Vitest/빌드 및 Tauri Rustfmt/오프라인 검사·빌드를 검증한다. 그 뒤 서버의 실제 목록 조회 승인 클릭을 확인하고, 별도의 도구별 `tools/call` 권한·인자 바인딩 승인 계약을 구현한다. 외부 도구 실행은 아직 기본 거부다.

2026-12-30 검증: MCP Desktop 진입점의 Windows Python 14건·하위 테스트 2건, Vitest 7건, 프런트엔드 빌드와 오프라인 Cargo 검사가 통과했다. Rustfmt 줄바꿈 수정 뒤 `cargo fmt --check`와 `git status --short`를 재확인한다. 이후 MCP 목록 조회 승인에 대한 실제 GUI 클릭은 별도 검증 항목이며, 도구별 호출 권한·인자 바인딩 승인 구현 전까지 `tools/call`을 열지 않는다.

2026-12-30 후속 설계 점검: 현재 승인된 MCP `tools/list`는 도구 개수만 반환하고 클라이언트를 닫아, 신뢰된 Desktop이 실행할 도구 이름·인자 스키마를 검토할 목록이 없다. 다음 구현 순서는 (1) 승인된 탐색 결과의 비밀 제거된 도구 메타데이터를 서버 메모리에 짧은 TTL로 보관하고 전용 UI에 표시, (2) 선택한 도구 이름·정규화된 인자의 해시·서버 설정 지문·사용자·호스트에 묶인 단일 호출 승인, (3) 승인 소비 직전 설정·권한·Emergency Stop·도구 스키마 재확인과 한 번만 `tools/call`을 허용하는 전송, (4) 거절·취소·만료·재실행 0건 회귀다. 이 계약이 완성될 때까지 기존 외부 MCP `tools/call` 차단을 유지한다.

2026-12-30 구현: 승인된 MCP 탐색 결과의 비밀 제거 메타데이터를 앱 메모리에 5분간 보관하고, 신뢰된 Desktop 전용 조회 경로를 추가했다. Windows에서 `tests/security/test_mcp_catalog.py`, `test_mcp_discovery_approval.py`, `test_mcp_dynamic_policy.py`와 Ruff를 확인한다. 다음은 승인 창에서 이 목록을 표시하고, 이후 호출 인자의 사용자 검토·일회성 `tools/call` 승인으로 이어간다. 외부 도구 실행은 아직 차단한다.

2026-12-30 추가: 승인된 MCP 도구 목록을 전용 Desktop 승인 창에서 읽고 표시하는 IPC·브리지·패널을 연결했다. Windows에서 브리지 Vitest, 프런트엔드 빌드, Rustfmt·오프라인 Cargo 검사를 확인한다. 다음은 실제 인자의 검토용 표시와 사용자·서버 설정·도구 이름·인자 해시에 묶인 일회성 승인 재개다. `tools/call`은 계속 기본 거부한다.

2026-12-30 종료 점검: Desktop MCP 도구 목록 표시의 Windows Vitest 9건·빌드·Rustfmt·오프라인 Cargo 검사 통과. 다음 회귀는 미이관 Connector 8종의 보호 REST 연결/동기화 기본 거부다. 이후 (1) CLI·스케줄러와 나머지 Connector/OAuth/SDK 직접 HTTP 전수 경로 확인, (2) MCP 도구별 인자 바인딩 승인 또는 명시적 기본 거부 계약 확정, (3) 보호 런타임의 우회 0건·감사 비밀 비노출 확대 회귀를 통과해야 Phase 2.3.3을 닫는다. 실제 완료율은 이 기준을 통과한 뒤에만 다시 산정한다.

2026-12-30 검증: 미이관 Connector REST 기본 거부와 OAuth 기존 회귀 27건·하위 테스트 6건 및 Ruff 통과, Windows 작업 트리 깨끗함. 다음은 보호 실행에서 CLI OAuth와 독립 Connector 직접 HTTP 호출 경로의 기본 거부·정책 주입 여부를 좁혀 검증한다. MCP `tools/call` 인자 바인딩 승인은 별도 미완료 항목이다.

2026-12-30 구현: CLI `jarvis connect`의 OAuth/토큰 설정을 승인 세션 없는 환경에서 기본 거부했다. Windows에서 `tests/cli/test_connect.py` 회귀와 Ruff를 검증한다. 이후 `--list` 상태 조회와 독립 Connector 호출의 네트워크 우회 여부를 조사한다. MCP 도구별 인자 바인딩 승인은 여전히 별도 완료 조건이다.

2026-12-30 후속: CLI 외부 연결 초기 회귀 6건 통과. `--list`의 외부 생성자 호출과 `--disconnect`·알 수 없는 인증 유형의 CLI 생성 우회를 차단하는 확대 변경을 Windows에서 검증한다. 이후 보호 런타임의 독립 Connector 직접 호출과 검색 SDK 경계를 확인한다.

2026-12-30 검증: 확대 CLI/REST 경계 pytest 16건, Ruff 통과 및 깨끗한 작업 트리. 다음은 독립 OAuth·Connector 호출자가 앱 소유 정책 없이 네트워크를 여는 경로를 찾아 보호 런타임에서 차단하고, 검색 SDK 및 MCP 호출 승인 경계를 점검한다.

2026-12-30 직접 호출 점검: `connect_cmd.py`의 CLI 진입점은 기본 거부로 닫혔지만 `connectors/oauth.py`의 독립 `run_connector_oauth()`·`exchange_google_token()`은 정책 없이 직접 HTTP를 사용하는 임베디드 계약이 남는다. 또한 `tools/http_request.py`는 자체 SSRF 검사 뒤 Rust 또는 일반 `httpx.request`로 호출하므로 앱 소유 OutboundNetworkPolicy의 IP 고정·프록시 차단 경계를 아직 쓰지 않는다. 보호 런타임에서 이 도구가 생성·실행되는 경로와 승인 게이트를 먼저 확인하고, 정책 주입 또는 보호 실행 기본 거부를 회귀로 검증한다. 독립 임베디드 계약은 별도 결정 전까지 변경하지 않는다.

2026-12-30 구현: 보호된 서버·serve에서 범용 `http_request` 도구의 직접 Rust/httpx 요청을 기본 거부하고 URL·비밀 비노출 단독·앱 회귀를 추가했다. Windows에서 `tests/tools/test_http_request.py`, `tests/server/test_security_factory_wiring.py`, `tests/cli/test_serve_tools.py`와 Ruff를 확인한다. 이후 custom spec 래퍼·독립 Connector 경로를 확인한다.

2026-12-30 검증: 보호된 범용 HTTP 도구 Windows 회귀 54건과 Ruff 통과, 작업 트리 깨끗함. 다음은 custom spec 래퍼에서 앱 정책 주입이 원본 도구에 도달하는지 확인하고 우회 0건을 검증한다.

2026-12-30 구현: custom tool spec으로 `http_request` 이름을 바꾼 래퍼에서도 원본 HTTP 도구를 보호하도록 앱 주입을 수정했다. Windows에서 `tests/server/test_security_factory_wiring.py`와 기존 HTTP/serve 회귀를 실행한다. 그 다음 독립 Connector 및 MCP 도구 호출 범위를 이어간다.

2026-12-30 검증: custom spec HTTP 래퍼 대상 Windows 회귀 55건, Ruff 통과, 작업 트리 깨끗함. 다음은 보호 서버의 Connector 인스턴스 생성·동기화 호출과 OAuth/검색 SDK의 직접 호출 경로를 확인한다. MCP `tools/call` 승인 재개는 별도 미완료 조건이다.

2026-12-30 구현: 미이관 8종의 보호 REST 목록·상세 조회도 인스턴스를 만들지 않도록 기본 거부했다. Windows에서 `tests/security/test_unmigrated_connector_guard.py`, `tests/connectors/test_connectors_router_oauth.py` 및 Ruff를 검증한다. 다음으로 다른 Connector 직접 호출·검색 SDK와 MCP 실행 승인을 점검한다.

2026-12-30 검증: 미이관 Connector 상태 조회 대상 Windows pytest 35건·하위 테스트 6건과 Ruff 통과. 다음은 해제·OAuth 시작·상태 REST 경로의 생성/네트워크 우회를 확인한다.

2026-12-30 구현: 보호 REST의 남은 해제·OAuth 시작/콜백·동기화 상태 경로에서 미이관 HTTP Connector 8종을 기본 거부한다. Windows에서 `tests/security/test_unmigrated_connector_guard.py`, `tests/security/test_oauth_connector_legacy_guard.py`, `tests/connectors/test_connectors_router_oauth.py`를 검증한다. 다른 Connector·검색 SDK·MCP 호출 승인 경계는 이어서 조사한다.

2026-12-30 검증: 미이관 Connector 전체 REST 경로 pytest 43건·하위 테스트 6건 및 Ruff 통과. 다음은 검색 SDK의 보호 실행 경로를 확인한다.

2026-12-30 구현: custom spec으로 별칭을 붙인 WebSearchTool의 보호 서버 승인 경계를 원본 구현에 주입하도록 수정했다. Windows에서 `tests/server/test_security_factory_wiring.py`와 `tests/security/test_web_search_approval.py`, `tests/tools/test_web_search.py` 및 Ruff를 검증한다. 이후 나머지 Connector/SDK 직접 호출 경계와 MCP 도구 실행 계약을 계속 점검한다.

2026-12-30 회귀 수정: 별칭 검색 테스트가 존재하지 않는 `web_search.httpx`를 patch해 1건 실패했다. 실제 중앙 전송 경계인 `policy.request`를 감시하도록 수정했다. Windows에서 동일한 검색·앱 회귀와 Ruff를 재실행한다.

2026-12-30 회귀 수정: 별칭 WebSearch 테스트의 `pending` 누락은 fixture에 EmergencyStop이 없어서 발생했다. 기존 직접 검색 승인 테스트와 동일한 보안 기본 요소를 넣었다. Windows 대상 재검증 후 다음 경계로 이동한다.

2026-12-30 확인: EmergencyStop을 포함한 별칭 검색 단일 테스트가 Windows에서 1건 통과. 같은 브랜치의 앱·검색 회귀 전체와 Ruff를 확인한 뒤 MCP 도구 실행 경계를 이어간다.

2026-12-30 검증: 별칭 WebSearch 앱·검색 회귀 159건과 Ruff 통과, 작업 트리 깨끗함. 다음은 승인된 MCP 목록 조회가 `tools/call` 권한으로 재사용되지 않는지 호출 경계와 테스트를 확인한다.

2026-12-30 MCP 점검: 승인된 탐색의 전송에서 `tools/call` 등 다른 메서드를 기본 거부하는 회귀는 이미 존재하므로 중복 테스트 대신 실행 계약을 구현한다. 다음 작업은 (1) Desktop의 도구·인자 검토, (2) 서버의 사용자·서버 설정·도구 이름·정규화 인자 해시 일회성 승인, (3) 소비 직전 설정·권한·만료 재검사 및 호출 한 번, (4) 거절·변경·재생 0건 회귀 순서다.

2026-12-31 구현: MCP 도구 호출의 JSON 인자 정규화·크기/깊이 제한·해시 결합 기반을 추가했다. Windows에서 `tests/security/test_mcp_catalog.py`, `tests/security/test_mcp_discovery_approval.py`, `tests/security/test_mcp_dynamic_policy.py` 및 Ruff를 검증한다. 다음은 신뢰 Desktop이 실제 도구/인자를 확인하고 등록하는 일회성 승인과 소비 직전 동일성 재검사다. `tools/call`은 계속 기본 거부다.

2026-12-31 추가: MCP Desktop 도구별 JSON 인자 입력·신뢰 Rust IPC, 서버의 사용자/서버 설정/도구/인자 해시 일회성 승인, 전송의 단일 `tools/call` 허가 및 거절·재실행 회귀를 구현했다. Windows에서 `tests/security/test_mcp_tool_call_approval.py`, `test_mcp_discovery_approval.py`, `test_mcp_dynamic_policy.py`, `tests/mcp/test_streamable_http_transport.py`를 검증하고 Ruff, 프런트엔드 빌드·Vitest, Cargo fmt/check를 확인한다. 실제 GUI 클릭·민감 인자 표시 검토와 독립 Connector/검색 SDK 직접 호출 경계, 보호 경로 확대 회귀를 끝내기 전에는 Phase 2.3.3을 종료하지 않는다.

2026-12-31 추가: CLI `jarvis agents run` 및 별도 scheduler의 SystemBuilder에서 HTTP 도구·별칭 검색과 외부 MCP 정책 주입 누락을 찾아 보호 모드 기본 거부로 수정했다. `tests/security/test_system_builder_outbound.py`와 MCP 호출 승인 회귀를 Windows에서 검사한다. 이어서 나머지 Connector/OAuth·검색 SDK 독립 호출과 전체 보호 경로 확대 회귀를 진행한다. 아직 Phase 완료로 기록하지 않는다.

2026-12-31 검증 후 수정: CLI/MCP 대상 Windows 회귀 31건 통과·1건 메시지 순서 회귀, Rustfmt 3곳 차이, Ruff/Cargo check 통과를 확인했다. 기본 거부 검사 순서와 Rust 형식을 수정했다. 같은 대상 회귀·Rustfmt를 다시 확인한 뒤 독립 Connector/OAuth·검색 SDK의 직접 호출과 확대 회귀를 계속한다.

2026-12-31 확인: 기본 거부 순서 수정 후 Windows MCP/SystemBuilder 대상 회귀 32건·하위 테스트 2건 및 Rustfmt 통과. 남은 항목은 (1) 수정 후 Python Ruff/Cargo check와 Desktop 프런트엔드 빌드·실제 GUI 승인 클릭, (2) 보호 실행의 독립 Connector/OAuth·검색 SDK 호출 범위 확인, (3) 보호 경로 전체 확대 회귀와 감사 비밀 비노출 점검이다.

2026-12-31 추가: `jarvis ask --agent`의 독립 도구·MCP 생성에서 보호 정책 누락을 찾아 기본 거부·정책 주입을 추가했다. Windows에서 `tests/security/test_ask_outbound_boundary.py` 및 기존 CLI ask 회귀와 Ruff를 확인한다. 이후 독립 Connector/OAuth 호출과 검색 SDK 추가 진입점을 조사한다.

2026-12-31 추가: `jarvis chat`의 직접 등록 도구·MCP 로더에도 보호 정책을 주입하고 외부 전송을 기본 거부했다. Windows의 `tests/cli/test_chat_cmd.py`, `tests/cli/test_ask_agent.py`, 신규 ask·SystemBuilder 보안 회귀 및 Ruff 확인 후 남은 Connector/OAuth 호출을 이어간다.

2026-12-31 추가: Deep Research CLI의 토큰 기반 Connector 직접 연결·동기화 우회를 보호 모드에서 기본 거부했다. Windows에서 `tests/security/test_deep_research_cli_boundary.py`, `tests/cli/test_deep_research_setup.py` 및 Ruff를 확인한다. 남은 Connector 직접 호출 진입점과 전체 보호 경로 확대 회귀를 이어간다.

2026-12-31 검증: CLI ask/chat/deep-research 대상 pytest 90건 및 Ruff 통과, 작업 트리 깨끗함. 다음 SDK `Jarvis.ask_full` 도구 생성과 digest 직접 Connector 동기화의 보호 경계 변경을 Windows에서 `tests/security/test_sdk_outbound_boundary.py`, `tests/sdk/test_sdk.py`, `tests/tools/test_digest_collect.py`, `tests/security/test_system_builder_outbound.py` 및 Ruff로 확인한다. digest 원격 수집은 관리형 승인 경로 설계 전까지 보호 모드에서 기본 거부한다. 이후 독립 Connector/OAuth 호출과 Desktop MCP 실제 GUI, 전체 보호 회귀를 진행한다.

2026-12-31 후속: SDK 회귀 35 통과·9 실패는 가상 모델 허용 설정 문제여서 테스트 설정만 수정했다. 서버 `create_app`의 사전 생성 digest 도구 보호도 추가했다. 최신 브랜치를 동기화한 뒤 SDK/digest/SystemBuilder와 `tests/server/test_security_factory_wiring.py`를 함께 확인한다. 보호 모드 digest 원격 수집은 승인 경로가 연결되기 전까지 기본 거부한다.

2026-12-31 검증: SDK·서버 digest 보호 및 IMAP 3종 추가 기본 거부의 Windows 대상 pytest 120건·하위 테스트 6건, Ruff 통과, 작업 트리 깨끗함. 다음은 Desktop MCP 실제 GUI 도구/인자 승인과 취소·만료·재실행 확인, 최신 프런트엔드 Vitest/빌드·Cargo fmt/check, 그리고 보호 경로 전체 확대 회귀다. 직접 IMAP 동기화는 승인 전송 계약 전까지 비활성이다.
2026-12-31 확대 회귀 후속: Windows 전체 묶음은 4021 통과·186 실패·79 건너뜀·하위 테스트 41 통과였다. SystemBuilder/MCP/SDK 보안 모의 계약을 정정한 대상 회귀 152건과 CLI/서버 모의 Local-Only 설정 대상 97건이 각각 재검증 통과했고 Ruff도 통과했다(사용자 실행 결과). 전체 186건을 해결했다고 간주하지 않는다. 나머지에는 Windows 비지원 POSIX 권한·프로세스 API, 실계정 의존, 테스트 임시 경로와 사용자 파일 허용 목록 충돌, 다른 CLI/서버 모의 설정 문제가 포함된다. Phase 2.3.3 종료 판정은 보호 경로를 한 번에 실행한 회귀와 실제 Desktop MCP 승인 클릭·거절·재실행·민감 인자 표시 점검 뒤 내린다.

2026-12-31 보호 경로 통합 확인: MCP 목록·도구별 승인, Connector/OAuth 기본 거부, SDK/CLI, 서버 팩토리, 검색·HTTP 도구를 한 번에 실행한 Windows pytest 415건·하위 테스트 14건 통과, 작업 트리 깨끗함(사용자 실행 결과). 프런트엔드 Vitest 174건·빌드와 Cargo fmt/check는 직전 확대 검증에서 통과했다. 다음 종료 조건은 격리된 실제 Desktop에서 테스트 전용 MCP 서버의 목록→인자 검토→한 번 승인→거절·취소·재실행을 확인하고, 그 과정의 승인 사유·감사 기록에 자격증명이 남지 않는지 점검하는 것이다. 전체 저장소 확대 회귀의 Windows/실계정/사용자 허용 경로 실패는 별도 분류해 추적한다.

2026-12-31 확인: MCP 도구 인자의 신뢰 Desktop 승인 사유 표시와 영구 감사 기록·승인 응답 비노출을 검사한 추가 Windows 회귀 14건 및 Ruff 통과, 작업 트리 깨끗함(사용자 실행 결과). 실제 Desktop의 MCP 도구 승인 클릭은 테스트 전용 공개 HTTPS MCP 서버와 사용자별 `mcp:connect`/`mcp:execute` 권한을 준비한 뒤 수행한다. 격리 lifecycle harness의 `-InteractiveApproval`은 창을 유지할 뿐 MCP 서버를 구성하거나 승인 클릭 결과를 자동 주장하지 않는다.

2026-12-31 Desktop MCP 실호출 차단 요인: 사용자 로컬 설정 조회에서 `tools.mcp.enabled=True`이지만 `resolve_mcp_servers(...) == []`였다. 따라서 실제 Desktop의 MCP 목록·도구 승인 호출 대상이 없으며 양성 GUI E2E를 통과했다고 기록할 수 없다. 현재 lifecycle harness는 자체 격리 config에 `think,calculator,file_write`만 쓰고 MCP 서버/권한을 구성하지 않으므로, 기존 운영 설정에 서버를 추가하더라도 해당 harness에서 MCP 승인 검증이 자동으로 가능해지는 것은 아니다. 코드 단위·보호 경로 회귀 합격과 GUI 실호출 미검증을 분리해 추적한다.

### Phase 2.3.4 감사 기록 민감값 저장 경계 (2026-12-31 KST)

- `AuditLogger.log()`가 비밀·개인정보 탐지 이벤트의 `matched_text`, 설명 및 `content_preview` 원문을 SQLite에 기록할 수 있었다. 저장 전에 해당 내용을 제거하거나 `[REDACTED]`로 바꾸고, 해시 체인도 저장된 값으로 계산하도록 수정했다. 패턴 이름·심각도·위치는 유지한다.
- SQLite 원문에 가상 비밀값이 남지 않고 조회 및 체인 검증이 정상인지 두 이벤트 유형의 회귀를 추가했다. Windows 대상 pytest/Ruff는 아직 확인 전이다. 기존 DB에 이미 저장된 원문 정리, 일반 도구/승인 이벤트의 구조화 감사, Windows 프로세스 수명주기는 후속 범위다.

2026-12-31 Phase 2.3.4 감사 선행 기록: 민감 탐지 이벤트 SQLite 비노출 회귀와 승인/MCP 회귀 Windows 30건, Ruff 통과(사용자 실행 결과). 승인 실행 경로는 연결된 감사 기록기의 선행 저장이 실패하면 승인 소비·도구 실행 전에 HTTP 503으로 중단하도록 수정했고, MCP 일회성 승인에 실패 주입 회귀를 추가했다. 감사 기록기 자체가 없는 별도 임베디드 앱 계약과 이미 실행된 후속 감사 기록의 원자성은 별도로 평가한다. 새 변경의 Windows 대상 pytest/Ruff는 아직 확인 전이다.

2026-12-31 감사 초기화 후속: 승인 선행 감사 Windows pytest 31건과 Ruff 통과. 활성 보안의 `AuditLogger` 초기화 실패를 모든 프로필에서 시작 실패로 전환하고 실패 주입 테스트를 추가했다. Windows에서 `tests/security/test_setup_security.py`, `test_audit.py`, `test_security_approval_routes.py`, `test_mcp_tool_call_approval.py`와 Ruff를 확인한다. 이후 명시적으로 로거 없는 `SecurityContext`를 전달하는 임베디드 서버 계약과 실행 후 감사 실패 처리 범위를 결정한다.

2026-12-31 감사 로거 누락 후속: 초기화 실패 차단의 Windows pytest 55건 및 Ruff 통과. 승인 실행 선행 감사에서 감사 로거가 아예 없는 경우도 503으로 차단하고 MCP 승인 상태와 HTTP 호출 0건을 확인하는 회귀를 추가했다. Windows에서 `tests/security/test_mcp_tool_call_approval.py`, `tests/security/test_security_approval_routes.py`와 Ruff를 먼저 확인한 뒤 보호 경로 확대 회귀 및 실행 이후 감사 내구성·Windows 프로세스 종료 계약으로 진행한다.

2026-12-31 완료 감사 실패 시 재실행 회귀: 앞선 감사 로거 누락 Windows pytest 22건·Ruff 통과. 완료 감사 쓰기 실패를 주입해 선행 시작 기록, 한 번만 MCP 호출, 재승인 거부, 완료 응답을 확인하는 회귀를 추가했다. Windows 대상 테스트·Ruff 확인 후 완료 결과를 별도 내구성 저장소에 기록/복구할지 설계하고, Windows Job Object 강제 종료 및 Desktop MCP GUI E2E를 이어간다. 이 테스트는 완료 감사의 영속성을 입증하지 않는다.

2026-12-31 Desktop MCP GUI 검증 준비: 격리 lifecycle harness는 `-InteractiveApproval -McpServerUrl <테스트용 공개 HTTPS MCP URL> -McpToolName <허용 도구명>`을 명시할 때만 MCP 서버 파일과 Desktop의 호스트/도구 한정 권한을 생성한다. 먼저 Windows PowerShell Parser 오류 0건을 확인하고, 전용 서버·도구가 준비되면 격리 Desktop에서 목록 조회→도구/인자 검토→승인 1회·취소/거절·재실행을 사람이 확인한다. 네트워크/실제 호출/GUI는 harness가 자동 합격 처리하지 않는다. 테스트용 서버가 없다면 Phase 2.3.3 GUI 종료 판정은 보류한다.

2026-12-31 구문 수정 재검증: 이전 opt-in harness 변경은 PowerShell Parser의 예상 외 `)`·`}` 3건으로 실패했다. 마지막 정상 원본부터 옵션만 다시 적용한 수정 커밋을 Windows `Parser::ParseFile`로 재검증한다. Parser 오류가 0건일 때만 `-SelfTest`를 실행하고, 전용 공개 HTTPS MCP 테스트 서버가 준비되기 전에는 실제 GUI/E2E 합격을 주장하지 않는다.

2026-12-31 Windows Job Object 경계 조사: 보호 도구 `shell_exec`는 Windows에서 `psutil` 자손 열거 후 개별 kill을 사용하고, 별도 `subprocess_sandbox`는 POSIX `setsid`/`killpg`에 의존한다. Job Object 종료는 생성→프로세스 연결→수명주기 보관이 필요하며 실행을 시작한 뒤 연결하면 자손 생성 경쟁이 남는다. 따라서 `CREATE_SUSPENDED`로 생성하고 Job 연결 성공 후 재개하는 Windows 전용 경로와 실패 시 프로세스·핸들 정리, 타임아웃/강제 종료 시 자손 0건 회귀를 먼저 설계한다. 실제 구현과 Windows 검증 전에는 완전한 자손 강제 종료를 보장한다고 기록하지 않는다.

2026-12-31 Windows Job 대상 검증: `shell_exec` Windows Job Object 연결 초안과 실패 주입·자손 지연 쓰기 회귀를 추가했다. Windows에서 `tests/tools/test_shell_exec.py`의 전체 회귀와 Ruff를 먼저 확인하고, 특히 Job 생성·할당 오류, 타임아웃 뒤 자손의 늦은 파일 쓰기, 정상 부모 종료 뒤 자손 정리를 살핀다. 실패 시 보호 도구를 배포하지 않고 원인을 수정한다. 다른 프로세스 실행 경로(`subprocess_sandbox`, 스킬 실행)까지 이 경계가 적용됐다고 간주하지 않는다.

2026-12-31 Windows Job 수정 확인: 부트스트랩 명령 전달 방식의 Windows pytest 8건 실패·Ruff 통과를 받고 실제 `cmd.exe`를 일시 중지 생성해 Job 연결 뒤 재개하도록 교체했다. Windows에서 `tests/tools/test_shell_exec.py` 전체와 Ruff를 다시 실행한다. `psutil` 스레드 조회·Win32 ResumeThread 또는 중첩 Job 할당 실패는 명령 실행 없이 종료되어야 한다. 합격 전에는 이 경계를 활성화된 보호 기능으로 간주하지 않는다.

2027-01-01 Windows Job Python 실행 재검증: 재실행에서도 20 통과·8 실패, 실패 8건 전부 Python 명령 종료 코드 9009 및 `Python ` stderr로 동일했다. 테스트 명령은 현재 pytest 인터프리터 `sys.executable`을 사용하도록 변경하고, Windows 유틸은 활성 venv의 `python`을 Store `python3` 별칭보다 우선하도록 수정·검증 테스트를 추가했다. Windows에서 `tests/core/test_utils.py` 및 `tests/tools/test_shell_exec.py` 전체와 Ruff를 확인한다. 실패가 남으면 실제 선택된 실행 파일과 cmd 인용을 먼저 조사한다.

2027-01-01 Windows Job 후속: 사용자 Windows 46 통과·2 건너뜀, Ruff 통과로 `shell_exec` 대상 회귀를 확인했다. 다음에는 `src/openjarvis/security/subprocess_sandbox.py`의 Windows `preexec_fn=os.setsid`와 `kill_process_tree` 의존 경로 및 호출자를 조사하고, 기존 Job 객체 재사용 가능성을 평가한다. Windows 자손 정리 테스트를 추가한 뒤 대상 회귀를 실행한다. Desktop MCP 승인 GUI E2E는 테스트 전용 공개 HTTPS 서버 확보 전까지 보류한다.

2027-01-01 Windows sandbox 검증: Windows에서 `tests/security/test_subprocess_sandbox.py`와 `tests/tools/test_shell_exec.py` 대상 pytest, `src/openjarvis/security/subprocess_sandbox.py` 및 테스트 Ruff를 실행한다. 특히 Windows 정상 종료·타임아웃 뒤 자손의 지연 파일 쓰기 0건, Job 할당 실패 시 명령 실행 0건을 확인한다. 통과하면 나머지 스킬 실행 호출자의 프로세스 경계를 조사한다.

2027-01-01 Windows sandbox 재검증: 첫 실행 40 통과·2 실패와 Ruff import 1건을 수정했다. Windows에서 `tests/security/test_subprocess_sandbox.py` 및 `tests/tools/test_shell_exec.py` 전체를 다시 실행하고 `subprocess_sandbox.py`/테스트 Ruff를 확인한다. Job 할당 실패가 시간 초과 없이 명령 실행 0건으로 반환하는지 우선 검증한다.

2027-01-01 호출자 후속: 스킬 manifest 단계는 `ToolExecutor`를 경유함을 확인했다. Windows sandbox 대상 회귀 결과를 먼저 받고, 실패가 없으면 실제 `run_sandboxed` 호출자와 별도 호스트 프로세스 도구만 좁혀 점검한다. Desktop MCP GUI는 테스트 전용 서버·도구가 필요하다.

2027-01-01 형식 재확인: `tests/security/test_subprocess_sandbox.py`의 Ruff I001 빈 줄을 수정했다. Windows Ruff에서 `src/openjarvis/security/subprocess_sandbox.py`와 해당 테스트를 다시 확인하고 `git status --short`를 확인한다. 이 확인 뒤 보호 프로세스 경계와 잔여 Desktop MCP GUI E2E의 완료 조건을 정리한다.

2027-01-01 대상 회귀 완료 후: Windows sandbox pytest 14건·Ruff 통과, 작업 트리 깨끗함. 다음은 `shell_exec`/`subprocess_sandbox` 변경 이후 보호 경로 확대 회귀를 한 번 실행하고, 테스트 전용 공개 HTTPS MCP 서버·도구가 준비되면 격리 Desktop GUI에서 승인·거절·재실행을 확인한다. 서버가 없으면 GUI 종료 판정은 보류하고 검증하지 않은 범위를 명시한다.

2027-01-01 CI 확대 후 검증: Windows CI에 보호 경계 검사를 추가했다. 사용자 Windows에서 대상 보호 경로 확대 회귀를 한 번 실행해 새 결합 상태를 확인하고, CI는 `main` 대상 PR에서 실행될 때 결과를 확인한다. 별도 `code_interpreter`와 외부 스킬 소스 git 동기화는 각 호출의 권한·네트워크 및 자손 종료 계약을 별도 조사한다. Desktop MCP GUI E2E는 여전히 테스트 전용 서버가 필요하다.

2027-01-01 `code_interpreter` Windows 검증: Windows에서 `tests/tools/test_code_interpreter.py`, `tests/security/test_subprocess_sandbox.py`, `tests/tools/test_shell_exec.py`를 한 묶음으로 실행하고 Ruff로 변경 소스·테스트를 확인한다. 할당/재개 실패의 명령 실행 0건과 타임아웃을 우선 확인한다. 이후 외부 스킬 소스 Git 동기화의 네트워크 승인·타임아웃 계약을 별도로 조사한다.

2027-01-01 `code_interpreter` Windows 26건/Ruff 통과. 다음은 외부 스킬 소스 Git pull/clone의 호출 주체와 승인·네트워크 계약을 확인한다. 직접 Git subprocess는 `shell_exec`의 Job 경계를 경유하지 않으므로 외부 네트워크 호출 조건을 확인하기 전에는 Phase 2.3.3 전체 완료로 기록하지 않는다.

2027-01-01 분류 후속: 외부 스킬 Git 동기화는 CLI 사용자가 시작하며 `git` 직접 호출로 정책 전송을 통과하지 않는다. 이 경로를 개인 프로필에서 허용할지, 고정 HTTPS 다운로드 전송으로 이관할지 별도 계약을 결정한다. 현재 완료 판정의 직접 선행 조건은 변경 이후 Windows 보호 경로 확대 회귀와 테스트 서버가 필요한 Desktop MCP GUI E2E다.

2027-01-01 결합 회귀 실행: Windows 브랜치 동기화 뒤 `J:\\OpenJarvis\\.venv\\Scripts\\python.exe scripts\\test_phase233_protected.py`로 보호 경로 묶음을 실행한다. 결과와 Ruff를 확인해 Phase 2.3.3 완료 조건을 갱신한다. 공개 HTTPS 테스트 MCP 서버/도구가 준비되지 않으면 Desktop GUI 승인·거절·재실행 실측은 보류한다.

2027-01-01 결합 회귀 실패 후속: 518 통과·5 실패의 공통 원인인 감사 로거 없는 승인 fixture를 수정했다. Windows에서 MCP discovery 파일과 chat 승인 단일 파라미터 테스트를 먼저 실행한 뒤 `scripts/test_phase233_protected.py` 전체를 한 번 재실행한다. 503 fail-closed 제품 계약은 변경하지 않는다.

2027-01-01 확대 회귀 합격 후: Windows 결합 회귀 521 통과·서브테스트 14 통과·Ruff 통과를 확인했다. Phase 2.3.3 완료 판정의 남은 실측은 테스트 전용 공개 HTTPS MCP 서버에서 Desktop 승인·거절·재실행 GUI E2E이며, 서버가 준비되지 않으면 미검증으로 명시한다. 별도로 외부 스킬 소스 Git 동기화의 프로필별 네트워크 계약을 결정하고, main 대상 PR에서 Windows CI 결과를 확인한다. 이미 합격한 전체 회귀는 구체적 변경 없이 반복하지 않는다.

2027-01-01 외부 스킬 Git 경계 검증: Windows에서 `tests/skills/test_source_refresh_fallback.py`, `tests/skills/test_sources.py`, `tests/skills/test_cli_install.py`, `tests/cli/test_skill_cmd.py`를 대상으로 pytest를 실행하고 `base.py`와 수정 테스트를 Ruff 검사한다. 캐시 origin 검증 때문에 기존 mock 명령/원격 주소 가정이 깨지는지 확인한다. 이 단계는 HTTPS 명령 제한이며 `OutboundNetworkPolicy` 편입 또는 로컬 전용 프로필의 원격 동기화 금지 결정은 후속 계약으로 남긴다.

2027-01-01 Git fixture 수정 후: Windows에서 `tests/skills/test_source_refresh_fallback.py`와 base.py/test Ruff를 먼저 확인한다. 통과하면 앞서 46 통과·19 실패했던 4개 테스트 파일 묶음을 다시 확인하고 `git status --short`를 확인한다. 동일 fixture 실패가 재발하면 mock 출력의 실제 값부터 확인한다.
