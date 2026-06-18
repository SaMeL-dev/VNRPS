# Phase 1 — 11 프롬프트 캐싱 + 장기 안정성

> 11-B 프롬프트 캐싱(v0.2.5) + 100턴 장기 안정성(Phase 1 합격 기준).
> 장기 항목은 시간이 오래 걸리므로 메인이 명시 지시할 때만 실행. 축소판(예: 10턴) 옵션 허용.
> 양식·유형 태그는 `../README.md` 참조.

---

## 11-B 프롬프트 캐싱

### TC-CACHE-01 — 첫 턴 캐시 생성

- **유형**: `AUTO:API+LOG`
- **단계**: debug_mode ON + 새 세션 첫 턴 → SSE `token_usage` 이벤트 / 백엔드 캐시 로그 확인
- **PASS 기준**: `cache_creation_tokens > 0`, `cache_read_tokens = 0`
- **SoT 근거**: 체크리스트 11-B, API_SPEC §6.3.8(`cache_creation_tokens`/`cache_read_tokens`)
- **비고**: `ENABLE_PROMPT_CACHING` 운영 토글 ON 전제(메모리 QA3). OFF면 `SKIP`. 캐시 토큰은 SSE 페이로드 필드명 `cache_creation_tokens`/`cache_read_tokens`(Anthropic raw `*_input_tokens` 아님). `token_usage_log` 테이블은 미사용

### TC-CACHE-02 — 두 번째 턴 캐시 히트

- **유형**: `AUTO:API`
- **PASS 기준**: 두 번째 턴 SSE `token_usage`의 `cache_read_tokens > 0`
- **FAIL 신호**: 매 턴 `cache_creation_tokens`만(캐시 미작동)
- **SoT 근거**: 체크리스트 11-B, API_SPEC §6.3.8

### TC-CACHE-03 — 정적 prefix 최소 토큰

- **유형**: `AUTO:LOG`
- **단계**: 백엔드 로그에서 `_warn_if_cache_underflow` 경고 부재 확인
- **PASS 기준**: 정적 prefix 토큰이 모델별 최소(Opus 4096 / Sonnet 1024) 이상, underflow 경고 없음
- **SoT 근거**: CLAUDE.md §11.1(모델별 캐시 최소 토큰)

### TC-CACHE-04 — 토글 변경 시 캐시 무효화 최소화

- **유형**: `AUTO:LOG`
- **PASS 기준**: 토글 변경 시 Output Order 동적 suffix 이동으로 영향 최소(정적 prefix는 유지)
- **SoT 근거**: CLAUDE.md §11.x 11-B, 메모리 11-B

---

## 장기 안정성 (선택, Phase 1 합격 기준)

### TC-LONG-01 — Day 자동 부여 안정성 (VC-13)

- **유형**: `AUTO:DB`
- **단계**: N턴 진행(체크리스트 100턴, 축소 시 명시) → `sqlite3 ... "SELECT turn_id,day,time_of_day FROM turns"`
- **PASS 기준**: day 컬럼 정확/단조 증가, time_of_day 정합
- **SoT 근거**: 체크리스트 VC-13

### TC-LONG-02 — SQLite WAL 무결성 (VC-14)

- **유형**: `AUTO:DB`
- **단계**: `sqlite3 ... "PRAGMA integrity_check"`
- **PASS 기준**: `ok`
- **SoT 근거**: 체크리스트 VC-14, CLAUDE.md §11.5

### TC-LONG-03 — Gemma 트리거 순서 정합 (VC-21)

- **유형**: `AUTO:DB`
- **단계**: 5턴 임계와 `[TIME_ADVANCE: day]` 동시 발생 케이스 → 슬롯 생성 순서 확인
- **PASS 기준**: `turn_window`(short_term) 먼저 → `daily_summary`(long_term) 후속
- **FAIL 신호**: 순서 역전 / daily_summary가 short_term 경유
- **SoT 근거**: 체크리스트 VC-21, CLAUDE.md §11.3.1
- **비고**: Ollama 미기동 시 `SKIP`

### TC-LONG-04 — GPU/RAM 안정성

- **유형**: `MANUAL`
- **확인 항목**: 100턴 ComfyUI OOM·thermal throttling 없음(VC-04), 메모리 4계층 RAM 누수 없음(VC-09)
- **SoT 근거**: 체크리스트 VC-04·VC-09 — 사용자/시스템 모니터 확인 필요
