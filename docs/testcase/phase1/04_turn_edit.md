# Phase 1 — 04 Turn Edit / Delete (S-10 ~ S-12)

> 임의 턴 수정·삭제 + 영향받은 메모리 재요약 정합. VC-17 중심.
> 양식·유형 태그는 `../README.md` 참조.

---

## S-10 — 턴 수정 + 재요약

### TC-S10-01 — inline 편집 진입·저장

- **유형**: `AUTO:UI`
- **전제**: 5턴 이상 누적
- **단계**: turn 2 우측 ⋯ → 수정 → inline 편집 → 본문 수정 → 저장
- **PASS 기준**: 편집 모드 진입 → 저장 후 본문 반영
- **FAIL 신호**: 메뉴/편집 모드 미동작
- **SoT 근거**: SPEC §3.x S-10, UI_SPEC TurnMenu

### TC-S10-02 — 편집 API 계약

- **유형**: `AUTO:API`
- **단계**: `POST /turn/edit {turn_id, content}`
- **PASS 기준**: 200 + 변경 반영
- **SoT 근거**: API_SPEC §5.15 `POST /turn/edit`

### TC-S10-03 — 영향받은 short_term 재요약 트리거 (VC-17)

- **유형**: `AUTO:API+DB`
- **단계**: 편집 후 SSE `memory_updated`(trigger=`turn_edit`) 수신 + short_term 슬롯 갱신 확인
- **PASS 기준**: 영향 범위 short_term/long_term 재요약 트리거 발생, DB 슬롯 내용 변경
- **FAIL 신호**: 재요약 미발생(정합성 회복 누락)
- **SoT 근거**: API_SPEC §5.15·§6.3.7, ARCHITECTURE §4.14, VC-17
- **비고**: Ollama 미기동 시 재요약 부분 `SKIP`

---

## S-11 / S-12 — 턴 삭제 (single / cascade)

### TC-S11-01 — single 삭제 2단계 확인

- **유형**: `AUTO:UI`
- **단계**: turn 3 ⋯ → 삭제(single) → ConfirmDialog 2단계 확인
- **PASS 기준**: ConfirmDialog 표시 → 확인 시 해당 턴만 제거
- **SoT 근거**: SPEC §3.x S-11, UI_SPEC ConfirmDialog

### TC-S11-02 — single 삭제 API + DB

- **유형**: `AUTO:API+DB`
- **단계**: `POST /turn/delete {turn_id:3, mode:"single"}` → DB 확인
- **PASS 기준**: 200 + turn 3만 turns에서 제거, 나머지 보존
- **SoT 근거**: API_SPEC §5.16 `POST /turn/delete`

### TC-S12-01 — cascade 삭제 (이 턴부터 끝까지)

- **유형**: `AUTO:API+DB`
- **단계**: `POST /turn/delete {turn_id:3, mode:"cascade"}` → DB 확인
- **PASS 기준**: turn 3 이후 모든 턴 제거
- **FAIL 신호**: cascade인데 후속 잔존 / single처럼 동작
- **SoT 근거**: API_SPEC §5.16, SPEC §3.x S-12

### TC-S12-02 — turn_id=1 cascade 추가 경고

- **유형**: `AUTO:UI`
- **단계**: turn_id=1 cascade 삭제 시도 → ConfirmDialog
- **PASS 기준**: 추가 경고 메시지 + destructive 색
- **SoT 근거**: SPEC §3.x S-12, UI_SPEC ConfirmDialog
