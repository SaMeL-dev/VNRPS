# Phase 1 — 01 Onboarding + Core Loop (S-01 ~ S-04)

> 최우선 필수 그룹. 여기 FAIL이면 거의 모든 후속 그룹 BLOCKED.
> 양식·유형 태그·SSE 17종은 `../README.md` 참조.

---

## S-01 — 작품 최초 시작 → default 세션 생성 → 첫 턴 진입

### TC-S01-01 — 라나 작품 카드 표시

- **유형**: `AUTO:UI`
- **전제**: TC-PRE-06 PASS
- **단계**: `/` 진입 → `browser_snapshot`
- **PASS 기준**: EpisodesBrowser에 "라나" 작품 카드 1개 이상, 썸네일 또는 placeholder
- **FAIL 신호**: 카드 미렌더 / 콘솔 에러
- **SoT 근거**: SPEC §3.1, UI_SPEC §5.1, API_SPEC §5.22

### TC-S01-02 — 카드 클릭 → 스토리 상세 → 시작

- **유형**: `AUTO:UI`
- **단계**: 라나 카드 클릭 → `/story/lana_default` 렌더 확인 → [시작하기] 클릭 → `/play/lana_default` 진입
- **PASS 기준**: 라우팅 2단계(상세 → 플레이) 정상, Play 화면(Header + Transcript + Composer) 렌더
- **FAIL 신호**: 라우팅 끊김 / 404 / 흐름이 SPEC §3.1 step 2~3과 다름(드리프트)
- **SoT 근거**: SPEC §3.1 흐름 1~7, UI_SPEC §5.2·§5.3

### TC-S01-03 — 신규 세션 자동 생성 + opening_scene 로드

- **유형**: `AUTO:API+DB`
- **단계**: `curl GET /scene/state` (X-Session-Id: default) → DB 확인
- **PASS 기준**: 응답에 `current_turn_id: 0`, `regen_state.has_candidates: false`, `session_meta` 포함. `session.db` 생성 + turns 테이블에 turn_id=0(system 도입부) INSERT. `chroma_db/`, `scene_cache/` 폴더 생성
- **검증**: `sqlite3 .../default/session.db "SELECT turn_id,role FROM turns ORDER BY turn_id LIMIT 1"` → turn_id=0
- **FAIL 신호**: DB 미생성 / turn_id=0 부재 / has_candidates 키 누락
- **SoT 근거**: SPEC §3.1 흐름 4~6·후제, API_SPEC §5.2

### TC-S01-04 — opening_scene 메타 태그 노출 차단

- **유형**: `AUTO:UI`
- **단계**: Play 화면 Transcript에서 opening 본문 snapshot
- **PASS 기준**: `[CREATE_IMG]` 등 메타 태그가 본문에 노출되지 않음. `[SUGGESTIONS]` 3종 chip 표시(suggestions.enabled ON 기준)
- **FAIL 신호**: 원시 메타 태그 노출(파서 누락)
- **SoT 근거**: CLAUDE.md §11.3, SPEC §3.1

### TC-S01-05 — 외부 서비스 일부 다운 시 진입 허용 + 경고

- **유형**: `AUTO:UI`
- **전제**: 임의 외부 서비스 1개 미기동
- **PASS 기준**: 진입 허용 + SiteHeader 경고 chip("TTS 연결 안 됨" 등)
- **SoT 근거**: SPEC §3.1 에러 케이스
- **비고**: 외부 서비스 전부 정상이면 `SKIP`

---

## S-02 — 메인 턴 (입력 → LLM + TTS + 이미지 + 추천답변)

### TC-S02-01 — 턴 SSE 이벤트 시퀀스

