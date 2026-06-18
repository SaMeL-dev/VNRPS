# Phase 1 — 05 Branch (S-13, Should-Have)

> 특정 턴에서 새 세션 생성 + 분기점까지 데이터 복사. VC-18 중심.
> 양식·유형 태그는 `../README.md` 참조.

---

### TC-S13-01 — 분기 진입 + 제목 입력

- **유형**: `AUTO:UI`
- **전제**: 다수 턴 누적 세션(테스트는 5~10턴으로 축소 가능, 체크리스트는 50턴)
- **단계**: turn N ⋯ → 분기 → ConfirmDialog "분기 제목 입력" → 제목 입력
- **PASS 기준**: 분기 다이얼로그 표시 + 제목 입력 가능
- **SoT 근거**: SPEC §3.x S-13, UI_SPEC TurnMenu·ConfirmDialog

### TC-S13-02 — 분기 SSE 시퀀스

- **유형**: `AUTO:API`
- **단계**: `curl -N POST /scene/branch {turn_id, title}` → SSE 수신
- **PASS 기준**: `branch_started` → `branch_progress`×N → `branch_completed`
- **FAIL 신호**: branch_completed 미수신 / `branch_failed` + 폴더 cleanup(복사 실패)
- **SoT 근거**: API_SPEC §5.17·§6, SPEC §4.4(ChromaDB 복사 실패)

### TC-S13-03 — 새 세션 자동 전환 + 데이터 복사

- **유형**: `AUTO:DB`
- **단계**: 새 세션 UUID 폴더 확인 → `session.db` turns 1~N 동일 / `scene_cache/` 이미지 복사 / `chroma_db/` 임베딩 복사
- **PASS 기준**: 새 세션 turn 1~N 부모와 동일, 이미지·임베딩 복사 완료
- **FAIL 신호**: 복사 누락 / turn 수 불일치
- **SoT 근거**: SPEC §5.2 S-13(VC-18), CLAUDE.md §11.6 폴더 구조

### TC-S13-04 — 부모 세션 보존 + parent_session_id

- **유형**: `AUTO:DB`
- **단계**: 부모 세션 그대로 존재 확인 + (부모 삭제 시에도 자식 세션 `parent_session_id` 그대로 유지 — KEEP)
- **PASS 기준**: 부모 보존, 부모 삭제해도 자식 세션 잔존 + `parent_session_id` 값 KEEP(NULL화 안 함)
- **SoT 근거**: 체크리스트 S-13, 메모리 11-A(parent_session_id KEEP)

### TC-S13-05 — 분기 진행 중 입력 차단

- **유형**: `AUTO:UI`
- **PASS 기준**: 분기 진행 중 Composer 비활성
- **SoT 근거**: SPEC §4.4(분기 진행 중 새 입력)
