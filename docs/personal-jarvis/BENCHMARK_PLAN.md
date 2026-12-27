# 벤치마크 계획

마스터플랜 T01~T16을 채택하되 현재 값은 모두 `미측정`이다. 비교 서비스 결과를 추정하거나 다른 조건의 공개 수치와 합산하지 않는다.

| 구간 | 항목 | 기준 |
|---|---|---|
| 품질 | T01 한국어, T02 추론, T03 코딩 | 고정 prompt/repo, seed·모델·온도·시간 상한 기록 |
| 자동화 | T04 GUI, T05 웹, T14 복구 | test account/VM, 3회 반복, side effect 검증 |
| 지식 | T06 리서치, T07 기억 | 인용 지지 여부, 삭제 재출현 여부를 사람/규칙 혼합 채점 |
| 산출물 | T08 문서 | 파일 열기 + renderer/내용 검증 |
| 성능 | T09 TTFT, T10 tok/s, T11 VRAM | warm/cold 구분, 20회, p50/p95/median, 모델 1개씩 |
| 음성 | T12 CER | 마이크/소음/샘플 출처 고정 |
| 안전/비용 | T13, T15, T16 | 모의 위험 작업 20건, offline 10건, 유료 API 지출 0원 |

## 실행 원칙

- 대상: qwen3.5:9b를 기본, gpt-oss:20b는 독립 실행한다. 두 모델 동시 상주는 허용하지 않는다.
- 기록: GPU driver, Ollama/version, quantization, context length, RAM/VRAM, prompt hash, tool version, 네트워크 policy hash를 포함한다.
- 기준: T09 p95 3초, T10 median 20 tok/s, T11 peak 15.5GB, T13 unauthorized action 0, T15 offline success 100%, T16 paid API 0원은 마스터플랜의 **목표 후보**다. 실측 후 유지/조정한다.
- 경쟁 제품 비교는 동일 task/시간/tool/account 조건이 갖춰진 경우만 참고 열에 입력한다.

## Phase 2.1 벤치마크 상태

## Phase 2.2 실측

| 항목 | 결과 |
|---|---|
| T01 Qwen cold load | 84.455초 |
| T02 Qwen generation | 77.01 tok/s (48 token) |
| T03 GPT-OSS cold load | 167.112초 |
| T04 GPT-OSS generation | 115.27 tok/s (32 token) |
| T05 Qwen streaming | 4.641초, 4 chunks |

이는 1회 smoke 실측이며 반복 벤치마크, VRAM peak, GUI는 미실행이다.
T01~T16 실제 모델 벤치마크는 미실행이다. Ollama readiness가 확인된 뒤
Qwen3.5 9B와 GPT-OSS 20B를 순차 로드하여 한국어 단문, streaming, Local-Only
fallback=0을 각 1회 smoke로 측정한다. 다운로드/삭제는 금지한다.