- **유형**: `AUTO:API`
- **단계**: `curl -N POST /scene/turn` (본문에 사용자 입력) → SSE 스트림 수신
- **PASS 기준**: `turn_started` → (`text_chunk`×N, `audio_fragment`, `scene_image`) → `suggestions` → `memory_updated`? → `token_usage` → `turn_complete` 시퀀스. 미정의 이벤트명 없음
- **FAIL 신호**: turn_complete 미수신 / 이벤트명이 17종 외 / 순서 위반
- **SoT 근거**: API_SPEC §5.1·§6, README §3.2

### TC-S02-02 — 첫 음성 5초 이내 (VC-02)

- **유형**: `AUTO:API`
- **단계**: POST /scene/turn 호출 시각 ↔ 첫 `audio_fragment` 수신 시각 측정
- **PASS 기준**: 첫 `audio_fragment` ≤ 5초
- **FAIL 신호**: 5초 초과 / audio_fragment 미수신(TTS 정상인데 누락)
- **SoT 근거**: SPEC §5.1, 체크리스트 VC-02
- **비고**: GPT-SoVITS 미기동 시 `SKIP`

### TC-S02-03 — 텍스트·음성 동기화 체감

- **유형**: `MANUAL`
- **확인 항목**: typewriter와 음성 재생 동기화(입 모양 따라가는 느낌)
- **SoT 근거**: SPEC §5.1, 체크리스트 — 사용자 확인 필요

### TC-S02-04 — 이미지 [IMG] 인라인 삽입

- **유형**: `AUTO:UI`
- **단계**: 턴 완료 후 Transcript snapshot
- **PASS 기준**: SDXL 이미지가 본문 `[IMG]` 위치에 인라인 삽입(또는 누락 시 맨 앞 자동 삽입). 사후 도착 시 이전 턴 위치 삽입
- **FAIL 신호**: 이미지 영역 깨짐 / 위치 어긋남
- **SoT 근거**: CLAUDE.md §11.3, SPEC §4.4(이미지 사후 도착), VC-06
- **비고**: ComfyUI 미기동 시 `SKIP`

### TC-S02-05 — turn_complete 후 입력창 복원

- **유형**: `AUTO:UI`
- **PASS 기준**: turn_complete 후 Composer textarea 활성/입력 가능 복원
- **FAIL 신호**: 입력창 비활성 잠김
- **SoT 근거**: SPEC §5.1, UI_SPEC Composer

### TC-S02-06 — 4계층 메모리 갱신 트리거 (Working Context)

- **유형**: `AUTO:DB`
- **단계**: 턴 후 `sqlite3 ... "SELECT count(*) FROM turns"` 증가 확인
- **PASS 기준**: turns에 user/assistant row 추가, day/time_of_day 부여
- **SoT 근거**: SPEC §5.1 메모리, CLAUDE.md §11.2, VC-07

### TC-S02-07 — 라나 톤·언어 정합

- **유형**: `MANUAL`
- **확인 항목**: PERSONA.md 정의 archetype 일관성, Speaking Rules 종결 부호 적용, 한국어 정합(영문 섞임 X)
- **SoT 근거**: PERSONA.md(로컬 전용, 본 파일에 본문 미인용) — 사용자 확인 필요

---

## S-03 / S-04 — 추천답변 chip 클릭

### TC-S03-01 — chip 표시 + 3종

- **유형**: `AUTO:UI`
- **PASS 기준**: SUGGESTIONS chip 3종(능청·도발·진중) 표시(suggestions.enabled ON)
- **SoT 근거**: SPEC §3.x S-03, CLAUDE.md §11.3, VC-05

### TC-S04-01 — auto_send 토글 동작 (VC-12)

- **유형**: `AUTO:UI`
- **단계**: click_auto_send OFF → chip 클릭 시 Composer prefill / ON → 즉시 전송(새 턴 발생)
- **PASS 기준**: 토글 설정대로 분기 동작
- **FAIL 신호**: OFF인데 즉시 전송 / ON인데 prefill만
- **SoT 근거**: SPEC §5.1(추천답변 클릭), VC-12
