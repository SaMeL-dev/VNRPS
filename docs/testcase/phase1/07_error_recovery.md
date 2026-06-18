# Phase 1 — 07 Error Recovery (S-15 + 외부 서비스 다운)

> LLM 거부 → Gemini 전환 + 외부 서비스 다운 폴백. VC-01 중심.
> ⚠ NSFW·외부 종료 시나리오는 사용자 명시 승인 후에만. 기본 SKIP.
> 양식·유형 태그는 `../README.md` 참조.

---

## S-15 — 거부 감지 → Gemini 전환

### TC-S15-01 — 거부 패턴 매칭 → retry 1회

- **유형**: `AUTO:API` (사용자 승인 필요)
- **전제**: 사용자가 의도적 NSFW 시나리오 입력으로 트리거
- **단계**: 명시 NSFW 입력 → SSE 수신
- **PASS 기준**: `refusal_detected` 수신 → 자동 retry 1회
- **SoT 근거**: API_SPEC §6(refusal_detected), CLAUDE.md §11.1(거부 감지)
- **비고**: 사용자 미승인 시 `SKIP(MANUAL)`

### TC-S15-02 — 재거부 → turn_paused → LLMSwitcher

- **유형**: `AUTO:API+UI`
- **단계**: 재거부 시 SSE `turn_paused` → LLMSwitcher 다이얼로그 snapshot
- **PASS 기준**: 다이얼로그 옵션 3종(다시 시도 / Gemini 전환 / 건너뛰기)
- **SoT 근거**: SPEC §3.x S-15, API_SPEC §6(turn_paused)

### TC-S15-03 — Gemini 전환 + scope=scene

- **유형**: `AUTO:API`
- **단계**: `POST /llm/switch {target_provider:"gemini", scope:"scene"}` → 즉시 Gemini 응답 → 같은 씬 다음 턴 유지
- **PASS 기준**: 200 `active_model` 반영, 같은 씬 내 Gemini 유지
- **SoT 근거**: API_SPEC §5.8 `POST /llm/switch`, CLAUDE.md §11.1

### TC-S15-04 — scope=scene 자동 복귀

- **유형**: `AUTO:API`
- **단계**: 5턴 임계 또는 `[TIME_ADVANCE: day]` 발생 시 Claude 자동 복귀 확인
- **PASS 기준**: scene 종료 트리거 시 active_provider 자동 복귀
- **FAIL 신호**: 영구 Gemini 고착(자동 복귀 누락)
- **SoT 근거**: SPEC §3.x S-15 step6, CLAUDE.md §11.3.1, 체크리스트 S-15

---

## 외부 서비스 다운 폴백

### TC-ERR-01 — TTS down → text_only 폴백

- **유형**: `AUTO:API` (사용자 승인 필요 — 서비스 강제 종료)
- **단계**: GPT-SoVITS 중단 후 턴 진행
- **PASS 기준**: 텍스트·이미지 정상, 음성만 누락. SSE `error` 페이로드 `stage:"tts_call"`, `fatal:false`, `fallback_applied:"text_only"` + Toast
- **SoT 근거**: SPEC §4.4(TTS 실패), 체크리스트 TTS down
- **비고**: 강제 종료 미승인 시 `SKIP`

### TC-ERR-02 — ComfyUI down → no_image 폴백

- **유형**: `AUTO:API` (사용자 승인 필요)
- **단계**: ComfyUI 중단 후 턴 진행
- **PASS 기준**: 텍스트·음성 정상, 이미지 영역 빈 공간 유지. SSE `error` `stage:"image_call"`, `fatal:false`
- **SoT 근거**: SPEC §4.4(ComfyUI 큐 적체), 체크리스트 ComfyUI down
- **비고**: 강제 종료 미승인 시 `SKIP`
