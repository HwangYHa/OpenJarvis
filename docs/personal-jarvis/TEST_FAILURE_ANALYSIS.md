# 테스트 실패 및 정체 분석

## 관측값

사용자 제공 집계: 1차 3,386 passed / 95 failed / 12 skipped, 2차 4,130 passed / 108 failed / 42 skipped, 약 41%에서 2분 timeout 중단. 수집량은 10,267개다. 제공된 baseline 로그는 요약 직전에 중단되어 실패 테스트 node id와 assertion을 전수 복원할 수 없다.

## 확정된 정체 원인

| ID | 증거 | 근본 원인 | 분류 | 처리 방향 |
|---|---|---|---|---|
| A | `tests/deployment/test_windows_arm64_desktop.py`의 `download()` | `subprocess.run(["bash", ...], capture_output=True)`에 timeout이 없다. Git Bash/emulation 환경에서 shell stub 또는 `communicate()`가 끝나지 않으면 pytest가 무한 대기한다. | 타 플랫폼 배포 테스트 | bounded timeout, process-tree cleanup, x64 기본군 제외/Windows ARM64 CI lane |
| B | `adp.py:150`, timeout stack | `datasets.load_dataset(..., streaming=True)`가 Hugging Face metadata SSL read/backoff에서 대기한다. provider가 config별 예외를 삼켜 실패와 빈 결과도 구분하지 못한다. | 외부 Hub 통합 | `hub` only, connect/read/total timeout 및 fixture/cache 기반 unit test |

## timeout dump 해석

실행 thread는 Hugging Face SSL read에 있었고, 다수 scheduler/telemetry/tool worker는 wait 상태였다. 이 background thread들은 timeout의 직접 원인으로 보이지 않지만 test teardown에 누수 여부를 검사해야 한다. debug log에는 subprocess reader thread도 남아 있어 Windows의 child-process/pipe 종료 계약을 우선 점검해야 한다.

## 실패 95/108건의 상태

CLI daemon, checkpoint/recovery, credentials, connector, Windows compatibility, Docker/deployment이라는 사용자 분류는 **가설적 군집**이다. 현재 로그만으로 각각의 assertion 원인을 확정하지 않는다. 다음 순서로 node id별 결과를 다시 얻는다.

1. 이전 실행의 `--tb=short` 원본 또는 JUnit XML이 있으면 먼저 파싱한다.
2. 각 군집은 한 파일 또는 node id만 실행하고 60초 이하 외부 watchdog을 적용한다.
3. 실패마다 환경 의존, 플랫폼 비대상, 실제 회귀, fixture 누수 중 하나로 라벨한다.
4. retry가 통과해도 flaky로 보존하고 원인을 기록한다. 삭제/xfail은 재현·근거·소유자 없이는 금지한다.

## pytest-asyncio

`asyncio_default_fixture_loop_scope`가 unset이라는 deprecation warning이 관측되었다. 이는 현재 108 실패의 직접 증거는 아니지만 future default 변경 시 loop/fixture 수명 차이를 만들 수 있다. Phase 2에서 의도한 scope를 `pyproject.toml`에 명시하고 async fixture teardown 테스트로 확인한다.

## Phase 2 확인 및 조치

- pytest-asyncio warning은 `asyncio_default_fixture_loop_scope = "function"`으로 명시했다.
- ARM64 test의 실제 현 환경 실패 원인은 Git Bash가 아닌 Windows WSL launcher가 `bash` 이름으로 선택된 점과, Windows `;` PATH가 Git Bash 내부에서는 fixture curl stub을 우선시키지 못한 점이었다. 두 원인을 수정했다.
- Hugging Face Hub 전체 대기는 provider가 모든 config에 대해 retry/backoff를 반복한 구조가 원인이다. `DownloadConfig(max_retries=1)`로 retry를 제한하고 외부 marker로 분리했다. transport 자체의 timeout은 huggingface_hub 소유이므로, 실제 Hub lane의 총 실행 시간 상한은 향후 runner에서 추가한다.
- daemon/checkpoint/SQLite/scheduler의 95/108 실패 원인은 여전히 node-id별 로그가 없으므로 미확정이며 수정하지 않았다.

## Phase 2.1 확인 사항

## Phase 2.2 readiness 근본 원인

`ollama.exe serve`의 새 테스트 인스턴스가 `127.0.0.1:11434` bind 실패를
반환했다. 소유 PID 39644의 기존 Ollama listener는 이후 정상 응답했다. 즉 15초
tags timeout은 서버 미기동으로 단정할 수 없으며, 포트 소유/ready 상태/요청
timeout을 각각 확인해야 한다. 테스트가 기동한 PID 38168만 종료됐다.
- 2026-12-14 실제 Ollama `GET /api/tags`는 서버 미기동 상태에서 connection
  refused였고, 테스트로 기동한 `ollama serve`도 15초 내 응답하지 않았다.
  PID 19032만 종료했다. 모델 파일/운영 DB는 변경하지 않았다.
- Capability inventory test의 UTF-8 파일을 Windows cp949 기본 encoding으로
  읽어 실패하던 문제를 `encoding="utf-8"` 명시로 수정했다.
