# VNRPS 테스트케이스 — 양식·운영 가이드

> 이 폴더는 `qa-agent` 서브에이전트가 읽고 실행하는 **기능 테스트 명세**다.
> 사용자가 눈/귀로 판단하던 `phase1_user_checklist.md`를 **기계 검증 가능한 형태**로 변형한 것.
> 작성 주체: 메인 에이전트 (SPEC.md 기반). 수정 주체: 메인 에이전트만.

---

## 1. 폴더 구조

```
docs/testcase/
├── README.md                     # 본 문서 (양식·운영 가이드)
├── phase1/                        # Phase 1 (라나 단일 캐릭터 MVP) 테스트케이스
│   ├── 00_preflight.md            # 외부 서비스·파일 정합성 사전 점검
│   ├── 01_onboarding_coreloop.md  # S-01 ~ S-04
│   ├── 02_settings.md             # S-05 ~ S-07
│   ├── 03_regen.md                # S-08, S-09
│   ├── 04_turn_edit.md            # S-10 ~ S-12
│   ├── 05_branch.md               # S-13
│   ├── 06_memory_edit.md          # S-14
│   ├── 07_error_recovery.md       # S-15 + 외부 서비스 다운
│   ├── 08_debug.md                # S-16
│   ├── 09_session_episode.md      # S-17 ~ S-20
│   ├── 10_gauge_safety.md         # S-21 ~ S-23 (게이지·Mental Stability·User Boundary)
│   └── 11_caching_longrun.md      # 11-B 프롬프트 캐싱 + 장기 안정성
└── reports/                       # qa-agent 산출 리포트 (gitignore 처리, 휘발성)
    └── REPORT_TEMPLATE.md         # 리포트 양식 (커밋됨)
```

Phase 2 이후 신규 스코프는 `docs/testcase/phase2/` 신설.

---

## 2. 테스트케이스 항목 양식

각 항목은 다음 필드를 가진다. `phase1_user_checklist.md`의 커버리지를 계승하되 **검증 수단·판정 기준·실행 채널**을 명시했다.

```markdown
### TC-S01-01 — 작품 카드 표시

- **유형**: `AUTO:UI`
- **시나리오**: S-01 (SPEC §3.1)
- **전제**: 백엔드/프론트 기동 완료, `/stories` 응답에 lana_default 포함
- **단계**:
  1. `/` 진입
  2. EpisodesBrowser 렌더 대기
- **검증 수단**: Playwright `browser_snapshot` → "라나" 텍스트 + 작품 카드 노드 존재
- **PASS 기준**: 라나 작품 카드 1개 이상 렌더, 썸네일 또는 placeholder 표시
- **FAIL 신호**: 카드 미렌더 / 콘솔 에러 / `/stories` 4xx·5xx
- **SoT 근거**: SPEC §3.1 S-01, UI_SPEC §5.1, API_SPEC §5.22 `GET /stories`
```

### 2.1 `유형` 태그 (실행 채널)

| 태그 | 의미 | qa-agent 실행 수단 |
| --- | --- | --- |
| `AUTO:UI` | 프론트 UI 흐름·렌더·클릭 검증 | Playwright MCP (browser_navigate / click / type / snapshot / console_messages) |
| `AUTO:API` | 백엔드 HTTP/SSE 계약 검증 | `curl` (Bash) — 응답 코드·바디·SSE 이벤트 시퀀스 |
| `AUTO:DB` | session.db 상태 검증 | `sqlite3` (Bash) — 테이블 row·JSON 필드 |
| `AUTO:LOG` | 서버 로그 패턴 검증 | `logs/qa/*.log` grep |
| `MANUAL` | 사람만 판단 (톤·음질·화질·동기화 체감) | qa-agent는 SKIP 처리 + 리포트에 `사용자 확인 필요` 분류 |

> **UI 드리프트 탐지가 핵심 목적**: STEP별 개발에서 누락·임의 변경된 UI를 `AUTO:UI`가 SPEC/UI_SPEC 기대값과 대조해 잡아낸다. 한 항목이 여러 채널을 동시에 쓰면 `AUTO:UI+API` 처럼 병기한다.

### 2.2 판정 규칙

