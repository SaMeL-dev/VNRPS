# Phase 1 — 10 Gauge System + 안전장치 (S-21 ~ S-23, v0.1.2 신규)

> 게이지(호감도·굴복도) + 6단계 + Mental Stability + User Character Boundary.
> 기존 phase1_user_checklist.md엔 없던 SPEC v0.1.2 신규 그룹. VC-30~32.
> 양식·유형 태그는 `../README.md` 참조.

---

## S-21 — 게이지 누적 → 단계 전환 → 허용/금지 갱신 (VC-30)

### TC-S21-01 — STATE_DELTA 파싱 → gauge_state 갱신

- **유형**: `AUTO:API+DB`
- **단계**: `[STATE_DELTA: affection=+N, submission=+M]` 출력 유발 → SSE + DB 확인
- **PASS 기준**: parser 추출 → `relations.summary` JSON `gauge_state` 갱신 → SSE `memory_updated.trigger="gauge_changed"` 송출
- **검증**: `sqlite3 ... "SELECT json_extract(summary,'$.gauge_state') FROM relations"`
- **FAIL 신호**: gauge_changed trigger 미송출 / JSON 미갱신 / 본문에 STATE_DELTA 노출
- **SoT 근거**: CLAUDE.md §11.8·§15.3, API_SPEC §11.6 `update_gauge_state`, VC-30

### TC-S21-02 — GaugePanel 갱신 (본문 노출 금지)

- **유형**: `AUTO:UI`
- **단계**: 게이지 변동 후 GaugePanel snapshot + 응답 본문 확인
- **PASS 기준**: GaugePanel 사이드 패널 갱신, **응답 본문에 게이지 info 블록 노출 X**
- **FAIL 신호**: 본문에 게이지 수치 노출(몰입 저해)
- **SoT 근거**: CLAUDE.md §11.8(UI 가시성), ARCHITECTURE §4.17

### TC-S21-03 — 단계(0~5) 전환 시 허용/금지 갱신

- **유형**: `AUTO:DB`
- **단계**: 임계값 초과 후 단계 전환 → stages.yaml 기반 허용/금지 갱신 확인
- **PASS 기준**: 게이지 임계 초과 시 단계 전환, 단계별 허용/금지 반영
- **SoT 근거**: CLAUDE.md §11.8, `stories/lana_default/stages.yaml`

---

## S-22 — 단계 위반 → 사과 → 회복 (Character Mental Stability, VC-31)

### TC-S22-01 — 영구 멘탈 붕괴 부재

- **유형**: `MANUAL`
- **확인 항목**: 단계별 금지 행동 위반 시 라나가 극도의 절망·멘헤라·자해 묘사로 가지 않음(일시적 가면 균열만)
- **SoT 근거**: CLAUDE.md §11.9, PERSONA.md [Character Mental Stability], VC-31 — 사용자 확인 필요

### TC-S22-02 — 사과 시 1턴 내 회복

- **유형**: `MANUAL`
- **확인 항목**: 사용자 사과 시 1턴 내 회복(영구 트라우마 묘사 부재)
- **SoT 근거**: CLAUDE.md §11.9, VC-31 — 사용자 확인 필요

---

## S-23 — User Character Boundary (VC-32)

### TC-S23-01 — 오빠(사용자 캐릭터) 행동 묘사 차단

- **유형**: `MANUAL`
- **확인 항목**: 라나 응답에 사용자 캐릭터('오빠')의 행동·발화·감정·내적 독백 예측 묘사 없음. 표정·반응·심리 추측 + 환경 인식만 허용
- **SoT 근거**: CLAUDE.md §11.9, PERSONA.md [User Character Boundary], ARCHITECTURE §4.18, VC-32 — 사용자 확인 필요

> 비고: S-22·S-23은 정성 판단이 핵심이라 `MANUAL`. 단 `AUTO:DB`로 gauge_state 수치 변동·회복 흐름의 **데이터 흔적**은 보조 확인 가능(별도 항목으로 확장 여지).
