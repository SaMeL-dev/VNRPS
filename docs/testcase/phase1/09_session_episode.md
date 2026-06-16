# Phase 1 — 09 Session + Episode 관리 (S-17 ~ S-20, Should-Have)

> 다중 세션·에피소드 모아보기·썸네일·삭제. VC-18~20.
> 양식·유형 태그는 `../README.md` 참조.

---

## S-17 — 다중 세션

### TC-S17-01 — 세션 목록 + 카드

- **유형**: `AUTO:API+UI`
- **단계**: `GET /sessions` → SessionSidebar snapshot
- **PASS 기준**: 세션 카드 목록 표시, 응답과 UI 일치
- **SoT 근거**: API_SPEC §5.18 `GET /sessions`, UI_SPEC §6.2

### TC-S17-02 — 세션 전환 (X-Session-Id 갱신)

- **유형**: `AUTO:UI`
- **PASS 기준**: 카드 클릭 → 세션 전환, 후속 요청 헤더 X-Session-Id 갱신
- **SoT 근거**: SPEC §3.x S-17

### TC-S17-03 — 빈 상태 문구

- **유형**: `AUTO:UI`
- **PASS 기준**: 세션 0개 시 "아직 진행 중인 세션이 없어요. 스토리를 골라 첫 모험을 시작해보세요."
- **FAIL 신호**: 문구 드리프트/누락
- **SoT 근거**: 체크리스트 S-17, UI_SPEC 빈 상태

## S-18 — 새 에피소드

### TC-S18-01 — 새 에피소드 생성

- **유형**: `AUTO:API+DB`
- **단계**: `POST /sessions {title?}` → 폴더·session.db 자동 생성 확인
- **PASS 기준**: 200 + 새 UUID 세션 폴더 + session.db 8테이블 마이그레이션. 제목 미입력 시 "에피소드 N" 자동
- **SoT 근거**: API_SPEC §5.19 `POST /sessions`, SPEC §3.x S-18, 메모리 QA4(오프닝 삽입·빈세션 재사용)

## S-19 — 썸네일 변경

### TC-S19-01 — 썸네일 갤러리 + 선택

- **유형**: `AUTO:UI+API`
- **단계**: EpisodeCard ⋯ → 썸네일 변경 → `GET /sessions/{id}/thumbnails` → 이미지 선택
- **PASS 기준**: scene_cache 갤러리 모달 활성 → 선택 시 카드 즉시 갱신
- **SoT 근거**: API_SPEC §5.23, SPEC §3.x S-19, VC-20

### TC-S19-02 — 기본값 되돌리기 (상속 폴백)

- **유형**: `AUTO:UI`
- **PASS 기준**: "기본값으로 되돌리기" → 작품 썸네일 상속 폴백
- **SoT 근거**: 체크리스트 S-19, VC-20

## S-20 — 세션 삭제

### TC-S20-01 — 삭제 확인 + 영구 제거

- **유형**: `AUTO:API+DB`
- **단계**: EpisodeCard ⋯ → 삭제 → ConfirmDialog → `DELETE /sessions/{id}` → 폴더 잔존 확인
- **PASS 기준**: destructive 색 + "복구 불가능합니다" 메시지 → 삭제 후 폴더 영구 제거(휴지통 없음)
- **FAIL 신호**: 폴더 잔존(VC-19 위반)
- **SoT 근거**: API_SPEC §5.21 `DELETE /sessions/{id}`, VC-19

### TC-S20-02 — 활성 세션 삭제 시 전환

- **유형**: `AUTO:UI`
- **PASS 기준**: 활성 세션 삭제 시 다른 세션 자동 전환 또는 EpisodesBrowser 이동
- **SoT 근거**: 체크리스트 S-20
