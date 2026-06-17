# Phase 1 — 03 Regenerate (S-08, S-09)

> 마지막 턴 재생성 + 휘발성 후보 풀 + 새로고침 복원. Forbidden 7(휘발성 정책) 정합 검증.
> 양식·유형 태그는 `../README.md` 참조.

---

## S-08 — Regenerate 후보 풀

### TC-S08-01 — Regenerate SSE 시퀀스

- **유형**: `AUTO:API`
- **전제**: 최소 1턴 완료(마지막 LLM 응답 존재)
- **단계**: `curl -N POST /scene/turn/regenerate` → SSE 수신
- **PASS 기준**: `regen_started` → (`text_chunk`×N, `audio_fragment`×M, `scene_image`) → `suggestions` → `regen_completed`. **`audio_fragment` 발화 O**(voice_mode 설정대로 — regen은 텍스트·음성·이미지 모두 재생성). `preserve_audio: false`는 합본 WAV **디스크 영속화만** 안 함(휘발성), SSE 발화는 정상.
- **FAIL 신호**: regen_completed 미수신 / turn_complete로 오발송 / (voice_mode=full인데) audio_fragment 누락
- **SoT 근거**: API_SPEC §5.13.3(SSE 예시에 `audio_fragment` 명시 + voice_mode override)·§6, CLAUDE.md §11.x
- **정정 이력**: 구 기대값("audio_fragment 미발생, 텍스트만")은 API_SPEC §5.13.3과 모순된 오기(근거로 댄 "체크리스트 S-08 audio 발화 X"도 SoT 비정합). 2026-06-17 QA 재측정에서 검출, SoT 정합으로 정정(regen도 TTS·이미지 재생성이 정석. preserve_audio=false는 영속화 정책이지 발화 억제 아님)

### TC-S08-02 — RegenCompareBar 활성 + 캐러셀

- **유형**: `AUTO:UI`
- **단계**: TurnMenu ⋯ → Regenerate 클릭 → snapshot
- **PASS 기준**: RegenCompareBar 활성(후보 1/N), isGenerating 진행 표시
- **FAIL 신호**: 메뉴/바 미렌더, 컴포넌트 누락(드리프트)
- **SoT 근거**: UI_SPEC RegenCompareBar, SPEC §3.x S-08

### TC-S08-03 — 후보 전환은 로컬 state(백엔드 호출 X)

- **유형**: `AUTO:UI+LOG`
- **단계**: ◀ ▶ 버튼으로 후보 전환 → 백엔드 로그에 추가 generate 호출 없음 확인
- **PASS 기준**: 전환 시 백엔드 호출 0, 로컬 state만 변경
- **FAIL 신호**: 전환마다 LLM 재호출
- **SoT 근거**: 체크리스트 S-08, API_SPEC §5.13~5.14

### TC-S08-04 — 후보 선택 정착

- **유형**: `AUTO:API+UI`
- **단계**: `POST /scene/turn/regenerate/select {candidate_id}` → snapshot
- **PASS 기준**: 200, RegenCompareBar 사라짐 + 선택본 정착
- **SoT 근거**: API_SPEC §5.14

### TC-S08-05 — 미선택 후보 cleanup (휘발성, Forbidden 7)

- **유형**: `AUTO:DB`
- **단계**: 다음 턴 진입 → `scene_cache/` 에서 `{turn_id}_regen_{n}.png` 삭제 확인 + regen_candidates 테이블 정리 확인
- **PASS 기준**: 선택본만 영속화, 미선택 regen 이미지/row 삭제
- **FAIL 신호**: 미선택 후보 잔존(휘발성 정책 위반)
- **SoT 근거**: CLAUDE.md §12 Forbidden 7, VC-15, SPEC §5.1

### TC-S08-06 — Regen 진행 중 새 입력 차단

- **유형**: `AUTO:API`
- **단계**: regen 진행 중 `POST /scene/turn` 시도
- **PASS 기준**: `409 TURN_IN_PROGRESS`
- **SoT 근거**: SPEC §4.4, API_SPEC §10

---

## S-09 — 강제 새로고침 복원

### TC-S09-01 — 후보 누적 상태 복원 (VC-16)

- **유형**: `AUTO:UI+API`
- **단계**: Regenerate로 후보 3개 누적 → F5(`browser_navigate` 재진입) → `GET /scene/state` + snapshot
- **PASS 기준**: RegenCompareBar 자동 복원, `regen_state` 후보 풀 + 활성 인덱스 정확 복원
- **FAIL 신호**: 새로고침 후 후보 소실 / 인덱스 어긋남
- **SoT 근거**: SPEC §5.1·§5.3 S-09, API_SPEC §5.2 regen_state, VC-16
