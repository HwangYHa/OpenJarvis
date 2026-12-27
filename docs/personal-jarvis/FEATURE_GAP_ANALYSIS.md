# 기능 격차 분석

상태 표기: **구현됨**은 소스 존재, **부분**은 구현은 있으나 Personal JARVIS 요구를 만족하는 실증/정책이 없음, **신규**는 핵심 구현이 필요함이다.

| 마스터플랜 과제 | 현재 근거 | 상태 | 다음 개발 경계 |
|---|---|---|---|
| J-01 설치·고정·빌드 | uv, Rust, CLI, FastAPI, GUI 존재 | 부분 | 재현 가능한 Windows manifest/doctor |
| J-02 로컬 모델·VRAM | Ollama engine 및 engine discovery | 부분 | local-only allowlist, qwen/gpt-oss benchmark |
| J-03 정책·승인 | capability, boundary, sandbox, credentials | 부분 | default-deny, egress broker, 승인 UX |
| J-04 화면/UIA 관찰 | 시스템 접근·브라우저 도구 중심 | 신규 | Windows worker, UIA tree, capture |
| J-05 입력 adapter | shell/file/browser는 존재 | 신규 | pywinauto/API-first input, E-stop |
| J-06 계획·복구 | agents/workflow/scheduler 존재 | 부분 | action journal, verifier, idempotency |
| J-07 웹 제어 | browser extra/도구 존재 | 부분 | 사이트 allowlist·test account·egress policy |
| J-08 비전 PoC | 일부 vision engine/model 경로 | 부분 | UIA baseline과 비교 PoC |
| J-09 계획 분해/검증 | orchestrator, learning, tools | 부분 | JSON schema, verifier suite |
| J-10 코딩 | code assistant, Git/test 도구 | 부분 | workspace sandbox 및 mutation approval |
| J-11 장기 기억 | memory/RAG/storage 존재 | 부분 | 개인 데이터 consent, TTL, 삭제 증명 |
| J-12 리서치 | deep research/web search 존재 | 부분 | local SearXNG 또는 명시 online profile |
| J-13 문서 | 일부 PDF/도구 지원 | 부분 | DOCX/XLSX/PPTX render verification |
| J-14 음성 | speech/voice 코드와 optional deps | 부분 | offline Korean STT/TTS, mic default off |
| J-15 예약·복구 | scheduler/daemon/session 존재 | 부분 | Windows restart, singleton, recovery test |
| J-16 UI | React/Tauri 존재 | 부분 | 승인/중지/감사/한국어 상태 화면 |
| J-17 업무 자동화 | primitives 존재 | 부분 | 합성 업무 benchmark |
| J-18 호출어 | 없음 | 신규 |
| J-19 모바일 원격 | channel primitives 일부 | 신규 | VPN/MFA/remote approval |
| J-20 이미지 생성 | external image tool 성격의 경로 존재 | 신규 | ComfyUI local worker |
| J-21 IoT | connector/channel 기반만 존재 | 신규 | allowlisted HA/MQTT broker |
| J-22 로봇 | 없음 | 신규 | ROS2 simulator + interlock |
| J-23 운영 | doctor, logs, deploy/tests 존재 | 부분 | release/backup/restore/SBOM |

## 핵심 격차

1. 로컬 엔진이 존재해도 외부 egress를 정책상 차단하지 않는다.
2. 데스크톱 Computer Use는 OpenJarvis의 일반 시스템 도구와 다른 위험 모델이며 전용 worker가 없다.
3. 장기 작업의 thread/process cleanup과 checkpoint 효과 검증이 일관된 계약으로 통합되지 않았다.
4. 경쟁 서비스 수준의 기능/성능 동등성은 측정 전 주장할 수 없다. 마스터플랜의 목표값은 합격 기준 후보이지 현재 성능이 아니다.