- `PASS`: PASS 기준 전부 충족
- `FAIL`: FAIL 신호 1개 이상 또는 PASS 기준 미충족 — 리포트에 재현 단계 + 로그/SSE 페이로드 첨부
- `BLOCKED`: 선행 TC 실패로 진입 불가 (예: 첫 턴 실패 시 Regen 테스트 BLOCKED)
- `SKIP`: `MANUAL` 항목 또는 전제 미충족(외부 서비스 다운 등)

---

## 3. 환경 기준값 (qa-agent 하드코딩 금지, 본 표 참조)

| 항목 | 값 |
| --- | --- |
| 백엔드 | `uvicorn vnrps.main:app` (cwd `backend/`), `http://127.0.0.1:8000` |
| 프론트 | `npm run dev` (cwd `frontend/`), `http://127.0.0.1:5173` |
| 기본 헤더 | `X-User-Id: local`, `X-Session-Id: default` |
| 스토리 ID | `lana_default` |
| 외부 서비스 | ComfyUI :8188 / GPT-SoVITS :9880 / Ollama :11434 |
| 세션 DB | `stories/lana_default/users/local/sessions/{session_id}/session.db` |

### 3.1 실제 구현 엔드포인트 (검증 대상)

`/scene/{state,turn,turns,image/{id},audio/{id},branch,turn/regenerate,turn/regenerate/select}`,
`/memory/{list,detail/{id},edit,add,delete}`, `/turn/{edit,delete}`,
`/settings`(GET·PATCH), `/llm/switch`, `/sessions`(GET·POST), `/sessions/{id}`(PATCH·DELETE),
`/sessions/rebuild_index`, `/sessions/{id}/thumbnails`, `/stories`, `/health`

### 3.2 SSE 이벤트 (turn/regen/branch 스트림 검증용)

`turn_started · text_chunk · audio_fragment · scene_image · suggestions · memory_updated · token_usage · turn_complete · refusal_detected · turn_paused · regen_started · regen_completed · branch_started · branch_progress · branch_completed · branch_failed · error · debug_capture` (API_SPEC §6 — 총 18종, v0.2.18 debug_capture 추가)

---

## 4. QA 운영 플로우

```
사용자: "qa-agent로 phase1 02_settings 테스트 돌려줘"
   ↓
[메인 에이전트] qa-agent 디스패치 (대상 phase·파일 지정)
   ↓
[qa-agent]
  1. 대상 testcase 파일 Read
  2. logs/qa/ 정리 후 backend·frontend background 기동 → 로그 파일 리다이렉트
  3. /health + 외부 서비스 헬스체크 → 미기동 항목 SKIP 마킹
  4. 항목별 실행 (AUTO:UI/API/DB/LOG), MANUAL은 SKIP
  5. PASS/FAIL/BLOCKED/SKIP 집계 + 증거(SSE·로그·DB·스크린샷) 수집
  6. docs/testcase/reports/REPORT_{phase}_{YYYYMMDD_HHMM}.md 작성
  7. 기동한 서버 종료 + 결과 요약을 메인에 반환
   ↓
[메인 에이전트] 리포트 수신 → FAIL/BLOCKED 요약을 사용자에게 보고 + 영역별 수정안 제시
   ↓
[사용자] 수정 승인
   ↓
[메인 에이전트] 영역별 서브에이전트 디스패치 (아래 §5 매핑)
```

### 5. FAIL 영역별 수정 디스패치 매핑

| FAIL 성격 | 디스패치 대상 |
| --- | --- |
| UI 렌더·컴포넌트 누락/드리프트 | `frontend-agent` |
| API 계약·SSE·오케스트레이션 위반 | `backend-agent` |
| DB 상태·영속화·스키마 정합 | `db-agent` |
| 메모리 4계층·요약·임베딩 | `memory-agent` |
| SoT(문서) 위반·환각 | `compliance-agent` |
| 외부 서비스(TTS/ComfyUI/Ollama) 연동 | `integration-agent` |
| 페르소나 톤·게이지 정의 | `story-agent` |

---

## 6. 원칙

- qa-agent는 **읽기·검증 전용**. 코드 수정 금지 (Edit 권한 없음). `reports/`에만 Write.
- 테스트케이스는 SoT(SPEC/API_SPEC/UI_SPEC/ARCHITECTURE)에서 도출. 환각 엔드포인트·이벤트 금지.
- 구현이 SPEC과 다르면 그것이 곧 FAIL — qa-agent는 "구현에 맞춰" 판정 기준을 완화하지 않는다.
