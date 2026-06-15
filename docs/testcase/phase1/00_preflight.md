# Phase 1 — 00 사전 점검 (Preflight)

> 플레이 진입 전 외부 서비스·파일 정합성. 여기서 FAIL이면 이후 시나리오 다수가 BLOCKED/SKIP 된다.
> 양식·유형 태그는 `../README.md` §2 참조.

---

### TC-PRE-01 — 백엔드 health

- **유형**: `AUTO:API`
- **전제**: qa-agent가 백엔드 기동 완료
- **단계**: `curl http://127.0.0.1:8000/health`
- **PASS 기준**: `200`, 바디 `{"status":"ok"}`
- **FAIL 신호**: 비-200 / 연결 거부 / uvicorn 기동 로그에 Traceback
- **SoT 근거**: API_SPEC §5.12 `GET /health`

### TC-PRE-02 — 프론트 접속

- **유형**: `AUTO:UI`
- **단계**: `browser_navigate http://127.0.0.1:5173/` → `browser_snapshot`
- **PASS 기준**: 200 응답 + 메인 화면 렌더(콘솔 fatal 에러 없음)
- **FAIL 신호**: 빈 화면 / `browser_console_messages`에 uncaught error
- **SoT 근거**: UI_SPEC §5.1

### TC-PRE-03 — ComfyUI :8188

- **유형**: `AUTO:API`
- **단계**: `curl http://127.0.0.1:8188/system_stats`
- **PASS 기준**: 200 JSON 응답
- **미기동 시**: 이미지 관련 항목(`S-06`, `S-02` 이미지) `SKIP(전제 미충족)`
- **SoT 근거**: CLAUDE.md §2 외부 의존성

### TC-PRE-04 — GPT-SoVITS :9880

- **유형**: `AUTO:API`
- **단계**: `curl http://127.0.0.1:9880/`
- **PASS 기준**: 응답 수신 (모델 로드 완료)
- **미기동 시**: TTS 관련 항목 `SKIP` / TTS-down 시나리오는 별도
- **SoT 근거**: CLAUDE.md §2, §15.4

### TC-PRE-05 — Ollama :11434 (gemma)

- **유형**: `AUTO:API`
- **단계**: `curl http://127.0.0.1:11434/api/tags` → gemma 계열 모델 존재 확인
- **PASS 기준**: 200 + 태그 목록에 gemma 포함
- **미기동 시**: 요약(short_term/daily) 트리거 항목 `SKIP`
- **SoT 근거**: CLAUDE.md §11.1 요약 LLM

### TC-PRE-06 — 스토리 목록 정합

- **유형**: `AUTO:API`
- **단계**: `curl http://127.0.0.1:8000/stories`
- **PASS 기준**: 200 + 응답에 `lana_default` 스토리 항목 포함
- **FAIL 신호**: lana_default 누락 / 500
- **SoT 근거**: API_SPEC §5.22 `GET /stories`, ARCHITECTURE §3.7 Story Loader

### TC-PRE-07 — persona.yaml 본문 존재

- **유형**: `AUTO:DB` (파일)
- **단계**: `stories/lana_default/persona.yaml` 존재 + 비어있지 않음 / `meta.yaml`의 opening_scene 본문 임베드 확인
- **PASS 기준**: 두 파일 존재 + opening_scene 텍스트 비어있지 않음
- **FAIL 신호**: 파일 부재 → S-01에서 `404 STORY_NOT_FOUND` 유발
- **SoT 근거**: SPEC §3.1 S-01 전제·에러 케이스

### TC-PRE-08 — .gitignore 페르소나 차단 (보안 필수)

- **유형**: `AUTO:LOG` (파일 grep)
- **단계**: `.gitignore`에 `stories/` 또는 `PERSONA.md` 차단 라인 존재 확인 + `git ls-files | grep -i persona` 결과 0건
- **PASS 기준**: 차단 라인 존재 + 추적 파일 0건
- **FAIL 신호**: persona.yaml/PERSONA.md가 git 추적 중 → 즉시 메인 보고(보안)
- **SoT 근거**: CLAUDE.md §9.5 .gitignore 정책
