# Phase 1 — 08 DebugConsole (S-16)

> 디버그 콘솔 7탭 + 토큰 사용량(캐시 토큰 포함). debug_mode 게이트.
> 양식·유형 태그는 `../README.md` 참조.

---

### TC-S16-01 — 단축키 토글 + debug_mode 게이트

- **유형**: `AUTO:UI`
- **단계**: debug_mode ON에서 `Ctrl+Shift+D`(`browser_press_key`) → DebugConsole 토글 / OFF에서 비활성 확인
- **PASS 기준**: ON 시 토글 동작, OFF 시 단축키 무반응
- **SoT 근거**: SPEC §4.3 S-16, UI_SPEC DebugConsole

### TC-S16-02 — Prompts 탭 (9단계 조립)

- **유형**: `AUTO:UI`
- **PASS 기준**: 9단계 조립 프롬프트 색상 코딩 표시
- **SoT 근거**: SPEC §3.x S-16, ARCHITECTURE 프롬프트 조립

### TC-S16-03 — Responses 탭 (raw + 메타 파싱)

- **유형**: `AUTO:UI`
- **PASS 기준**: LLM raw 응답 + 메타 태그 5종 파싱 결과 표시
- **SoT 근거**: CLAUDE.md §11.3

### TC-S16-04 — Token Usage 탭 (캐시 토큰)

- **유형**: `AUTO:UI`
- **단계**: debug_mode ON에서 턴 진행 → DebugConsole Token Usage 탭 snapshot + SSE `token_usage` 이벤트(debug 모드만 발화) 대조
- **PASS 기준**: turn_id별 input/output + 누적 + `cache_read_tokens`/`cache_creation_tokens` 표시
- **FAIL 신호**: 캐시 토큰 필드 미표시
- **SoT 근거**: 체크리스트 S-16, API_SPEC §6.3.8(`token_usage` SSE 페이로드)
- **비고**: 캐시 토큰은 SSE `token_usage` 페이로드로만 전달됨. `token_usage_log` 테이블은 코드가 INSERT하지 않으므로 sqlite3 대조 불가(검증 메서드 정정)

### TC-S16-05 — Memory 탭 (slot_type 라벨)

- **유형**: `AUTO:UI`
- **PASS 기준**: working_context + short_term(slot_type 라벨 `turn_window`/`daily_summary`) + long_term 표시
- **SoT 근거**: CLAUDE.md §11.3.1, §15.3

### TC-S16-06 — SSE Stream 탭 (17종 raw)

- **유형**: `AUTO:UI`
- **PASS 기준**: 직전 턴 SSE 이벤트 raw 표시(README §3.2 17종 범위)
- **SoT 근거**: 체크리스트 S-16

### TC-S16-07 — Errors 탭

- **유형**: `AUTO:UI`
- **PASS 기준**: 거부 감지 + 외부 서비스 타임아웃 로그 표시
- **SoT 근거**: 체크리스트 S-16
