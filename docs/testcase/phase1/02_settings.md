# Phase 1 — 02 Settings 토글 (S-05 ~ S-07)

> voice_mode / image_enabled / suggestions 3종 토글. `GET·PATCH /settings` 계약 + 다음 턴 반영 검증.
> 양식·유형 태그는 `../README.md` 참조.

---

## S-05 — voice_mode (full / dialogue_only)

### TC-S05-01 — 설정 조회·변경 계약

- **유형**: `AUTO:API`
- **단계**: `GET /settings` → `PATCH /settings {voice_mode:"dialogue_only"}` → 재조회
- **PASS 기준**: PATCH 200 + 응답에 변경값 반영, 재조회 시 유지
- **FAIL 신호**: 비-200 / 값 미반영 / 필드명 드리프트
- **SoT 근거**: API_SPEC §5.10.1~3 `GET·PATCH /settings`

### TC-S05-02 — voice_mode full → 나레이션+대사 음성

- **유형**: `AUTO:API`
- **단계**: voice_mode="full" 설정 후 턴 → `audio_fragment` 수신 범위 확인 (나레이션 포함)
- **PASS 기준**: 나레이션 + 대사 모두 audio_fragment 생성
- **SoT 근거**: SPEC §4.3 S-05, TTS Dispatcher `prepare_tts_text`
- **비고**: GPT-SoVITS 미기동 시 `SKIP`

### TC-S05-03 — voice_mode dialogue_only → 대사만

- **유형**: `AUTO:API`
- **단계**: dialogue_only 설정 후 턴 → 나레이션 구간 audio_fragment 미발생 확인
- **PASS 기준**: 대사만 음성, 나레이션 음성 X
- **FAIL 신호**: 나레이션도 음성 생성(분리 로직 누락)
- **SoT 근거**: SPEC §4.3 S-05, CLAUDE.md §11.4

### TC-S05-04 — 토글 즉시 반영(다음 턴부터)

- **유형**: `AUTO:API`
- **PASS 기준**: 토글 변경이 다음 턴부터 적용(진행 중 턴엔 미적용)
- **SoT 근거**: SPEC §4.3 S-05

---

## S-06 — image.enabled On/Off

### TC-S06-01 — image OFF → ComfyUI 호출 차단

- **유형**: `AUTO:API+LOG`
- **단계**: `PATCH /settings {image:{enabled:false}}` → 턴 진행 → 백엔드 로그 + SSE 확인
- **PASS 기준**: `[CREATE_IMG]` 메타 태그는 출력되나 ComfyUI 호출 X, `scene_image` 이벤트 미발생
- **FAIL 신호**: OFF인데 ComfyUI 호출 로그 존재
- **SoT 근거**: SPEC §4.3 S-06, Image Adapter, 체크리스트 S-06

### TC-S06-02 — image ON 복귀 → 생성 재개

- **유형**: `AUTO:API`
- **PASS 기준**: ON 복귀 후 턴에서 `scene_image` 이벤트 재발생
- **SoT 근거**: SPEC §4.3 S-06
- **비고**: ComfyUI 미기동 시 `SKIP`

### TC-S06-03 — 토글 변화 시 Output Order 캐시 무효화

- **유형**: `AUTO:LOG`
- **단계**: 토글 변경 후 다음 턴 백엔드 로그에서 캐시 무효화/`cache_creation` 패턴 확인
- **PASS 기준**: Output Order 동적 suffix 이동으로 캐시 무효화 발생(디버그 로그)
- **SoT 근거**: CLAUDE.md §11.x 11-B 프롬프트 캐싱, 체크리스트 S-06
- **비고**: 로그 미가용 시 `SKIP(로그 없음)`

---

## S-07 — suggestions 토글

### TC-S07-01 — suggestions.enabled OFF → chip 숨김 + SSE 미송출

- **유형**: `AUTO:UI+API`
- **단계**: `PATCH /settings {suggestions:{enabled:false}}` → 다음 턴 → snapshot + SSE 스트림 확인
- **PASS 기준**: ① 추천답변 chip/헤더 숨김(SuggestionsBar hidden) ② OFF 턴 SSE 스트림에 `suggestions` 이벤트 **부재**(이중 안전망: 프롬프트 단계에서 `[SUGGESTIONS]` 출력 통제, 설사 LLM이 출력해도 백엔드가 `event: suggestions` 송출 안 함)
- **FAIL 신호**: OFF인데 chip 표시 / OFF인데 `suggestions` SSE 이벤트 송출됨
- **SoT 근거**: SPEC §4.3 S-07 흐름 4~5, API_SPEC §6.3.6(`suggestions_enabled: false`이면 본 이벤트 발화 X), CLAUDE.md §11.3
- **정정 이력**: 구 기대값("SSE `suggestions` 이벤트는 송출")은 SPEC §4.3 S-07 step 5 + API_SPEC §6.3.6과 모순된 오기. 2026-06-17 QA 02회차에서 검출, SoT 정합으로 정정

### TC-S07-02 — click_auto_send ON → 즉시 전송

- **유형**: `AUTO:UI`
- **PASS 기준**: chip 클릭 시 새 턴 즉시 발생(POST /scene/turn)
- **SoT 근거**: SPEC §4.3 S-07, VC-12

### TC-S07-03 — click_auto_send OFF → prefill

- **유형**: `AUTO:UI`
- **PASS 기준**: chip 클릭 시 Composer에 prefill, 자동 전송 X
- **FAIL 신호**: OFF인데 즉시 전송
- **SoT 근거**: SPEC §4.3 S-07, VC-12
