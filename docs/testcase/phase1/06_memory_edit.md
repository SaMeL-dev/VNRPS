# Phase 1 — 06 Memory Edit (S-14)

> 4계층 메모리 편집 + 재요약 트리거. Forbidden 3(4계층 분리 유지) 정합.
> 양식·유형 태그는 `../README.md` 참조.

---

### TC-S14-01 — 메모리 조회 API 계약

- **유형**: `AUTO:API`
- **단계**: `POST /memory/list` (계층 필터) → `GET /memory/detail/{entry_id}`
- **PASS 기준**: 4계층(working/short_term/long_term/relations·goals) 구분된 응답
- **SoT 근거**: API_SPEC §5.3~5.4

### TC-S14-02 — short_term 슬롯 직접 수정 → 다음 턴 영향

- **유형**: `AUTO:API+DB`
- **단계**: `POST /memory/edit {tier:"short_term", entry_id, patch:{...}}` → 다음 턴 시스템 프롬프트 주입 확인(디버그/로그)
- **PASS 기준**: 200 + DB 슬롯 변경 + 다음 턴 프롬프트에 반영
- **FAIL 신호**: 편집 미반영 / 동시성 시 409 미처리
- **SoT 근거**: API_SPEC §5.5, SPEC §3.x S-14, ARCHITECTURE §3.4

### TC-S14-03 — long_term "Day N" 키워드 검색

- **유형**: `AUTO:DB`
- **단계**: `sqlite3 ... "SELECT summary FROM long_term_memory"` → "Day N" 키워드 grep
- **PASS 기준**: long_term 슬롯 최상단 키워드 `Day N` 형식 정합
- **SoT 근거**: CLAUDE.md §11.3.1, ARCHITECTURE §3.4.1

### TC-S14-04 — daily_summary long_term 직행 INSERT

- **유형**: `AUTO:DB`
- **단계**: `[TIME_ADVANCE: day]` 유발 후 `long_term_memory` 에 `slot_type="daily_summary"` row INSERT 확인 (short_term 경유 X)
- **PASS 기준**: daily_summary가 long_term 직행, slot_type JSON 필드 정합
- **FAIL 신호**: short_term에 잘못 INSERT / slot_type 누락
- **SoT 근거**: CLAUDE.md §11.3.1, §15.3, Forbidden 5 회피(JSON 필드)
- **비고**: Ollama 미기동 시 `SKIP`

### TC-S14-05 — 메모리 추가/삭제

- **유형**: `AUTO:API`
- **단계**: `POST /memory/add` → `POST /memory/delete`
- **PASS 기준**: 사용자 절대 권한(4계층 추가·삭제) 정상 반영
- **SoT 근거**: API_SPEC §5.6~5.7, CLAUDE.md §11.2
