# Windows x64 로컬 전용 테스트 전략

## 실행 군

| 군 | 기본 여부 | 네트워크 | 대상 |
|---|---|---|---|
| `unit` | 기본 | 금지 | 순수 로직, schema, security |
| `windows-local` | 기본 | loopback/Ollama만 | CLI, API, GUI lifecycle, Rust extension |
| `local-model` | 명시 | loopback/Ollama만 | qwen3.5/gpt-oss smoke·latency |
| `external` | 기본 제외 | 명시 승인 | `hub`, cloud, connector, search |
| `platform` | 기본 제외 | 불필요/명시 | ARM64, macOS, Linux/WSL |
| `docker` | 기본 제외 | Docker daemon | package/deployment |
| `hardware` | 명시 | 로컬 | NVIDIA/voice/GUI multi-monitor |

기존 marker(`cloud`, `hub`, `live`, `live_external`, `docker`, `nvidia`, `amd`, `apple`, `macos15`, `live_channel`)를 유지하고, Phase 2에서 `windows`, `external`, `local_model`, `process`를 추가할지 검토한다. 기본 명령은 명시적으로 external/platform/docker/live를 제외해야 하며, marker가 없는 네트워크 테스트는 발견 즉시 보완한다.

## timeout 및 정리 계약

- unit: 5초, subprocess fixture: 30초, local model smoke: 120초, 외부 integration: 60초 connect/read 및 5분 suite 상한을 기본값 후보로 둔다.
- `subprocess.run/Popen`은 timeout 후 terminate→짧은 wait→kill, stdout/stderr pipe drain, Windows child process tree 종료를 수행한다.
- thread는 stop event와 bounded `join()`을 제공한다. daemon thread도 fixture에서 생성/종료를 관찰한다.
- scheduler, telemetry, tool worker는 fixture-local temp state와 explicit `close()`/`stop()`을 사용한다.
- 네트워크 unit test는 `respx`/fake server로, Hub dataset parser는 로컬 fixture로 검증한다. 실제 Hub는 marker가 있는 smoke만 한다.

## 격리 규칙

`tmp_path` 아래 config/cache/db/log를 만들고 `J:\Data`, `J:\Memory`, 실제 credentials, 실제 사용자 브라우저 프로필을 쓰지 않는다. 테스트 계정·test model endpoint·isolated Ollama model만 사용한다. CI/개발 세션 종료 시 생존 자식 PID와 non-daemon thread를 보고한다.

## 회귀 게이트

1. 변경 파일 관련 unit/security tests.
2. Windows-local slice.
3. 새 policy denial tests.
4. 해당 기능의 deterministic integration test.
5. 필요한 경우에만 별도 외부 lane.

전체 10,267개 반복 실행은 milestone 전용이며, timeout·실패 node id·환경 fingerprint·잔존 프로세스를 artifact로 남긴다.

## Phase 2 검증 기록

`tests/security/test_local_only.py`, `tests/security/test_security_wiring.py`, `tests/engine/test_discovery.py`, `tests/evals/datasets/test_adp.py`, `tests/deployment/test_windows_arm64_desktop.py`와 external dataset module의 non-external selection을 실행했다. 결과는 36 passed, 6 deselected, 0 failed다.

ARM64 fixture는 WSL launcher `bash.exe`를 Git Bash로 오인하던 문제를 재현했다. 이제 실제 Git Bash binary를 명시적으로 찾고, Git Bash 안에서 fixture curl stub을 우선하도록 PATH를 설정한다. Git Bash가 없으면 조건부 skip이며 일반 local suite에는 포함하지 않는다. 실행 deadline은 30초이고 timeout 시 `taskkill /T /F` 뒤 process kill을 수행한다.

ADP의 실제 Hub smoke는 `external`+`hub` marker로 분리했다. 별도 offline unit test가 `DownloadConfig(max_retries=1)`과 record parser를 검증한다.

## Phase 2.1 결과

## Phase 2.2 실제 검증

- 실제 loopback Ollama API: version/tags, Qwen, GPT-OSS, Qwen streaming 통과.
- 실제 OpenJarvis in-process FastAPI + OllamaEngine: health, models allowlist,
  forbidden model 403, Qwen completion 통과.
- Mock과 구분: 외부 AI/MCP/SSRF 차단은 mock 단위 검증이며 실제 유료 API는 0건이다.
- 보안/Local-Only/MCP/tool 대상 묶음: **234 passed, 0 failed, 0 skipped**.
- 외부 HTTP는 socket/httpx mock으로 검증했다. private DNS, 외부 AI,
  unapproved web, non-allowlisted host를 모두 차단한다.
- 실제 Ollama는 loopback health/tags 확인을 15초 상한으로 시도했으나
  `ReadTimeout`으로 종료했다. 모델 추론은 실행하지 않았다.
## Secure Bootstrap IPC 검증 (2026-12-15 KST)

- `cargo check --locked --offline --target x86_64-pc-windows-msvc`: 성공(28.47초; ACL 추가 후 재검증 성공).
- `cargo test --locked --offline desktop_bootstrap -- --nocapture --test-threads=1`: 2 passed, 실제 Windows Named Pipe와 Python child를 사용했다. 정상 session 전달 및 forged HMAC `PermissionDenied`를 검증했다.
- Rust test는 secret/token/proof를 출력하지 않는다. protocol mismatch, replay, oversized/malformed frame은 Python protocol unit test로 계속 검증하며, child kill/parent kill/ACL 다른 사용자 통합 테스트는 별도 Windows 계정 또는 job-object harness가 필요해 미실행이다.
- Desktop approval IPC는 Cargo compile 및 React production build로 계약을 검증했다. 실제 Tauri 창에서 session lifecycle, native confirmation, 승인된 tool 실행은 운영 Ollama/backend를 종료하지 않는 별도 desktop lifecycle test에서 수행해야 하며 이번 실행에서는 미실행이다.
- `tests/security/test_approval_tool_execution.py`는 임시 pytest workspace에서 실제 ToolExecutor file-write probe를 실행한다. 운영 `J:\Workspace`나 개인 데이터는 사용하지 않는다.
