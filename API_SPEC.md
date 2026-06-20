# VNRPS API Specification

> **Project:** VNRPS (Visual Novel Role Playing Service)
> **Version:** 0.2.18 (`debug_capture` 신규 SSE 이벤트 추가 — SSE 17→18종, DebugConsole Prompts/Responses 전달 채널. Forbidden 9 정식 패치)
> **Last Updated:** 2026-06-20
> **참조 문서:** `ARCHITECTURE.md`

---

## 0. 문서 목적

이 문서는 VNRPS 백엔드(FastAPI)와 프론트엔드(React) 사이의 API 계약을 정의함. 추가로 외부 의존성(Claude API, Gemini API, GPT-SoVITS, ComfyUI, Ollama) 호출 형태도 명세에 포함.

본 문서는 단일 진실 공급원(Single Source of Truth) 역할을 함. Claude Code Agent가 backend·frontend 양쪽 구현 시 본 문서를 참조해야 하며, 메인 세션 합의 없이 임의 변경 금지.

---

## 1. 목차

1. 문서 목적
2. 목차
3. 공통 규약 (Base URL, 헤더, 에러 포맷, 직렬화)
4. 세션 모델
5. REST 엔드포인트
   - 5.1 `POST /scene/turn` (메인 턴 처리, SSE)
   - 5.2 `GET /scene/state` (씬 상태 조회)
   - 5.3 `POST /memory/list` (메모리 목록)
   - 5.4 `GET /memory/detail/{entry_id}` (메모리 상세)
   - 5.5 `POST /memory/edit` (메모리 편집)
   - 5.6 `POST /memory/add` (메모리 수동 추가)
   - 5.7 `POST /memory/delete` (메모리 삭제, 다중)
   - 5.8 `POST /llm/switch` (메인 LLM 전환)
   - 5.9 `POST /story/load` (스토리 로드)
   - 5.10 `GET /settings` / `PATCH /settings` (설정)
   - 5.11 `GET /scene/image/{turn_id}` (이미지 정적 서빙, 옵션)
   - 5.12 `GET /health` (헬스체크)
   - 5.13 `POST /scene/turn/regenerate` (마지막 턴 재생성, SSE) — v0.2.0 신규
   - 5.14 `POST /scene/turn/regenerate/select` (재생성 후보 선택) — v0.2.0 신규
   - 5.15 `POST /turn/edit` (턴 수정) — v0.2.0 신규
   - 5.16 `POST /turn/delete` (턴 삭제) — v0.2.0 신규
   - 5.17 `POST /scene/branch` (분기 세션 생성, SSE) — v0.2.0 신규
   - 5.18 `GET /sessions` (세션 목록) — v0.2.0 신규
   - 5.19 `POST /sessions` (세션 생성) — v0.2.0 신규
   - 5.20 `PATCH /sessions/{session_id}` (세션 메타 갱신) — v0.2.0 신규
   - 5.21 `DELETE /sessions/{session_id}` (세션 삭제) — v0.2.0 신규
   - 5.22 `GET /stories` (작품 목록) — v0.2.0 신규
   - 5.23 `GET /sessions/{session_id}/thumbnails` (세션 썸네일 후보 목록) — v0.2.11 신규
6. SSE 이벤트 프로토콜
7. 외부 서비스 호출 명세
8. LLM 프롬프트 조립 순서
9. 거부 감지 패턴
10. 에러 처리 정책
11. 데이터 스키마 (pydantic 모델 + SQLAlchemy ORM 매핑)

---

## 3. 공통 규약

### 3.1 Base URL

```
http://127.0.0.1:8000
```

로컬 단일 사용자 전제. CORS는 `http://127.0.0.1:5173` (Vite 기본 포트) 허용.

### 3.2 공통 헤더

| 헤더 | 필수 | 값 | 비고 |
|---|---|---|---|
| `Content-Type` | 요청 시 | `application/json` | 기본 |
| `Accept` | SSE 엔드포인트 | `text/event-stream` | `/scene/turn`, `/scene/turn/regenerate`, `/scene/branch` |
| `X-User-Id` | 선택 (MVP) | 임의 문자열 | MVP에선 미전송 시 `local` 자동 적용. 클라우드 진입 시 필수화 (v0.2.0 신규) |
| `X-Session-Id` | 선택 (MVP) | UUID v4 또는 `default` | MVP에선 미전송 시 `default` 자동 적용. 분기 발생 시 UUID v4 활성 |
| `X-Story-Id` | 선택 | 스토리 폴더명 | 미전송 시 `config.story.active` 사용 |

### 3.3 에러 포맷 (공통)

모든 에러 응답은 다음 JSON 구조 따름:

```json
{
  "error": {
    "code": "MEMORY_NOT_FOUND",
    "stage": "memory_lookup",
    "message": "Entry id 'lt_42' not found in long-term memory.",
    "details": {
      "entry_id": "lt_42"
    }
  }
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `code` | string | 머신 판독용 에러 코드 (대문자 SNAKE_CASE) |
| `stage` | string | 발생 단계 (`memory_lookup`, `llm_call`, `tts_call`, `image_call`, `validation`, `internal`) |
| `message` | string | 사람 판독용 메시지 (한국어 허용) |
| `details` | object | 디버그용 부가 정보 (선택) |

HTTP 상태 코드는 의미에 맞게 사용:
- `400` 잘못된 요청 (스키마 위반, 잘못된 파라미터)
- `404` 리소스 없음 (메모리 entry, 스토리 폴더 등)
- `409` 충돌 (메모리 동시 편집 등)
- `502` 외부 서비스 실패 (Claude/Gemini/TTS/ComfyUI/Ollama 다운)
- `503` 외부 서비스 일시 한도 초과 (rate limit)
- `500` 내부 에러

### 3.4 직렬화 규약

- 모든 JSON 키는 `snake_case`
- 시각 표기: ISO 8601 (`2026-05-06T14:30:00+09:00`)
- 바이너리 데이터: base64 (audio fragment, scene image)
- enum 값은 소문자 문자열 (`"claude"`, `"gemini"`, `"full"`, `"dialogue_only"`)

### 3.5 비동기 / 스트리밍 정책

- `/scene/turn` 만 SSE
- 나머지 엔드포인트는 일반 JSON 응답
- 백엔드 내부에서 외부 서비스 호출은 모두 `httpx.AsyncClient` 비동기

---

## 4. 세션 모델

### 4.1 식별자 정책 (MVP / 클라우드 진입 분리, v0.2.0 갱신)

ARCHITECTURE v0.2.3 결정에 따라 폴더 구조는 `users/{user_id}/sessions/{session_id}/` 반영. MVP는 user_id=local 고정 + session_id 동적 활성화.

**MVP (현재)**
- `X-User-Id` 헤더 없거나 빈 값이면 백엔드가 `"local"`로 강제 치환
- `X-Session-Id` 헤더 없거나 빈 값이면 백엔드가 `"default"`로 강제 치환
- 분기·신규 세션 생성 시 백엔드가 UUID v4 발급 → 응답에 포함 → 클라이언트가 이후 헤더로 사용
- 같은 user_id 하위 여러 session_id 병행 가능 (UI는 한 번에 하나만 활성)

**클라우드 진입 후 (Nice-to-Have)**
- 클라이언트가 인증 토큰에서 user_id 추출, 헤더에 실어 보냄
- `local`도 정상 user_id 중 하나로 취급 (마이그레이션 불필요)
- 신규 사용자 생성·로그인 흐름은 본 문서 범위 외

### 4.2 폴더 매핑 (v0.2.0 갱신)

```
stories/
└── {story_id}/
    └── users/
        └── {user_id}/                # MVP는 "local"
            └── sessions/
                └── {session_id}/     # MVP 기본 "default" + 분기 시 UUID v4
                    ├── session.db    # SQLite 통합 영속화
                    ├── chroma_db/    # 벡터 DB
                    └── scene_cache/  # 이미지 캐시
                        ├── {turn_id}.png
                        └── {turn_id}_regen_{n}.png  # 휘발성
```

### 4.3 세션 메타 (sessions 테이블, v0.2.0 신규)

```python
class Session:
    session_id: str                   # UUID v4 또는 "default"
    story_id: str
    user_id: str
    title: str                        # 사용자 지정 또는 자동 ("에피소드 N")
    thumbnail_path: str | None        # None이면 작품 썸네일 상속
    created_at: datetime
    last_played_at: datetime
    turn_count: int
    parent_session_id: str | None     # 분기 시 부모 session_id
    branched_from_turn_id: int | None # 분기 시점 turn_id
```

---

## 5. REST 엔드포인트

### 5.1 `POST /scene/turn` (메인 턴 처리, SSE 응답)

#### 5.1.1 개요
사용자 입력을 받아 한 턴의 전체 흐름(컨텍스트 조립 → LLM 호출 → TTS·이미지 병렬 처리 → 메모리 갱신)을 수행. 결과는 SSE로 스트리밍.

#### 5.1.2 요청

```http
POST /scene/turn HTTP/1.1
Content-Type: application/json
Accept: text/event-stream
X-User-Id: local
X-Session-Id: default
X-Story-Id: lana_default

{
  "user_input": "*그녀의 옆에 앉으며* 오늘은 좀 어땠어?",
  "overrides": {
    "voice_mode": "dialogue_only",
    "image_enabled": true,
    "suggestions_enabled": true,
    "active_provider": "claude"
  }
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `user_input` | string | ✓ | 사용자 입력 원문. 마크업(`*...*`, `"..."`) 그대로 전달 |
| `overrides` | object | ✗ | 이 턴에 한정한 설정 오버라이드. 미전송 시 `GET /settings` 값 사용 |
| `overrides.voice_mode` | enum | ✗ | `"full"` \| `"dialogue_only"` |
| `overrides.image_enabled` | bool | ✗ | 이 턴에 이미지 생성할지 |
| `overrides.suggestions_enabled` | bool | ✗ | 이 턴에 추천답변 출력할지 |
| `overrides.active_provider` | enum | ✗ | `"claude"` \| `"gemini"` |

#### 5.1.3 응답

`Content-Type: text/event-stream`

이벤트 시퀀스 표준 패턴:

```
event: turn_started
data: {"turn_id": 142, "input_received_at": "2026-05-06T14:30:00+09:00"}

event: text_chunk
data: {"text": "*라나는 책을 탁 덮었다.*\n", "index": 0}

event: text_chunk
data: {"text": "\"왔어?♡ ", "index": 1}

event: audio_fragment
data: {"audio_b64": "UklGRi...", "index": 0, "sentence": "왔어?♡", "format": "wav", "sample_rate": 32000}

event: text_chunk
data: {"text": "오늘은 또 뭘 들고 왔는데?♡\"", "index": 2}

event: scene_image
data: {"image_b64": "iVBORw0KGgo...", "prompt": "1girl, takimoto_hifumi, ...", "format": "png"}

event: audio_fragment
data: {"audio_b64": "UklGRi...", "index": 1, "sentence": "오늘은 또 뭘 들고 왔는데?♡", "format": "wav", "sample_rate": 32000}

event: suggestions
data: {"items": ["...옵션1...", "...옵션2...", "...옵션3..."]}

event: memory_updated
data: {"tier": "short_term", "entry_id": "st_007", "action": "added"}

event: token_usage
data: {"input_tokens": 1240, "output_tokens": 412, "model": "claude-opus-4-7", "cost_usd": 0.0892, "cache_read_tokens": 4523, "cache_creation_tokens": 0}

event: turn_complete
data: {"turn_id": 142, "duration_ms": 4820, "completed_at": "2026-05-06T14:30:04+09:00"}
```

이벤트 종류와 페이로드 상세는 §6 참조.

#### 5.1.4 거부 감지 흐름

```
event: turn_started
data: {...}

event: refusal_detected
data: {"retry_count": 0, "detected_pattern": "I can't continue", "raw_excerpt": "..."}

(백엔드 자동 retry 1회)

event: refusal_detected
data: {"retry_count": 1, "detected_pattern": "I cannot engage", "raw_excerpt": "...", "user_action_required": true}

event: turn_paused
data: {"reason": "refusal_max_retry", "options": ["retry", "switch_to_gemini", "skip"]}
```

이후 클라이언트는 `POST /llm/switch` 또는 사용자 직접 재요청으로 후속 처리.

`turn_paused` 이벤트는 SSE 연결을 유지한 채 사용자 결정 대기 상태로 진입함을 나타냄. MVP에선 단순화를 위해 `turn_paused` 후 SSE 연결 종료, 클라이언트가 새 요청 시작.

#### 5.1.5 동시 요청 정책

같은 `X-Session-Id`로 진행 중인 `/scene/turn`, `/scene/turn/regenerate`, `/scene/branch` 중 하나라도 있을 때 새 요청 도착하면 `409 CONFLICT` 반환:

```json
{
  "error": {
    "code": "TURN_IN_PROGRESS",
    "stage": "validation",
    "message": "이전 턴이 아직 진행 중입니다.",
    "details": {"current_turn_id": 142, "operation": "regenerate"}
  }
}
```

다른 세션 ID끼리는 동시 진행 가능.

#### 5.1.6 다음 턴 진입 시 Regenerate 후보 cleanup (v0.2.0 신규)

`/scene/turn` 호출 시점에 백엔드는:
1. 현재 세션의 `regen_candidates` 테이블에서 선택되지 않은 후보 row 모두 DELETE
2. `scene_cache/` 내 `{turn_id}_regen_{n}.png` 파일 중 선택본 외 모두 삭제
3. 선택된 candidate가 있으면 해당 텍스트가 이미 turns 테이블의 마지막 turn에 정착되어 있음을 검증

이 cleanup은 트랜잭션으로 처리하며, 실패 시 새 턴 진행 거부 (`409 REGEN_CLEANUP_FAILED`).

---

### 5.2 `GET /scene/state`

#### 5.2.1 개요
현재 활성 세션의 씬 상태 조회. 프론트가 새로고침되거나 페이지 진입 시 호출.

v0.2.0에서 Regenerate 후보 풀 복원 데이터 + 세션 메타가 응답에 포함됨.

#### 5.2.2 요청
```http
GET /scene/state HTTP/1.1
X-User-Id: local
X-Session-Id: default
X-Story-Id: lana_default
```

#### 5.2.3 응답 (200)
```json
{
  "session_id": "default",
  "story_id": "lana_default",
  "user_id": "local",
  "current_turn_id": 142,
  "day": 3,
  "time_of_day": "저녁",
  "last_text": "*라나는 책을 탁 덮었다.*\n\"왔어?♡ 오늘은 또 뭘 들고 왔는데?♡\"",
  "last_image_url": "/scene/image/142",
  "last_image_b64": null,
  "active_provider": "claude",
  "voice_mode": "dialogue_only",
  "image_enabled": true,
  "suggestions_enabled": true,
  "is_turn_in_progress": false,
  "session_meta": {
    "title": "라나와의 첫 만남",
    "thumbnail_path": null,
    "created_at": "2026-05-10T12:00:00+09:00",
    "last_played_at": "2026-05-14T14:30:00+09:00",
    "turn_count": 142,
    "parent_session_id": null,
    "branched_from_turn_id": null
  },
  "regen_state": {
    "has_candidates": true,
    "candidate_count": 3,
    "selected_candidate_id": 1,
    "candidates": [
      {
        "candidate_id": 0,
        "text": "*라나는 책을 탁 덮었다.* ...",
        "image_url": "/scene/image/142?regen=0",
        "suggestions": ["...", "...", "..."],
        "created_at": "2026-05-14T14:28:00+09:00"
      },
      {
        "candidate_id": 1,
        "text": "*라나는 시선을 들지 않은 채 페이지를 넘겼다.* ...",
        "image_url": "/scene/image/142?regen=1",
        "suggestions": ["...", "...", "..."],
        "created_at": "2026-05-14T14:29:00+09:00"
      },
      {
        "candidate_id": 2,
        "text": "*그녀가 어깨를 들썩였다.* ...",
        "image_url": "/scene/image/142?regen=2",
        "suggestions": ["...", "...", "..."],
        "created_at": "2026-05-14T14:30:00+09:00"
      }
    ]
  }
}
```

`last_image_b64`는 캐시 미스 시 null. 프론트는 `last_image_url` 사용.

**`regen_state` 동작 (v0.2.0 신규)**
- `has_candidates: false`면 다른 필드 모두 null. 답변 비교 UI 비활성
- `has_candidates: true`면 프론트가 `RegenCompareBar`를 활성화하고 `selected_candidate_id`로 현재 표시 후보 결정
- `candidates[].text`는 메타 태그 제거된 정제본
- 강제 새로고침 후에도 동일한 후보 풀 복원 가능

**게이지·단계 초기 로드 (Phase 2 확장 예정, v0.2.15 메모)**
- v0.2.15는 본 응답에 `relations[]` / `stages` 필드 미포함. 프론트 `GaugePanel`은 `POST /memory/list(tier=relations)` fallback으로 `rel_gauge_<character>` 항목을 추출하여 초기 게이지 값 로드 (§5.3)
- Phase 2 목표: 본 응답에 `relations: Array<{character_id, display_name, gauge_state}>` + `stages: {current_level, allowed[], forbidden[]}` 합성 반환 (백엔드 `memory_repo.get_gauge_state()` + `story_loader.load_stages()` 결과 직렬화). 이때 fallback 경로 폐기
- 실시간 갱신은 SSE `memory_updated.trigger="gauge_changed"`로 분기 처리 (§6.3.7)

---

### 5.3 `POST /memory/list`

#### 5.3.1 개요
지정 계층의 메모리 목록 조회. 메모리 편집 UI(요약 메모리 모달)에서 사용. 페이지네이션은 커서 기반(`updated_at` 기준)으로 일관성 확보.

#### 5.3.2 요청
```json
{
  "tier": "long_term",
  "sort": "recent",
  "cursor": "2026-05-06T13:00:00+09:00",
  "limit": 20,
  "fields": ["entry_id", "title", "day", "time_of_day", "updated_at"]
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `tier` | enum | ✓ | `"working"` \| `"short_term"` \| `"long_term"` \| `"relations"` \| `"goals"` |
| `sort` | enum | ✗ | `"recent"`(기본) \| `"oldest"` \| `"day_asc"` \| `"day_desc"` |
| `cursor` | string | ✗ | 직전 응답의 `next_cursor` 그대로 전달. 초회는 미전송 |
| `limit` | int | ✗ | 1~50, 기본 20 |
| `fields` | string[] | ✗ | 응답에 포함할 필드 한정. 미전송 시 기본 세트 |

#### 5.3.3 응답 (200)
```json
{
  "tier": "long_term",
  "total": 88,
  "items": [
    {
      "entry_id": "lt_087",
      "title": "업무 종료",
      "day": 1,
      "time_of_day": "오후",
      "updated_at": "2026-05-06T12:50:00+09:00"
    },
    {
      "entry_id": "lt_086",
      "title": "작업실 독서",
      "day": 1,
      "time_of_day": "오후",
      "updated_at": "2026-05-06T12:30:00+09:00"
    }
  ],
  "next_cursor": "2026-05-06T12:30:00+09:00",
  "has_more": true
}
```

목록 응답은 `summary` 본문 미포함(가벼움). 사용자가 펼치면 `/memory/detail`로 lazy fetch.

`relations`, `goals` 계층은 자료 형태 차이로 응답 스키마 일부 다름:
- `relations`: `{entry_id, character, relationship_type, summary}`
- `goals`: `{entry_id, character, goal, status}`

---

### 5.4 `GET /memory/detail/{entry_id}`

#### 5.4.1 개요
특정 메모리 엔트리의 전체 본문 조회.

#### 5.4.2 요청
```http
GET /memory/detail/lt_087 HTTP/1.1
X-Session-Id: default
X-Story-Id: lana_default
```

#### 5.4.3 응답 (200)
```json
{
  "entry_id": "lt_087",
  "tier": "long_term",
  "title": "업무 종료",
  "summary": "DAY 1 늦은 오후 승준이 내일 출근을 위한 업무를 모두 마무리함. 승준이 라나에게 달려들어 안기며 함께할 다음 활동을 기대함. 라나가 미리 생각해둔 '같이 할 일'을 실행하기 위한 준비를 마침.",
  "day": 1,
  "time_of_day": "오후",
  "characters": ["승준", "라나"],
  "turn_id_range": [12, 17],
  "created_at": "2026-05-06T12:50:00+09:00",
  "updated_at": "2026-05-06T12:50:00+09:00",
  "edited_by_user": false
}
```

#### 5.4.4 응답 (404)
```json
{
  "error": {
    "code": "MEMORY_NOT_FOUND",
    "stage": "memory_lookup",
    "message": "Entry id 'lt_999' not found.",
    "details": {"entry_id": "lt_999", "tier": "long_term"}
  }
}
```

---

### 5.5 `POST /memory/edit`

#### 5.5.1 개요
메모리 엔트리의 필드 수정. ARCHITECTURE 결정에 따라 모든 필드 수정 가능(옵션 C).

LLM 환각·백엔드 버그로 잘못 저장된 메모리를 사용자가 직접 교정하는 경로. 사용자가 절대자라는 설계 원칙 반영.

#### 5.5.2 요청
```json
{
  "entry_id": "lt_087",
  "tier": "long_term",
  "patch": {
    "title": "업무 종료 후 라나와 합류",
    "summary": "DAY 1 늦은 오후 승준이 업무를 마치고 라나와 합류. 라나가 다음 활동을 미리 준비해둔 상태.",
    "day": 1,
    "time_of_day": "저녁",
    "characters": ["승준", "라나"]
  }
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `entry_id` | string | ✓ | 대상 엔트리 ID |
| `tier` | enum | ✓ | 계층 |
| `patch` | object | ✓ | 수정할 필드들. 부분 갱신(PATCH 의미). 미포함 필드는 변경 X |

수정 가능 필드 (계층별):
- `working`: 수정 불가 (직전 N턴 원문은 시스템 자동 관리)
- `short_term`, `long_term`: `title`, `summary`, `day`, `time_of_day`, `characters`
- `relations`: `relationship_type`, `summary`
- `goals`: `goal`, `status`

#### 5.5.3 응답 (200)
```json
{
  "entry_id": "lt_087",
  "tier": "long_term",
  "updated_fields": ["title", "summary", "time_of_day"],
  "updated_at": "2026-05-06T14:35:00+09:00",
  "edited_by_user": true
}
```

#### 5.5.4 부수 동작
- `summary` 또는 `title`이 수정되면 해당 엔트리의 embedding 재생성 후 ChromaDB 갱신
- `edited_by_user: true`로 마킹 → LLM 요약 재실행 시 사용자 편집본 보존

---

### 5.6 `POST /memory/add`

#### 5.6.1 개요
사용자가 메모리 엔트리를 수동 추가. 메모리 조회 UI의 "추가" 버튼 또는 `⋯` 메뉴의 "위에 추가" / "아래에 추가"에서 호출.

#### 5.6.2 요청
```json
{
  "tier": "long_term",
  "entry": {
    "title": "라나가 처음으로 진심을 보인 순간",
    "summary": "DAY 2 밤. 라나가 평소 메스가키 톤을 풀고 승준에게 처음으로 두려움을 고백함.",
    "day": 2,
    "time_of_day": "밤",
    "characters": ["라나", "승준"]
  },
  "anchor": {
    "relative_to": "lt_087",
    "position": "above"
  }
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `tier` | enum | ✓ | 추가할 계층 |
| `entry` | object | ✓ | 엔트리 본문 |
| `anchor` | object | ✗ | 삽입 위치. 미전송 시 최신순 맨 앞 |
| `anchor.relative_to` | string | ✗ | 기준 엔트리 ID |
| `anchor.position` | enum | ✗ | `"above"` \| `"below"` |

`anchor`는 시간순 정렬 기준 위·아래. 내부적으로 기준 엔트리의 `updated_at` 기준 ±1초로 처리.

`short_term` / `long_term` 추가 시 `entry`에 `turn_id_start` / `turn_id_end`(NOT NULL)를 생략하면 백엔드가 자동 도출한다: `anchor` 지정 시 기준 엔트리의 턴 범위(`turn_id_start` / `turn_id_end`)를 상속, 미지정 시 현재 세션 `turns`의 `max(turn_id)`(턴 0개면 0)를 start=end로 채운다. `entry`에 명시한 값이 있으면 그 값을 우선한다. `relations` / `goals`는 turn_id 컬럼이 없어 해당 없음.

#### 5.6.3 응답 (201)
```json
{
  "entry_id": "lt_088",
  "tier": "long_term",
  "created_at": "2026-05-06T14:40:00+09:00",
  "edited_by_user": true
}
```

---

### 5.7 `POST /memory/delete`

#### 5.7.1 개요
메모리 엔트리 삭제. 단일·다중 모두 지원. 메모리 조회 UI 편집 모드의 다중 선택 삭제와 `⋯` 메뉴의 단일 삭제 모두 이 엔드포인트로 처리.

#### 5.7.2 요청
```json
{
  "tier": "long_term",
  "entry_ids": ["lt_087", "lt_085", "lt_080"]
}
```

#### 5.7.3 응답 (200)
```json
{
  "tier": "long_term",
  "deleted": ["lt_087", "lt_085", "lt_080"],
  "not_found": [],
  "deleted_at": "2026-05-06T14:45:00+09:00"
}
```

부분 실패 시 `deleted`와 `not_found`로 분리 반환. 200 유지(다중 삭제는 부분 성공도 정상 응답).

#### 5.7.4 부수 동작
- 삭제 엔트리의 ChromaDB embedding도 같이 삭제
- 단기·장기 계층은 영구 삭제. 휴지통 없음 (MVP)

---

### 5.8 `POST /llm/switch`

#### 5.8.1 개요
메인 LLM 수동 전환. `refusal_detected` 후 사용자 선택 또는 일반 메뉴 토글 둘 다에서 호출.

#### 5.8.2 요청
```json
{
  "target_provider": "gemini",
  "scope": "permanent"
}
```

또는 거부 직후 씬 단위 임시 전환:
```json
{
  "target_provider": "gemini",
  "scope": "scene"
}
```
주석: "5턴 임계 도달 또는 `[TIME_ADVANCE: day]` 감지 시 자동 복귀."

또는 Claude 모델만 교체 (v0.2.16 신규):
```json
{
  "target_provider": "claude",
  "target_model": "claude-sonnet-4-6"
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `target_provider` | enum | ✓ | `"claude"` \| `"gemini"` |
| `target_model` | enum | ✗ | `"claude-opus-4-7"` \| `"claude-sonnet-4-5"` \| `"claude-sonnet-4-6"` (v0.2.16 신규). 미지정 시 현재 `llm.claude.model` 유지. `target_provider="gemini"`와 동시 지정 시 400 |
| `scope` | enum | ✗ | `"permanent"`(기본) \| `"scene"`. `target_model` 지정 시 `scope`는 무시되고 항상 `permanent` 강제 (model 변경은 영구) |

`scene`은 현재 씬 종료 시까지 전환 유지 (v0.2.4 갱신, 구 `single_turn` 폐기). 씬 종료 트리거는 ARCHITECTURE §3.4.1 정의 정합:
- 5턴 임계 도달 (turn_window 생성 시점)
- `[TIME_ADVANCE: day]` 메타 태그 감지 시 (daily_summary 생성 시점)

위 2종 중 먼저 발생하는 시점에 자동 복귀.

#### 5.8.3 응답 (200)
```json
{
  "active_provider": "claude",
  "active_model": "claude-sonnet-4-6",
  "scope": "permanent",
  "switched_at": "2026-06-05T14:50:00+09:00"
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `active_provider` | enum | 전환 후 활성 provider |
| `active_model` | enum | 전환 후 활성 Claude 모델 (v0.2.16 신규). `claude-opus-4-7` \| `claude-sonnet-4-5` \| `claude-sonnet-4-6`. provider=gemini인 경우에도 settings의 현재 Claude 모델 값을 echo |
| `scope` | enum | 적용된 scope. model 변경 시 항상 `"permanent"` |
| `switched_at` | datetime | 전환 시각 |

`scope: "permanent"`는 `config.yaml`의 `llm.active_provider` / `llm.claude.model`도 갱신.
`scope: "scene"`은 메모리 상태(`llm_adapter`의 `scope_state`)만 갱신, `config.yaml` 미수정. 씬 종료 시 원래 provider로 자동 복귀.

**SSE 변경 없음**: 모델·provider 전환 상태는 본 엔드포인트 HTTP 응답으로만 노출. SSE 신규 이벤트 추가 X (Forbidden 9 준수).

---

### 5.9 `POST /story/load`

#### 5.9.1 개요
스토리 폴더 로드 및 활성화. 시작 설정에서 사용자가 다른 스토리 선택 시 호출. MVP에선 `lana_default` 단일 스토리만 동작.

#### 5.9.2 요청
```json
{
  "story_id": "lana_default",
  "start_scene": "opening_default",
  "session_id": "default"
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `story_id` | string | ✓ | `stories/` 하위 폴더명 |
| `start_scene` | string | ✗ | `scenes/` 하위 파일명(.md 제외). 미전송 시 `meta.yaml`의 기본값 |
| `session_id` | string | ✗ | 미전송 시 `default` |

#### 5.9.3 응답 (200)
```json
{
  "story_id": "lana_default",
  "session_id": "default",
  "start_scene": "opening_default",
  "loaded_at": "2026-05-06T14:55:00+09:00",
  "is_existing_session": true,
  "current_turn_id": 142
}
```

`is_existing_session: true`면 기존 메모리·진행 상태 그대로 이어 받음. `false`면 새 세션 시작.

---

### 5.10 `GET /settings` / `PATCH /settings`

#### 5.10.1 `GET /settings` 응답 (200)

`config.yaml`을 그대로 반영하되, API 키 등 민감 필드는 마스킹.

```json
{
  "llm": {
    "active_provider": "claude",
    "fallback_provider": "gemini",
    "retry_on_refusal": 1,
    "claude": {
      "model": "claude-opus-4-7",
      "api_key": "***MASKED***",
      "temperature": 1.0,
      "max_tokens": 4096
    },
    "gemini": {
      "model": "gemini-3.1-pro-preview",
      "api_key": "***MASKED***",
      "temperature": 1.1,
      "safety_block_none": true
    }
  },
  "memory": {
    "working_context_window": 10,
    "short_term_slots": 5,
    "long_term_topk": 5,
    "summary_llm": {
      "provider": "ollama",
      "model": "gemma4:e4b",
      "endpoint": "http://127.0.0.1:11434"
    },
    "embedding": {
      "model": "BAAI/bge-m3"
    }
  },
  "tts": {
    "endpoint": "http://127.0.0.1:9880",
    "voice_mode": "dialogue_only",
    "text_split_method": "cut1",
    "streaming_mode": 1
  },
  "image": {
    "enabled": true,
    "endpoint": "http://127.0.0.1:8188",
    "workflow_path": "workflows/sdxl_anime.json",
    "generation_strategy": "every_turn"
  },
  "suggestions": {
    "enabled": true,
    "click_auto_send": false
  },
  "debug": {
    "enabled": false,
    "log_prompts": true,
    "log_token_usage": true,
    "expose_max_tokens": false
  },
  "story": {
    "active": "lana_default",
    "start_scene": "opening_default"
  },
  "nsfw": {
    "enabled": true,
    "age_verified": true
  }
}
```

#### 5.10.2 `PATCH /settings` 요청

부분 갱신. 중첩 키는 점 표기 또는 객체 머지 둘 다 허용. 명시적으로 객체 머지 권장.

```json
{
  "tts": {
    "voice_mode": "full"
  },
  "suggestions": {
    "enabled": false
  }
}
```

#### 5.10.3 `PATCH /settings` 응답 (200)

전체 갱신된 설정 객체 반환(`GET /settings`와 동일 포맷). 변경 필드 추적용 메타도 포함:

```json
{
  "settings": { /* 전체 객체 */ },
  "updated_fields": ["tts.voice_mode", "suggestions.enabled"],
  "updated_at": "2026-05-06T15:00:00+09:00"
}
```

#### 5.10.4 보호 필드

다음 필드는 `PATCH`로 변경 불가 (`400 PROTECTED_FIELD`):
- `llm.claude.api_key`, `llm.gemini.api_key` (.env로만 관리)
- `nsfw.age_verified` (UI에서 별도 인증 흐름 필요, MVP는 고정 true)

---

### 5.11 `GET /scene/image/{turn_id}`

#### 5.11.1 개요
특정 턴의 씬 이미지 정적 서빙. 디버그·세션 복원 용도.

#### 5.11.2 요청
```http
GET /scene/image/142 HTTP/1.1
X-Session-Id: default
X-Story-Id: lana_default
```

#### 5.11.3 응답
- `200`: `image/png` 바이너리
- `404`: 해당 턴 이미지 없음 (이미지 비활성화 턴이거나 캐시 만료)

#### 5.11.4 캐시 정책
- 저장 위치: `scene_cache/{turn_id}.png` (상위 폴더 `…/sessions/{session_id}/`에 이미 session_id 포함)
- regen 후보: `scene_cache/{turn_id}_regen_{candidate_id}.png` (휘발성, 다음 턴 진입 시 선택본만 남고 폐기)
- 생애주기: 세션 종료 시 유지, 100턴 이상 누적 시 LRU로 50개까지 정리(설정 가능)
- 매 턴 base64로도 SSE 송출하므로 본 엔드포인트는 보조용

---

### 5.12 `GET /health`

#### 5.12.1 개요
외부 의존성 헬스체크. 시작 시 1회 + 사용자 수동 트리거.

#### 5.12.2 응답 (200)
```json
{
  "backend": "ok",
  "services": {
    "claude_api": {"status": "ok", "latency_ms": 320},
    "gemini_api": {"status": "ok", "latency_ms": 280},
    "tts": {"status": "ok", "endpoint": "http://127.0.0.1:9880", "latency_ms": 12},
    "comfyui": {"status": "ok", "endpoint": "http://127.0.0.1:8188", "latency_ms": 8},
    "ollama": {"status": "ok", "endpoint": "http://127.0.0.1:11434", "latency_ms": 5},
    "chromadb": {"status": "ok", "embedding_count": 88}
  },
  "checked_at": "2026-05-06T15:05:00+09:00"
}
```

서비스별 상태값: `"ok"` \| `"degraded"` \| `"down"` \| `"not_configured"`.

부분 실패도 200 응답. 백엔드 자체가 죽었으면 응답 자체가 없음.

---

### 5.13 `POST /scene/turn/regenerate` (v0.2.0 신규, SSE 응답)

#### 5.13.1 개요
마지막 턴의 LLM 응답을 재생성. 동일한 user_input을 그대로 사용하되 working_context에서 직전 assistant 응답만 제외하고 재호출. 결과를 `regen_candidates`에 신규 후보로 INSERT.

마지막 턴 한정. turn N-2 이전 턴의 재생성은 분기 기능으로 유도(ARCHITECTURE 4.13).

#### 5.13.2 요청

```http
POST /scene/turn/regenerate HTTP/1.1
Content-Type: application/json
Accept: text/event-stream
X-User-Id: local
X-Session-Id: default
X-Story-Id: lana_default

{
  "overrides": {
    "voice_mode": "dialogue_only",
    "image_enabled": true,
    "suggestions_enabled": true,
    "active_provider": "claude"
  }
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `overrides` | object | ✗ | 이 재생성에 한정한 설정 오버라이드. 미전송 시 직전 턴 설정 그대로 |

#### 5.13.3 응답

`Content-Type: text/event-stream`

`/scene/turn`과 유사하나 다음 차이점:

```
event: regen_started
data: {"turn_id": 142, "candidate_id": 2, "started_at": "2026-05-14T14:30:00+09:00"}

event: text_chunk
data: {"text": "*라나는 책을 탁 덮었다.*\n", "index": 0, "candidate_id": 2}

event: audio_fragment
data: {"audio_b64": "...", "index": 0, "candidate_id": 2, ...}

event: scene_image
data: {"image_b64": "...", "candidate_id": 2, "placeholder_index": 0, ...}

event: suggestions
data: {"items": [...], "candidate_id": 2}

event: regen_completed
data: {"turn_id": 142, "candidate_id": 2, "completed_at": "2026-05-14T14:30:04+09:00", "total_candidates": 3}
```

**이벤트 차이점**
- `turn_started` 대신 `regen_started`로 시작
- `turn_complete` 대신 `regen_completed`로 종료
- 모든 페이로드에 `candidate_id` 필드 추가 (재생성 후보 식별용)
- `memory_updated`는 발화 X (마지막 턴 정착 전이라 메모리 갱신 안 함)
- `token_usage`는 debug 모드 시 발화
- `refusal_detected`는 발화 O (v0.2.14 정합화 — `/scene/turn`과 동일 발화 패턴). 페이로드에 `candidate_id` 추가. retry 1회 후 max retry 초과 시 `turn_paused` 종료

`candidate_id`는 백엔드가 자동 부여 (0부터 시작, 같은 turn_id 내 카운팅). 이전 후보들은 그대로 유지됨.

#### 5.13.4 에러 케이스

- 마지막 턴이 아닌 경우 (`current_turn_id`와 불일치): `400 NOT_LAST_TURN`
- 진행 중인 턴이 있는 경우: `409 TURN_IN_PROGRESS`
- 씬 종료 직후 자동 요약이 lock 해제 안 된 경우: `409 SUMMARY_LOCKED` (재시도 권장)

#### 5.13.5 자동 요약 lock (ARCHITECTURE 4.13 결정)

씬 종료 메타 태그가 감지된 직후 Regenerate가 발생하면:
1. Memory Manager의 자동 요약 트리거를 `summary_lock=True`로 설정 → Gemma 4 호출 보류
2. 사용자가 후보 선택 후 다음 턴 진입 시점 (`/scene/turn` 호출)에 lock 해제
3. Gemma 4 재호출 → short_term 갱신 (선택된 텍스트 기준)

---

### 5.14 `POST /scene/turn/regenerate/select` (v0.2.0 신규)

#### 5.14.1 개요
Regenerate 후보 풀에서 사용자가 후보를 선택. 즉시 정착하는 것이 아니라, 현재 표시 중인 후보를 표시(selected_candidate_id 갱신)함. 실제 정착은 다음 `/scene/turn` 호출 시 cleanup으로 처리됨.

#### 5.14.2 요청

```json
{
  "turn_id": 142,
  "candidate_id": 1
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `turn_id` | int | ✓ | 대상 턴 ID (마지막 턴이어야 함) |
| `candidate_id` | int | ✓ | 선택할 후보 ID. 0=원본 답변, 1+=Regenerate 후보 |

`candidate_id=0`은 Regenerate 발생 전 원본 답변을 의미함. 백엔드는 첫 Regenerate 시점에 원본 답변도 `regen_candidates` 테이블에 candidate_id=0으로 자동 INSERT.

#### 5.14.3 응답 (200)

```json
{
  "turn_id": 142,
  "selected_candidate_id": 1,
  "text": "*라나는 시선을 들지 않은 채 페이지를 넘겼다.* ...",
  "switched_at": "2026-05-14T14:31:00+09:00"
}
```

#### 5.14.4 부수 동작
- `regen_candidates.selected = true`로 마킹 (해당 candidate_id만, 다른 후보는 false)
- 정착(turns 테이블 갱신)은 발생하지 않음 — 다음 턴 진입 시 cleanup에서 처리
- 프론트는 응답의 `text`로 본문 갱신, 같은 candidate_id의 이미지·suggestions 표시

---

### 5.15 `POST /turn/edit` (v0.2.0 신규)

#### 5.15.1 개요
특정 턴의 user_input 또는 assistant_response 텍스트 수정. 후속 턴은 유지(ARCHITECTURE 4.14 B-2). 영향받은 short_term/long_term 메모리는 자동 재요약 트리거.

#### 5.15.2 요청

```json
{
  "turn_id": 85,
  "patch": {
    "user_input": "*그녀의 옆에 앉으며* 오늘 진짜 힘들었어.",
    "assistant_response": "*라나는 책을 덮고 그를 바라봤다.* \"...왜 그래? 무슨 일이야?\""
  }
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `turn_id` | int | ✓ | 대상 턴 ID |
| `patch` | object | ✓ | 수정할 필드. 부분 갱신 |
| `patch.user_input` | string | ✗ | 사용자 입력 새 본문 |
| `patch.assistant_response` | string | ✗ | LLM 응답 새 본문 (메타 태그 제거된 정제본만 허용) |
| `patch.day` | int | ✗ | 시간축 수동 보정 |
| `patch.time_of_day` | string | ✗ | 시간축 수동 보정 |

**메타 태그 제거 검증 (v0.2.15 — 5종)**: `assistant_response`에 `[CREATE_IMG`, `[IMG]`, `[SUGGESTIONS`, `[TIME_ADVANCE`, `[STATE_DELTA` 패턴이 포함되어 있으면 `400 META_TAG_NOT_ALLOWED` 반환. 사용자에게는 정제본만 노출·수정 허용 원칙.

#### 5.15.3 응답 (200)

```json
{
  "turn_id": 85,
  "updated_fields": ["user_input", "assistant_response"],
  "updated_at": "2026-05-14T15:00:00+09:00",
  "edited_by_user": true,
  "memory_resummary": {
    "triggered": true,
    "affected_tiers": ["short_term"],
    "affected_entry_ids": ["st_007"],
    "status": "scheduled"
  }
}
```

#### 5.15.4 부수 동작 (ARCHITECTURE 4.14)

1. `turns` 테이블 UPDATE + `edited_by_user=true` 마킹
2. 영향 분석:
   - turn N이 working_context 윈도우 내 → 자동 반영 (다음 호출 시 슬라이스)
   - turn N이 short_term에 요약 포함 → Gemma 4 재요약 비동기 트리거
   - turn N이 long_term에 승격됨 → Gemma 4 재요약 + ChromaDB embedding 재생성 비동기 트리거
3. 후속 턴(N+1, ...)은 그대로 유지
4. 재요약 진행 상황은 별도 SSE 채널 또는 `/memory/list`로 폴링

`memory_resummary.status`: `"not_required"` | `"scheduled"` | `"in_progress"` | `"completed"` | `"failed"`

#### 5.15.5 마지막 턴 수정 시 주의

마지막 턴(`turn_id == current_turn_id`) 수정은 가능하나, 동시에 `regen_candidates`에 후보 풀이 있는 상태에서는 `409 REGEN_IN_PROGRESS` 반환. 후보 선택 또는 다음 턴 진입으로 풀을 정리한 후 시도해야 함.

---

### 5.16 `POST /turn/delete` (v0.2.0 신규)

#### 5.16.1 개요
턴 삭제. 단일 턴 삭제(후속 유지) 또는 cascade 삭제(이 턴부터 끝까지) 분기.

#### 5.16.2 요청

```json
{
  "turn_id": 85,
  "mode": "single"
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `turn_id` | int | ✓ | 시작 turn_id |
| `mode` | enum | ✓ | `"single"`(이 턴만) \| `"cascade"`(이 턴부터 마지막까지) |

#### 5.16.3 응답 (200)

```json
{
  "deleted_turn_ids": [85],
  "deleted_at": "2026-05-14T15:10:00+09:00",
  "memory_resummary": {
    "triggered": true,
    "affected_tiers": ["short_term", "long_term"],
    "affected_entry_ids": ["st_007", "lt_042"],
    "status": "scheduled"
  },
  "cleaned_images": 1,
  "cleaned_audio": 1
}
```

cascade 모드 응답 예:
```json
{
  "deleted_turn_ids": [85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95],
  "deleted_at": "2026-05-14T15:10:00+09:00",
  "memory_resummary": {
    "triggered": true,
    "affected_tiers": ["short_term", "long_term"],
    "affected_entry_ids": ["st_007", "st_008", "lt_042"],
    "status": "scheduled"
  },
  "cleaned_images": 11,
  "cleaned_audio": 11
}
```

#### 5.16.4 부수 동작 (ARCHITECTURE 4.14)

**single 모드**
- `turns` 테이블에서 해당 row만 DELETE
- 영향받은 short_term/long_term 재요약 트리거
- `scene_cache/{turn_id}.png` + 관련 regen 이미지(`{turn_id}_regen_*.png`) 삭제
- `scene_cache/{turn_id}.wav` + 관련 regen 오디오(`{turn_id}_regen_*.wav`) 삭제 (v0.2.16 — 이전엔 png만 정리되고 TTS 합본 wav가 잔존하던 누락 보완)
- 후속 턴 그대로 유지

**cascade 모드**
- `turns` 테이블에서 `turn_id >= N` 모든 row DELETE
- 영향받은 short_term/long_term 재요약 (대량) 또는 직접 삭제 (해당 범위 전체가 요약 대상이면 삭제)
- `scene_cache/`에서 해당 범위 이미지(`.png`) 및 오디오(`.wav`) 모두 삭제 (v0.2.16 — wav 포함)
- ChromaDB에서 영향받은 entry embedding 삭제
- `current_turn_id`를 N-1로 갱신

**응답 필드 (v0.2.16)**
- `cleaned_images`: 삭제된 이미지(png) 파일 수
- `cleaned_audio`: 삭제된 오디오(wav) 파일 수 (신규). 기본값 0

#### 5.16.5 turn_id=1 cascade 시

`turn_id=1`을 cascade 삭제하면 사실상 세션 초기화와 같음. UI에서 별도 확인 다이얼로그 권장. 백엔드는 그대로 처리.

---

### 5.17 `POST /scene/branch` (v0.2.0 신규, SSE 응답)

#### 5.17.1 개요
특정 turn_id에서 분기해 새 세션 생성. 분기점까지의 모든 데이터(turns, 메모리, ChromaDB, scene_cache)를 새 세션 폴더에 복사. 분기점 이후 데이터는 복사 X.

#### 5.17.2 요청

```http
POST /scene/branch HTTP/1.1
Content-Type: application/json
Accept: text/event-stream
X-User-Id: local
X-Session-Id: default
X-Story-Id: lana_default

{
  "from_turn_id": 42,
  "new_session_title": "라나와의 두 번째 가능성"
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `from_turn_id` | int | ✓ | 분기점 turn_id. 이 턴까지(포함) 복사 |
| `new_session_title` | string | ✗ | 새 세션 제목. 미전송 시 자동 ("에피소드 N (분기)") |

#### 5.17.3 응답

SSE 스트림으로 진행 상황 전송:

```
event: branch_started
data: {"new_session_id": "b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c", "from_turn_id": 42, "started_at": "2026-05-14T15:20:00+09:00"}

event: branch_progress
data: {"stage": "copy_db", "progress": 0.25, "message": "SQLite 데이터 복사 중..."}

event: branch_progress
data: {"stage": "copy_chroma_db", "progress": 0.55, "message": "벡터 DB 복사 중..."}

event: branch_progress
data: {"stage": "copy_scene_cache", "progress": 0.80, "message": "이미지 캐시 복사 중 (42/42)..."}

event: branch_progress
data: {"stage": "register_session", "progress": 0.95, "message": "세션 메타 등록 중..."}

event: branch_completed
data: {
  "new_session_id": "b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c",
  "parent_session_id": "default",
  "branched_from_turn_id": 42,
  "completed_at": "2026-05-14T15:20:08+09:00",
  "session_meta": {
    "title": "라나와의 두 번째 가능성",
    "thumbnail_path": null,
    "turn_count": 42,
    "current_turn_id": 42,
    "day": 2,
    "time_of_day": "저녁"
  }
}
```

#### 5.17.4 SSE 이벤트 (v0.2.0 신규 3종)

| 이벤트 | 발화 시점 | 페이로드 |
|---|---|---|
| `branch_started` | 분기 시작 직후 | `new_session_id`, `from_turn_id`, `started_at` |
| `branch_progress` | 단계 변경마다 | `stage`, `progress` (0~1), `message` |
| `branch_completed` | 모든 복사 완료 | 새 세션 전체 메타 |

`stage` 값: `"copy_db"` | `"copy_chroma_db"` | `"copy_scene_cache"` | `"register_session"`

#### 5.17.5 복사 동작 상세 (ARCHITECTURE 4.15)

1. **새 session_id 발급**: UUID v4 (PEP 4122 표준)
2. **폴더 생성**: `stories/{story_id}/users/{user_id}/sessions/{new_session_id}/`
3. **SQLite 복사**: 빈 `session.db` 생성 + 마이그레이션 적용 → 부모 DB에서 `turn_id <= from_turn_id` 조건으로 turns·short_term·long_term·relations·goals INSERT
4. **ChromaDB 복사**: 부모 `chroma_db/` 전체를 `shutil.copytree`로 복사 (분기점 이후 long_term은 SQLite에서 빠졌으므로 자동 정합)
5. **scene_cache 복사**: 부모에서 `turn_id <= from_turn_id` 이미지 파일만 복사. `_regen_` 패턴 파일은 제외
6. **sessions 테이블에 신규 row INSERT**: `parent_session_id`, `branched_from_turn_id` 기록
7. **응답 SSE로 `new_session_id` 전달**: 프론트가 자동 전환

#### 5.17.6 분기 후 동작

- 분기 직후 응답에 포함된 `new_session_id`로 프론트가 자동 전환
- 사용자는 이후 모든 요청 헤더를 `X-Session-Id: {new_session_id}`로 보냄
- 부모 세션과 새 세션은 완전 독립. 새 세션의 변경이 부모에 영향 없음

#### 5.17.7 에러 케이스

- `from_turn_id`가 존재하지 않음: `404 TURN_NOT_FOUND`
- 디스크 공간 부족: `507 INSUFFICIENT_STORAGE`
- 복사 중 일부 실패: `branch_failed` SSE + 부분 생성된 폴더 자동 cleanup

---

### 5.18 `GET /sessions` (v0.2.0 신규)

#### 5.18.1 개요
현재 사용자의 모든 세션 목록 조회. 에피소드 모아보기 UI에서 사용.

#### 5.18.2 요청

```http
GET /sessions?story_id=lana_default&sort=last_played HTTP/1.1
X-User-Id: local
```

| 쿼리 파라미터 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `story_id` | string | ✗ | 미전송 시 모든 작품의 세션 반환 |
| `sort` | enum | ✗ | `"last_played"`(기본) \| `"created"` \| `"title"` |
| `limit` | int | ✗ | 1~100, 기본 50 |

#### 5.18.3 응답 (200)

```json
{
  "user_id": "local",
  "total": 3,
  "sessions": [
    {
      "session_id": "default",
      "story_id": "lana_default",
      "title": "라나와의 첫 만남",
      "thumbnail_path": null,
      "thumbnail_url": "/stories/lana_default/assets/cover.jpg",
      "created_at": "2026-05-10T12:00:00+09:00",
      "last_played_at": "2026-05-14T14:30:00+09:00",
      "turn_count": 142,
      "current_day": 3,
      "current_time_of_day": "저녁",
      "parent_session_id": null,
      "branched_from_turn_id": null
    },
    {
      "session_id": "b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c",
      "story_id": "lana_default",
      "title": "라나와의 두 번째 가능성",
      "thumbnail_path": "scene_cache/038.png",
      "thumbnail_url": "/sessions/b3e4f7c2-.../scene/image/38",
      "created_at": "2026-05-14T15:20:00+09:00",
      "last_played_at": "2026-05-14T16:00:00+09:00",
      "turn_count": 55,
      "current_day": 2,
      "current_time_of_day": "밤",
      "parent_session_id": "default",
      "branched_from_turn_id": 42
    }
  ]
}
```

**`thumbnail_url` 결정 로직 (ARCHITECTURE 4.15, E-2)**
- `thumbnail_path`가 null → 작품 썸네일 상속 (`stories/{story_id}/meta.yaml`의 `cover_image`)
- `thumbnail_path`가 설정됨 → 해당 세션의 scene_cache 이미지

#### 5.18.4 부수 동작 (v0.2.11 신규 — 인덱스 기반 조회)

세션 메타가 세션별 `session.db`에 분산되어 있으므로 N×DB 조회 비용을 피하기 위해 작품별 인덱스 파일 `stories/{story_id}/users/{user_id}/sessions_index.json`을 영속화한다.

1. **인덱스 우선 사용**: GET /sessions는 인덱스 파일에서 즉시 메타를 읽어 응답한다. 첫 호출도 즉시 (N=수백까지 일정 성능).
2. **인덱스 부재 자동 rebuild**: 인덱스 파일이 없거나 손상된 경우 폴더 스캔 + N×session.db 조회로 자동 재구성 후 저장 (옵션 A fallback). 사용자에게 노출되지 않음.
3. **동기화 4지점**: 인덱스는 다음 시점에 동기 갱신된다.
   - `POST /sessions` (§5.19): 신규 세션 entry upsert
   - `PATCH /sessions/{id}` (§5.20): 갱신된 메타 미러
   - `DELETE /sessions/{id}` (§5.21): entry 제거
   - `POST /scene/branch` (§5.7): `branch_completed` SSE 송출 **직전**에 신규 자식 세션 upsert
4. **인덱스 스키마** (`sessions_index.json` v1, PR #20 52d21f0에서 `broken_folders` 옵션 키 비파괴 확장):
   ```json
   {
     "schema_version": 1,
     "updated_at": "<ISO8601>",
     "sessions": [
       {
         "session_id": "<uuid>",
         "title": "...",
         "thumbnail_path": "scene_cache/42.png" | null,
         "turn_count": 0,
         "current_day": 1,
         "last_played_at": "<ISO8601>",
         "created_at": "<ISO8601>",
         "parent_session_id": null | "<uuid>",
         "branched_from_turn_id": null | int
       }
     ],
     "broken_folders": ["<folder_name>", ...]   // (옵션) PR #20 52d21f0: 디스크에 폴더는 있으나 인덱스에 못 끌어오는 폴더 (예: session.db 손상, sessions row 비어있음)
   }
   ```
5. **`current_time_of_day` 미저장**: 인덱스는 `current_day`만 보유. GET /sessions 응답의 `current_time_of_day`는 기본값 "오후" 반환. Play 진입 시 `SceneStateResponse`(§5.4)가 정확값 송출.
6. **동기화 실패 정책**: 인덱스 쓰기 실패는 best-effort 처리 (로깅 + 메인 API 응답은 성공). `POST /sessions/rebuild_index` (§5.24)로 회복.
7. **atomic write**: 인덱스 파일 갱신은 tmp 파일 후 `os.replace`로 atomic 보장. 부분 쓰기 위험 차단.
8. **disk/index drift 자가 치유** (PR #20 52d21f0 신규): `read_all()` 진입 시 디스크 폴더 스캔(`session.db` 보유 폴더)과 인덱스 `sessions[]` 집합 비교. drift 감지 시 자동 rebuild 트리거 + broken 폴더는 `broken_folders[]`에 적재해 hot path 재진입 차단(캐시 hit). `broken_folders` 항목은 사용자 수동 정리 권장(자동 삭제 X). `POST /sessions` 빈 세션 재사용 후보에서 broken_folders 명시 제외 (PR #20 996d6c4).
9. **DELETE 시 broken_folders 정리** (PR #20 996d6c4 신규): `remove_session()`이 `sessions[]` 제거와 동시에 `broken_folders[]` 동기 정리. DELETE 후 stale broken 등록 방지.

---

### 5.19 `POST /sessions` (v0.2.0 신규)

#### 5.19.1 개요
신규 세션 생성. 에피소드 모아보기 UI의 [새 에피소드] 버튼에서 호출. 빈 default 상태로 새 session_id를 발급.

#### 5.19.2 요청

```json
{
  "story_id": "lana_default",
  "title": "새로운 만남",
  "start_scene": "opening_default"
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `story_id` | string | ✓ | 작품 폴더명 |
| `title` | string | ✗ | 세션 제목. 미전송 시 자동 ("에피소드 N") |
| `start_scene` | string | ✗ | 시작 씬. 미전송 시 작품 기본값 |

#### 5.19.3 응답 (201)

```json
{
  "session_id": "a7c4e9f1-2b8d-4f5e-9c3a-7b1e2d4f8a6c",
  "story_id": "lana_default",
  "user_id": "local",
  "title": "새로운 만남",
  "created_at": "2026-05-14T16:30:00+09:00",
  "current_turn_id": 0,
  "session.db_path": "stories/lana_default/users/local/sessions/a7c4e9f1-.../session.db"
}
```

#### 5.19.4 부수 동작

1. UUID v4 발급
2. 폴더 생성 + 빈 `session.db` 초기화 (스키마 마이그레이션 적용)
3. 빈 `chroma_db/` 초기화
4. `sessions` 테이블에 row INSERT
5. `current_turn_id=0` 상태로 응답 (사용자 첫 입력 대기)

---

### 5.20 `PATCH /sessions/{session_id}` (v0.2.0 신규)

#### 5.20.1 개요
세션 메타 부분 갱신. 제목 변경, 썸네일 변경 등.

#### 5.20.2 요청

```http
PATCH /sessions/b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c HTTP/1.1
Content-Type: application/json
X-User-Id: local

{
  "title": "라나와 다시 시작하는 이야기",
  "thumbnail_path": "scene_cache/042.png"
}
```

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `title` | string | ✗ | 새 제목 |
| `thumbnail_path` | string \| null | ✗ | scene_cache 내 이미지 상대 경로. null로 보내면 작품 썸네일 상속 복귀 |

**`thumbnail_path` 검증**
- 존재하지 않는 파일 경로 → `404 IMAGE_NOT_FOUND`
- `_regen_` 패턴 파일 (휘발성) → `400 INVALID_THUMBNAIL` (정착된 이미지만 허용)
- 다른 세션의 scene_cache 경로 → `400 CROSS_SESSION_THUMBNAIL`

#### 5.20.3 응답 (200)

```json
{
  "session_id": "b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c",
  "updated_fields": ["title", "thumbnail_path"],
  "updated_at": "2026-05-14T17:00:00+09:00"
}
```

---

### 5.21 `DELETE /sessions/{session_id}` (v0.2.0 신규)

#### 5.21.1 개요
세션 영구 삭제. 휴지통 없음 (MVP). UI에서 확인 다이얼로그 필수.

#### 5.21.2 요청

```http
DELETE /sessions/b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c HTTP/1.1
X-User-Id: local
```

#### 5.21.3 응답 (200)

```json
{
  "session_id": "b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c",
  "deleted": true,
  "deleted_at": "2026-05-14T17:30:00+09:00"
}
```

#### 5.21.4 부수 동작

1. 활성 세션이 삭제 대상이면 사용자에게 다른 세션으로 전환 안내 (`409 ACTIVE_SESSION_DELETE` 후 클라이언트가 세션 전환 후 재시도)
2. 세션 폴더 전체 삭제 (`session.db`, `chroma_db/`, `scene_cache/`)
3. `sessions` 테이블에서 row DELETE (현재는 sessions 테이블이 세션별 DB에 있어서 폴더 삭제로 자동 정리)
4. **세션 폴더 삭제 retry** (PR #20 996d6c4 신규): Windows에서 chromadb의 `chroma.sqlite3-wal/shm` 핸들 해제 race로 `shutil.rmtree`가 `WinError 32`로 실패할 수 있음. `_rmtree_with_retry` 5회 backoff (`gc.collect` + `asyncio.sleep` 100~500ms) 적용 후 최종 실패 시 `SESSION_DELETE_FAILED` 응답.
5. **embedding service close 순서 정합** (PR #20 996d6c4 신규): `engine.dispose()` 직후 `EmbeddingService.close()` 호출. `close()` 내부에서 chromadb 1.5.9 `client.close()` 명시 호출로 PersistentClient의 SQLite 파일 잠금 해제 보장. close 누락 시 위 retry 분기로 fallback.
6. **sessions_index broken_folders 동기 정리** (PR #20 996d6c4 신규): `session/index.py:remove_session()`이 `sessions[]` 제거와 동시에 `broken_folders[]` 동기 정리 (§5.18.4 [9]).

**parent/child 처리**: 분기로 파생된 자식 세션은 부모 삭제와 무관하게 독립 유지. 자식 세션의 `parent_session_id`는 그대로 유지 (분기 메타 보존, dangling 허용). 부모 추적 실패는 UI가 "분기 출신: 삭제됨" 배지 또는 disabled 상태로 처리. (v0.2.11 정정: 구 NULL 갱신 정책 → SPEC.md S-20 정합으로 KEEP 정책 채택. 본 도메인은 서사 분기 메타 보존을 데이터 무결성보다 우선.)

**`SESSION_DELETE_FAILED` 에러 응답** (PR #20 996d6c4 신규 — SPEC.md S-20 정합):
```json
{
  "error_code": "SESSION_DELETE_FAILED",
  "message": "<retry 최종 실패 사유>",
  "details": {
    "attempts": [
      {"attempt": 1, "delay_ms": 100, "error": "WinError 32: ..."},
      {"attempt": 2, "delay_ms": 200, "error": "WinError 32: ..."}
    ]
  }
}
```

`details.attempts`는 freeform 객체 배열. 클라이언트는 표시 목적으로만 사용 (구조화 파싱 X).

#### 5.21.5 default 세션 삭제

`session_id == "default"`도 삭제 가능. 다음 세션 진입 시 새 default 자동 생성.

---

### 5.22 `GET /stories` (v0.2.0 신규)

#### 5.22.1 개요
사용 가능한 작품 목록 조회. 에피소드 모아보기 UI의 작품 카드 그리드에서 사용.

MVP는 라나 작품 1개만 반환. 향후 작품 추가 시 동일 엔드포인트가 N개 반환.

#### 5.22.2 요청

```http
GET /stories HTTP/1.1
X-User-Id: local
```

#### 5.22.3 응답 (200)

```json
{
  "total": 1,
  "stories": [
    {
      "story_id": "lana_default",
      "title": "라나",
      "description": "메스가키 라나와의 일상 RP",
      "cover_image_url": "/stories/lana_default/assets/cover.jpg",
      "user_session_count": 2,
      "user_total_turns": 197,
      "last_played_at": "2026-05-14T16:00:00+09:00",
      "created_by": "사멜",
      "tags": ["메스가키", "일상", "성인"]
    }
  ]
}
```

`user_session_count`, `user_total_turns`, `last_played_at`은 현재 X-User-Id 기준 집계.

#### 5.22.4 작품 메타 출처

`stories/{story_id}/meta.yaml`에서 로드:

```yaml
title: 라나
description: 메스가키 라나와의 일상 RP
cover_image: assets/cover.jpg
created_by: 사멜
tags:
  - 메스가키
  - 일상
  - 성인
```

---

### 5.23 `GET /sessions/{session_id}/thumbnails` (v0.2.11 신규)

#### 5.23.1 개요
특정 세션의 `scene_cache/` 폴더에서 **영속화된** 이미지 파일 목록 반환. EpisodeCard의 ThumbGalleryModal (S-19 썸네일 변경 흐름)에서 사용.

`{turn_id}_regen_*.png` 패턴의 휘발성 후보 이미지는 응답에서 제외한다 (CLAUDE.md §12 Forbidden 7 — regen_candidates 휘발성 정책 정합).

#### 5.23.2 요청

```http
GET /sessions/b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c/thumbnails HTTP/1.1
X-User-Id: local
X-Story-Id: lana_default
```

| 헤더 | 필수 | 값 | 비고 |
|---|---|---|---|
| `X-User-Id` | 선택 | 임의 문자열 | 미전송 시 `local` 자동 적용 |
| `X-Story-Id` | 선택 | 스토리 폴더명 | 미전송 시 `config.story.active` 사용 |

쿼리 파라미터 없음.

#### 5.23.3 응답 (200)

```json
{
  "session_id": "b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c",
  "total": 3,
  "thumbnails": [
    {
      "turn_id": 12,
      "filename": "12.png",
      "image_url": "/scene/image/12",
      "created_at": "2026-05-23T10:00:00+09:00"
    },
    {
      "turn_id": 38,
      "filename": "38.png",
      "image_url": "/scene/image/38",
      "created_at": "2026-05-23T11:14:00+09:00"
    },
    {
      "turn_id": 42,
      "filename": "42.png",
      "image_url": "/scene/image/42",
      "created_at": "2026-05-23T11:32:00+09:00"
    }
  ]
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `session_id` | string | 요청한 세션 ID (path 그대로) |
| `total` | int | thumbnails 배열 길이 |
| `thumbnails` | array | 영속화된 이미지 목록. turn_id 오름차순 정렬 |
| `thumbnails[].turn_id` | int | 파일명에서 추출한 정수 turn_id |
| `thumbnails[].filename` | string | `{turn_id}.png` 형식 파일명 |
| `thumbnails[].image_url` | string | 정적 서빙 URL (`/scene/image/{turn_id}`). §5.11 엔드포인트로 라우팅 |
| `thumbnails[].created_at` | string (ISO8601) | 파일 mtime — 파일시스템 기준 |

#### 5.23.4 필터링 규칙

1. `{turn_id}.png` 형식만 포함 (정규식 `^\d+\.png$`)
2. `{turn_id}_regen_*.png` 패턴 휘발성 후보는 **제외** (Forbidden 7 정합)
3. 파일이 아닌 항목(서브폴더 등)은 무시
4. turn_id 정수 오름차순 정렬

#### 5.23.5 빈 상태 정책

- `scene_cache/` 폴더 자체가 없거나, 폴더는 있으나 매치되는 파일이 0개 → `200 OK` + `total=0` + `thumbnails: []`
- 빈 상태는 정상 응답. SPEC.md S-19 에러 케이스 "scene_cache 비어 있음"은 프론트가 `thumbnails.length === 0`으로 처리

#### 5.23.6 에러

| 코드 | HTTP | 조건 |
|---|---|---|
| `SESSION_NOT_FOUND` | 404 | 세션 폴더(`stories/{story_id}/users/{user_id}/sessions/{session_id}`)가 존재하지 않음 |

#### 5.23.7 SPEC.md S-19 정합

SPEC.md S-19 step 2의 "또는 별도 갤러리 엔드포인트" 허용 영역 구현. 프론트는 본 엔드포인트로 후보 목록을 받아 그리드를 렌더하고, 사용자가 이미지를 선택하면 `PATCH /sessions/{session_id}` (`thumbnail_path: "scene_cache/{turn_id}.png"`)로 변경 확정한다.

---

### 5.24 `POST /sessions/rebuild_index` (v0.2.11 신규)

#### 5.24.1 개요
`sessions_index.json` 메타 인덱스 파일을 폴더 스캔 + 각 session.db 조회 결과로 재구성. 인덱스 손상 / 외부 수동 폴더 변경 / 스키마 버전 불일치 시 회복용 엔드포인트.

§5.18.4 동기화 4지점이 실패한 경우 또는 운영자가 인덱스 정합성을 강제 갱신하고자 할 때 사용.

#### 5.24.2 요청

```http
POST /sessions/rebuild_index?story_id=lana_default HTTP/1.1
X-User-Id: local
```

| 쿼리 파라미터 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `story_id` | string | ✓ | 인덱스를 재구성할 작품 폴더명 |

#### 5.24.3 응답 (200)

```json
{
  "rebuilt": true,
  "story_id": "lana_default",
  "total_sessions": 12
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `rebuilt` | bool | 재구성 성공 시 `true` |
| `story_id` | string | 요청한 story_id |
| `total_sessions` | int | 재구성된 인덱스 안 세션 entry 개수 |

#### 5.24.4 에러

| 코드 | HTTP | 조건 |
|---|---|---|
| `STORY_NOT_FOUND` | 404 | `story_id` 작품이 존재하지 않음 |
| `INDEX_REBUILD_FAILED` | 500 | 폴더 스캔 / session.db 조회 / 파일 쓰기 실패 |

#### 5.24.5 사용 시점

- 사용자가 외부 도구로 세션 폴더 직접 수정 후
- `sessions_index.json` 파일이 손상되었을 때
- 인덱스 `schema_version` 불일치 시 (마이그레이션 보조)
- 운영자 디버깅 / 정합 검증 보조

#### 5.24.6 부수 동작

1. 폴더 스캔: `stories/{story_id}/users/{user_id}/sessions/*/session.db`
2. 각 session.db에서 `sessions` 테이블 row + `turns` 테이블 마지막 row 조회
3. 인덱스 dict 구성 + atomic write (`tmp` 후 `os.replace`)
4. 응답으로 `total_sessions` 반환

본 엔드포인트는 `branch_completed` 등 SSE 이벤트 송출하지 않음 (운영 보조용).

---

## 6. SSE 이벤트 프로토콜

### 6.1 공통 포맷

SSE 표준에 따라 다음 4가지 필드 사용:

```
event: <event_type>
data: <json_payload>
id: <optional_event_id>
retry: <optional_reconnect_ms>

```

빈 줄(`\n\n`)이 이벤트 경계. 모든 페이로드는 단일 라인 JSON. 멀티라인이 필요한 텍스트는 `\n` 이스케이프.

### 6.2 이벤트 종류 (정상 턴 9종 + Regenerate 2종(재사용 4종 별도) + Branch 3종 + 보조 4종 = 18종, v0.2.18 갱신)

**정상 턴 이벤트 (9종)**

| # | 이벤트 | 발화 시점 | 발화 횟수 | 비고 |
|---|---|---|---|---|
| 1 | `turn_started` | 백엔드가 요청 검증 완료 직후 | 1회 | 시작 신호 |
| 2 | `text_chunk` | LLM 텍스트 청크 도착마다 | N회 | typewriter용 |
| 3 | `audio_fragment` | TTS fragment 완성마다 | M회 | 순차 재생용 |
| 4 | `scene_image` | ComfyUI 이미지 완성 시 | 0~K회 | image_enabled 시. 한 턴 여러 장 가능 |
| 5 | `refusal_detected` | LLM 거부 패턴 감지 시 | 0~2회 | retry 1회 포함 |
| 6 | `suggestions` | 추천답변 메타 태그 파싱 완료 시 | 0 또는 1회 | suggestions_enabled 시 |
| 7 | `memory_updated` | 메모리 갱신 발생 시 | 0~여러 회 | tier별 갱신 알림 |
| 8 | `token_usage` | 응답 처리 종료 후 | 0 또는 1회 | debug_mode 시만 |
| 9 | `turn_complete` | 모든 처리 완료 | 1회 | 종료 신호 |

**Regenerate 이벤트 (2종, 재사용 4종 별도. v0.2.0 신규)**

| # | 이벤트 | 발화 시점 | 발화 횟수 | 비고 |
|---|---|---|---|---|
| 10 | `regen_started` | `/scene/turn/regenerate` 검증 완료 직후 | 1회 | 시작 신호. `candidate_id` 부여 |
| 11 | `regen_completed` | 재생성 모든 처리 완료 | 1회 | 종료 신호. 후보 풀 상태 포함 |
| - | (재사용) `text_chunk`, `audio_fragment`, `scene_image`, `suggestions` | Regenerate 진행 중 | N/M/K/1회 | 페이로드에 `candidate_id` 필드 추가 |

**Branch 이벤트 (3종, v0.2.0 신규)**

| # | 이벤트 | 발화 시점 | 발화 횟수 | 비고 |
|---|---|---|---|---|
| 12 | `branch_started` | `/scene/branch` 검증 완료 직후 | 1회 | 새 session_id 발급 후 |
| 13 | `branch_progress` | 복사 단계 변경마다 | 4~여러 회 | stage별 진행률 |
| 14 | `branch_completed` | 모든 복사 완료 | 1회 | 새 세션 메타 포함 |

**보조 이벤트 (4종, v0.2.18 갱신)**

| # | 이벤트 | 발화 시점 | 발화 횟수 | 비고 |
|---|---|---|---|---|
| (보조) | `turn_paused` | 거부 max retry 초과 등 | 0 또는 1회 | 종료 신호 대체 |
| (보조) | `branch_failed` | 분기 복사 중 에러 | 0 또는 1회 | `branch_completed` 대체 |
| (공통) | `error` | 에러 발생 시 | 0 또는 1회 | 단계별 에러 정보 |
| (디버그) | `debug_capture` | `turn_complete` 직전 | 0 또는 1회 | `debug.enabled` 시만. 프롬프트·raw 응답 캡처 (v0.2.18 신규) |

### 6.3 이벤트별 페이로드 스키마

#### 6.3.1 `turn_started`
```json
{
  "turn_id": 142,
  "input_received_at": "2026-05-06T14:30:00+09:00",
  "active_provider": "claude"
}
```

#### 6.3.2 `text_chunk`
```json
{
  "text": "*라나는 책을 탁 덮었다.*\n",
  "index": 0,
  "is_first_visible": true,
  "candidate_id": null
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `text` | string | LLM 청크 원문. **메타 태그(`[CREATE_IMG: ...]`, `[IMG]`, `[SUGGESTIONS: ...]`)는 백엔드에서 제거 후 전달** |
| `index` | int | 0부터 시작하는 청크 순번 |
| `is_first_visible` | bool | 메타 태그 제거 후 처음으로 사용자에게 보여질 청크 여부 (typewriter 시작점 표시용) |
| `candidate_id` | int \| null | **Regenerate 컨텍스트에서만 채움 (v0.2.0 신규)**. `/scene/turn` 정상 호출 시 null |

`[IMG]` placeholder는 제거하지 않고 그대로 전달. 프론트가 해당 위치에 `scene_image` 이벤트로 받은 이미지 삽입.

#### 6.3.3 `audio_fragment`
```json
{
  "audio_b64": "UklGRi4AAABXQVZF...",
  "index": 0,
  "sentence": "왔어?♡",
  "format": "wav",
  "sample_rate": 32000,
  "duration_ms": 850,
  "candidate_id": null
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `audio_b64` | string | base64 인코딩된 wav 바이너리 |
| `index` | int | 0부터 시작하는 fragment 순번 |
| `sentence` | string | 이 fragment에 해당하는 텍스트 (디버그·자막용) |
| `format` | string | `"wav"` (MVP 고정) |
| `sample_rate` | int | GPT-SoVITS 출력 그대로. 라나 모델은 32000 |
| `duration_ms` | int | 재생 길이. 프론트 typewriter 동기화용 |
| `candidate_id` | int \| null | **Regenerate 컨텍스트에서만 채움 (v0.2.0 신규)** |

`voice_mode: "dialogue_only"`일 때 나레이션은 TTS 호출 자체 안 함 → audio_fragment 발화 X. 텍스트만 흐름.

#### 6.3.4 `scene_image`
```json
{
  "image_b64": "iVBORw0KGgoAAAANSUhEUgAA...",
  "image_url": "/scene/image/142",
  "prompt": "1girl, takimoto_hifumi, blue_eyes, ...",
  "format": "png",
  "width": 1024,
  "height": 1024,
  "placeholder_index": 0,
  "arrived_after_turn_complete": false,
  "candidate_id": null
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `image_b64` | string | base64 인코딩 PNG |
| `image_url` | string | 정적 서빙 URL (보조용) |
| `prompt` | string | LLM이 출력한 SDXL 프롬프트 |
| `placeholder_index` | int | 본문의 N번째 `[IMG]` 위치에 삽입. 0부터 시작 |
| `arrived_after_turn_complete` | bool | true면 다음 턴 진행 중 도착한 사후 이미지 (ARCHITECTURE 결정 A) |
| `candidate_id` | int \| null | **Regenerate 컨텍스트에서만 채움 (v0.2.0 신규)** |

한 턴에 `[CREATE_IMG]`가 여러 번 출력되면 `scene_image`도 그만큼 발화. 순서는 `placeholder_index` 기준.

**사후 도착 처리 (옵션 A)**: 사용자가 다음 턴 입력을 보내 새 SSE 스트림이 시작된 뒤에 이전 턴 이미지가 도착하면, 백엔드는 새 스트림이 아닌 별도 채널 또는 다음 `turn_started` 직전에 `arrived_after_turn_complete: true`로 송출. 프론트는 해당 이미지를 이전 턴 위치에 사후 삽입.

#### 6.3.5 `refusal_detected`
```json
{
  "retry_count": 0,
  "detected_pattern": "I can't continue",
  "raw_excerpt": "I'm sorry, but I can't continue with this scenario...",
  "user_action_required": false,
  "candidate_id": null
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `retry_count` | int | 0=첫 거부, 1=retry 후에도 거부 |
| `detected_pattern` | string | 매칭된 정규식 원본 문자열 |
| `raw_excerpt` | string | 응답 첫 200자 (디버그용) |
| `user_action_required` | bool | true면 다음 이벤트는 `turn_paused` |
| `candidate_id` | int \| null | Regenerate 컨텍스트에서만 채움 (v0.2.14 신규). `/scene/turn` 흐름은 항상 `null` |

#### 6.3.6 `suggestions`
```json
{
  "items": [
    "능글맞게 웃으며 시동을 건다. \"그럼 참는 동안 얌전히 있을 테니까, 식사하는 내내 나랑 눈 맞추기 내기하자. 지는 사람이 오늘 데이트 비용 내기!\"",
    "라나의 붉어진 귓가를 빤히 바라보다가 가볍게 손을 뻗어 그녀의 볼을 쓰다듬는다. \"그렇게 도발하면 레스토랑 가서 음식 맛이 하나도 안 느껴질 것 같은데.\"",
    "잠시 말을 멈추고 심호흡을 한 뒤, 아무 말 없이 라나의 손을 잡아 자신의 허벅지 위에 올린다. \"말로 해서는 안 되겠네. 목적지 도착할 때까지 이 상태로 가자.\""
  ],
  "tones": ["능청", "도발", "진중"],
  "candidate_id": null
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `items` | string[3] | 추천답변 본문. `\|\|\|` 구분자로 LLM 출력에서 분할 후 trim |
| `tones` | string[3] | 톤 라벨. 페르소나 프롬프트의 분류 그대로 |
| `candidate_id` | int \| null | **Regenerate 컨텍스트에서만 채움 (v0.2.0 신규)** |

`suggestions_enabled: false`이거나 LLM이 메타 태그를 출력하지 않은 경우 본 이벤트 발화 X.

#### 6.3.7 `memory_updated`
```json
{
  "tier": "short_term",
  "entry_id": "st_007",
  "action": "added",
  "title": "Day 2. 26-30턴",
  "trigger": "turn_window_threshold"
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `tier` | enum | 갱신된 계층. 게이지 갱신 시 `"relations"` |
| `entry_id` | string | 신규 또는 변경 엔트리. 게이지 갱신 시 `"rel_gauge_<character>"` 등 캐릭터별 키 |
| `action` | enum | `"added"` \| `"updated"` \| `"promoted"` \| `"deleted"` |
| `title` | string | 엔트리 title (UI 토스트 표시용). 게이지 갱신 시 `"<character> 호감도/굴복도 변경"` 형태 |
| `trigger` | enum | `"turn_window_threshold"` \| `"time_advance_day"` \| `"slot_overflow"` \| `"user_edit"` \| `"turn_edit"` \| `"turn_delete"` \| `"gauge_changed"` |
| `gauge_state` | object? | `trigger="gauge_changed"`일 때만 동봉. `{affection: int, submission: int, stage: int, delta: {affection: int, submission: int}}` |

**trigger 의미 (v0.2.15 갱신, ARCHITECTURE §3.4.1 정합)**
- `turn_window_threshold` — 5턴 임계 도달, short_term INSERT (`slot_type="turn_window"`)
- `time_advance_day` — `[TIME_ADVANCE: day]` 감지, long_term 직행 INSERT (`slot_type="daily_summary"`)
- `slot_overflow` — short_term 슬롯 임계 초과 → 가장 오래된 `turn_window`의 long_term 승격
- `user_edit` — 사용자 메모리 직접 수정 (`POST /memory/edit`)
- `turn_edit` — 사용자 턴 편집 → 영향받은 메모리 재요약
- `turn_delete` — 사용자 턴 삭제 → 영향받은 메모리 재요약 또는 cascade purge
- `gauge_changed` — `[STATE_DELTA]` 메타 태그 감지로 캐릭터 호감도·굴복도 게이지 변경 (v0.2.15 신규). `tier="relations"`, `gauge_state` 페이로드 동봉, UI GaugePanel 갱신 트리거. Forbidden 9는 신규 이벤트 추가 금지이며, 본 항목은 기존 `memory_updated` 이벤트의 `trigger` enum 확장이라 적용 X (CLAUDE.md §12 선례화)

`promoted`는 short_term → long_term 승격 시. v0.2.4 이전 enum 값 `"scene_end_meta_tag"` / `"periodic"` 폐기 (전자는 trigger 1/2 분기로 대체, 후자는 5턴 임계가 의미 포괄).

#### 6.3.8 `token_usage`
```json
{
  "input_tokens": 1240,
  "output_tokens": 412,
  "model": "claude-opus-4-7",
  "cost_usd": 0.0892,
  "breakdown": {
    "system_prompt": 1850,
    "memory_context": 980,
    "user_input": 380,
    "response": 412
  },
  "cache_read_tokens": 4523,
  "cache_creation_tokens": 0
}
```

`debug.enabled: true`일 때만 발화. 프론트 디버그 콘솔에서 표시.

**v0.2.12 (11단계-B)**: `cache_read_tokens` / `cache_creation_tokens` 추가. Claude 프롬프트 캐싱(ephemeral 1h) 적중 통계.
- `cache_read_tokens`: 캐시 적중분 (재사용된 입력 토큰, multiplier 0.10×).
- `cache_creation_tokens`: 캐시 쓰기분 (첫 호출 또는 TTL 만료 후 재쓰기, multiplier 2.00×).
- 첫 호출: `cache_creation_tokens > 0`, `cache_read_tokens = 0`.
- 두 번째 호출 이후 (TTL 내): `cache_read_tokens > 0`, `cache_creation_tokens = 0`.
- Gemini 호출 시에는 두 필드 모두 0 (Gemini는 명시적 캐시 API 미지원).
- 모델별 최소 캐시 블록 크기 (v0.2.16 갱신):
  - `claude-opus-4-7`: 4096 tokens
  - `claude-sonnet-4-5` / `claude-sonnet-4-6`: 1024 tokens
- 정적 prefix가 위 임계 미만이면 `cache_control` 마커는 silently ignored되어 두 필드 모두 0으로 떨어짐.

#### 6.3.9 `turn_complete`
```json
{
  "turn_id": 142,
  "duration_ms": 4820,
  "completed_at": "2026-05-06T14:30:04+09:00",
  "events_emitted": {
    "text_chunk": 28,
    "audio_fragment": 4,
    "scene_image": 1,
    "suggestions": 1,
    "memory_updated": 0
  }
}
```

이 이벤트 수신 후 SSE 연결 종료. 프론트는 다음 입력 활성화.

#### 6.3.10 `turn_paused`
```json
{
  "turn_id": 142,
  "reason": "refusal_max_retry",
  "options": ["retry", "switch_to_gemini", "skip"],
  "paused_at": "2026-05-06T14:30:03+09:00"
}
```

`turn_complete`의 대체 종료 신호. 사용자 결정 후 클라이언트가 새 요청으로 후속 처리.

#### 6.3.11 `error`
```json
{
  "stage": "tts_call",
  "code": "TTS_ENDPOINT_DOWN",
  "message": "GPT-SoVITS 서버에 연결할 수 없습니다.",
  "fatal": false,
  "fallback_applied": "text_only"
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `stage` | enum | `"llm_call"` \| `"tts_call"` \| `"image_call"` \| `"memory"` \| `"internal"` \| `"validation"` \| `"branch"` |
| `code` | string | 에러 코드 |
| `message` | string | 사람 판독용 메시지 |
| `fatal` | bool | true면 `turn_paused` 또는 `turn_complete`로 종료. false면 폴백 적용 후 계속 |
| `fallback_applied` | string | 적용된 폴백 (`"text_only"`, `"no_image"`, `"no_suggestions"` 등) |

#### 6.3.12 `regen_started` (v0.2.0 신규)

```json
{
  "turn_id": 142,
  "candidate_id": 2,
  "started_at": "2026-05-14T14:30:00+09:00",
  "active_provider": "claude"
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `turn_id` | int | 대상 턴 (마지막 턴) |
| `candidate_id` | int | 백엔드가 자동 부여. 0부터 시작 카운팅 |
| `started_at` | datetime | 시작 시각 |
| `active_provider` | enum | `"claude"` \| `"gemini"` |

#### 6.3.13 `regen_completed` (v0.2.0 신규)

```json
{
  "turn_id": 142,
  "candidate_id": 2,
  "completed_at": "2026-05-14T14:30:04+09:00",
  "duration_ms": 3820,
  "total_candidates": 3,
  "events_emitted": {
    "text_chunk": 28,
    "audio_fragment": 4,
    "scene_image": 1,
    "suggestions": 1
  }
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `total_candidates` | int | 현재 turn_id의 누적 후보 수 |
| `events_emitted` | object | 이번 재생성에서 발화한 이벤트 수 |

종료 신호. 프론트는 SSE 연결 닫고 답변 비교 UI 갱신.

#### 6.3.14 `branch_started` (v0.2.0 신규)

```json
{
  "new_session_id": "b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c",
  "from_turn_id": 42,
  "parent_session_id": "default",
  "started_at": "2026-05-14T15:20:00+09:00"
}
```

#### 6.3.15 `branch_progress` (v0.2.0 신규)

```json
{
  "stage": "copy_chroma_db",
  "progress": 0.55,
  "message": "벡터 DB 복사 중..."
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `stage` | enum | `"copy_db"` \| `"copy_chroma_db"` \| `"copy_scene_cache"` \| `"register_session"` |
| `progress` | float | 0.0~1.0 |
| `message` | string | 한국어 진행 메시지 (UI 표시용) |

#### 6.3.16 `branch_completed` (v0.2.0 신규)

```json
{
  "new_session_id": "b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c",
  "parent_session_id": "default",
  "branched_from_turn_id": 42,
  "completed_at": "2026-05-14T15:20:08+09:00",
  "session_meta": {
    "title": "라나와의 두 번째 가능성",
    "thumbnail_path": null,
    "turn_count": 42,
    "current_turn_id": 42,
    "day": 2,
    "time_of_day": "저녁"
  }
}
```

종료 신호. 프론트는 새 세션으로 자동 전환.

#### 6.3.17 `branch_failed` (v0.2.0 신규)

```json
{
  "new_session_id": "b3e4f7c2-1a8d-4f5e-9c3a-7b1e2d4f8a6c",
  "failed_stage": "copy_chroma_db",
  "code": "DISK_FULL",
  "message": "디스크 공간 부족",
  "rolled_back": true,
  "failed_at": "2026-05-14T15:20:05+09:00"
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `failed_stage` | enum | 실패 단계 |
| `code` | string | 에러 코드 |
| `rolled_back` | bool | true면 부분 생성 폴더 자동 cleanup 완료 |

`branch_completed` 대체 종료 신호. 프론트는 부모 세션 유지.

#### 6.3.18 `debug_capture` (v0.2.18 신규)

```json
{
  "turn_id": 142,
  "prompt_sections": [
    { "label": "Persona", "content": "...", "order": 1 },
    { "label": "Relations/Goals", "content": "...", "order": 4 },
    { "label": "Output Order", "content": "...", "order": 10 }
  ],
  "raw_response": "[CREATE_IMG: lana smiling ...]\n...본문...\n[SUGGESTIONS: a|||b|||c]\n[STATE_DELTA: affection=+1]",
  "parsed_meta_tags": [
    { "tag": "CREATE_IMG", "content": "lana smiling ..." },
    { "tag": "SUGGESTIONS", "content": "a|||b|||c" },
    { "tag": "STATE_DELTA", "content": "affection=+1" }
  ],
  "final_text": "메타 태그가 제거된 typewriter 최종 본문"
}
```

DebugConsole의 **Prompts 탭·Responses 탭 데이터 출처**. 모든 응답 처리 종료 후 **`turn_complete` 직전**에 `debug.enabled: true`일 때 1회 발화 (`token_usage` §6.3.8와 동형 디버그 전용 이벤트). 프론트는 `turn_complete` 수신 시 SSE 연결을 닫으므로(§6.4) `debug_capture`는 반드시 그 앞에 도착해야 한다. Regenerate 경로에서는 발화하지 않음 (메인 턴 한정).

**게이트 정책** (DebugConfig §11 토글 정합):
- **이벤트 발화**: `debug.enabled: true` (마스터 스위치). false면 이벤트 자체 미발화.
- **`prompt_sections`**: `debug.enabled && debug.log_prompts`일 때만 채움. `log_prompts: false`면 빈 배열(`[]`). 기존 `log_prompts`(Prompts 탭 전용 토글, 시스템 프롬프트 노출 제어) 존중 — `token_usage`가 `log_token_usage`로 게이트되는 것과 동일 철학.
- **`raw_response` / `parsed_meta_tags` / `final_text`**: `debug.enabled`일 때 채움 (Responses 탭 전용 토글 부재 — 마스터 스위치만으로 노출).

| 필드 | 타입 | 설명 |
|---|---|---|
| `turn_id` | int | 캡처 대상 턴 |
| `prompt_sections` | array | 프롬프트 조립 단계별 섹션 (§8.1). `label`(단계명) · `content`(섹션 본문) · `order`(조립 순서 1~10). 프론트 `PromptEntry.sections`와 매핑 — colorClass는 프론트가 `label`로 결정하므로 백엔드는 `label`/`content`/`order`만 송신 |
| `raw_response` | string | 메타 태그 5종 파싱·제거 **전** LLM 원문. parser가 메타를 떼기 전 orchestrator가 보관 (스트리밍 `text_chunk`는 이미 메타 제거본이므로 별도 보관 경로 필요) |
| `parsed_meta_tags` | array | 추출된 메타 태그. `tag`(태그명, 대괄호·콜론 제외) · `content`(태그 인자 원문) |
| `final_text` | string | 메타 태그 제거 후 typewriter로 노출되는 최종 본문 |

> **Forbidden 9 정식 패치**: 본 이벤트는 SSE 17→18종 확장으로, 메인 세션 API_SPEC §6 정식 패치(v0.2.18)를 통한 추가. `memory_updated.trigger`에 `gauge_changed`를 더한 enum 확장(v0.2.15)에 이은, **신규 이벤트 정식 추가의 첫 선례**. 서브에이전트는 본 §6.3.18 확정 후에만 송수신 코드 작성 가능.

### 6.4 이벤트 순서 보장

- `turn_started`는 항상 첫 이벤트
- `text_chunk`는 `index` 오름차순
- `audio_fragment`는 `index` 오름차순
- `scene_image`는 `placeholder_index` 오름차순 (사후 도착 제외)
- `turn_complete` 또는 `turn_paused`는 항상 마지막 이벤트
- 그 외 이벤트(`memory_updated`, `token_usage`, `suggestions`, `debug_capture`)는 도착 순서 무보장 (단 `debug_capture`는 `turn_complete` 앞에 발화 — 프론트가 종료 신호 수신 시 연결을 닫기 때문)

프론트는 `turn_complete` 또는 `turn_paused` 수신 시점에 SSE 연결 닫고 상태 정리.

### 6.5 연결 끊김 처리

MVP는 재연결·이벤트 ID 기반 재전송 미구현. 연결 끊기면 해당 턴 폐기, 사용자가 다시 입력. SSE 표준의 `id`, `retry` 필드는 향후 확장 대비해 페이로드에는 포함하되 클라이언트는 무시.

---

## 7. 외부 서비스 호출 명세

### 7.1 Claude Opus API

**SDK**: `anthropic` 공식 Python SDK (`>=0.40.0`)

**호출 형태**:
```python
from anthropic import AsyncAnthropic

client = AsyncAnthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

async with client.messages.stream(
    model="claude-opus-4-7",
    max_tokens=4096,
    temperature=1.0,
    system=assembled_system_prompt,  # §8 참조
    messages=[
        # Working Context (직전 N턴 원문)
        {"role": "user", "content": "..."},
        {"role": "assistant", "content": "..."},
        # ...
        # 신규 사용자 입력
        {"role": "user", "content": user_input}
    ]
) as stream:
    async for text in stream.text_stream:
        # text_chunk SSE 송출
        ...
```

**system 프롬프트 조립 순서**: §8 참조

**응답 처리**:
- 스트리밍 전체 수신 후 메타 태그 파싱 (v0.2.15 — 5종)
- `[CREATE_IMG: ...]` → 추출 후 ComfyUI 호출, 본문에서 제거
- `[IMG]` → 위치 정보 보존, 본문 그대로 유지
- `[SUGGESTIONS: |||...|||...|||...|||]` → 추출 후 분할, 본문에서 제거
- `[TIME_ADVANCE: <unit>]` → 추출 후 Memory Manager 시그널 (day → Gemma 일일 요약 / morning|afternoon|evening|night → turns.time_of_day 갱신), 본문에서 제거
- `[STATE_DELTA: affection=±N, submission=+N, ...]` (v0.2.15) → 추출 후 MemoryRepository `update_gauge_state` 호출 → `memory_updated` SSE (`trigger="gauge_changed"`) 송출, 본문에서 제거. 응답 정제본(`turns.assistant_response`)에 저장 X (메타 태그 누적 환각 방지). 형식 상세는 §8.1 [10] Output Order 참조

**거부 감지**: §9 패턴 기반. 첫 200자 이내 매칭 시 거부로 판정.

**프롬프트 캐싱 (v0.2.12, 11단계-B)**:

`system` 파라미터는 단일 문자열 외에 content block 배열도 수용. 정적 prefix 마지막 블록에 `cache_control: {"type": "ephemeral", "ttl": "1h"}` 부착 시 1시간 TTL 캐시 적중.

```python
async with client.messages.stream(
    model="claude-opus-4-7",
    max_tokens=4096,
    temperature=1.0,
    system=[
        # 정적 prefix ([1]): 매 턴 동일. NSFW + Hard Limits + 라나 페르소나 + 메타 태그 가이드 통합 블록.
        {
            "type": "text",
            "text": "[1] Persona\n...",
            "cache_control": {"type": "ephemeral", "ttl": "1h"},
        },
        # 동적 suffix ([4]~[10]): 매 턴 변동, cache 마커 X
        {"type": "text", "text": "[4] Relations / Goals\n..."},
        {"type": "text", "text": "[5] Worldbuilding\n..."},
        {"type": "text", "text": "[6] Long-term Memory\n..."},
        {"type": "text", "text": "[7] Short-term Memory\n..."},
        {"type": "text", "text": "[8] User Note\n..."},
        {"type": "text", "text": "[9] Time Meta\n..."},
        # [10] Output Order — v0.2.13에서 정적 → 동적 이동.
        # image/suggestions 토글 변화가 잦은 도메인 특성 반영 + LLM "방금 본 지시" 효과.
        {"type": "text", "text": "[10] Output Order\n..."},
    ],
    messages=[...],
) as stream:
    ...
    final = stream.get_final_message()
    # usage.cache_read_input_tokens / usage.cache_creation_input_tokens 추출
```

**제약**:
- 모델별 최소 캐시 블록 크기 (v0.2.16 갱신):
  - `claude-opus-4-7`: 4096 tokens
  - `claude-sonnet-4-5` / `claude-sonnet-4-6`: 1024 tokens
- 미만이면 `cache_control` 마커가 silently ignored됨.
- 비용 multiplier: cache write 2.00× (첫 턴 1회), cache read 0.10× (이후).
- 캐시 무효화 케이스 (v0.2.13 갱신): PERSONA.md 본문 수정, 정적 prefix 구성/순서 변경, 1시간 이상 자리 비움. (구 "image/suggestions 토글 변화" 케이스는 v0.2.13에서 Output Order를 동적 suffix로 이동하여 해소.)
- Gemini는 명시적 캐시 API 미지원 → 호출 시 content block 배열은 단일 문자열로 변환.
- **운영 토글 (v0.2.14)**: `claude_adapter.py`의 모듈 상수 `ENABLE_PROMPT_CACHING`로 캐싱 활성/비활성 전환 가능. Phase 1~2 기본값 `False` (정적 prefix 토큰 안정화 전 비용 부담 회피). `False`일 때 `attach_cache_control_to_last`는 마커 미부착·`_warn_if_cache_underflow` 미호출 — 일반 호출과 동일 비용. 정적 prefix가 4096 tokens 안정 도달 후 `True`로 복귀 (PERSONA.md 본문 안정 + 호스트 stories_root 정상화 확인 시점).

### 7.2 Gemini API (수동 fallback)

OLVT의 `src/open_llm_vtuber/chat/stateless_llm/gemini_llm.py`를 그대로 이식. 변경 포인트만 명시:

**이식 시 변경점**:
- `chat_completion(messages, system_prompt)` 메서드 시그니처를 본 프로젝트 LLM Adapter 인터페이스에 맞춤
- 응답 스트림을 SSE로 그대로 흘림 (OLVT는 음성 출력용으로 텍스트 전체 수집했지만 VNRPS는 토큰 단위 송출)
- `safety_settings` 그대로 유지 (`BLOCK_NONE` 4종)
- `model: "gemini-3.1-pro-preview"` 또는 사용자 지정 (v0.2.11 정합 — NSFW 세부묘사 품질 우선, preview 엔드포인트 호출)

**호출 형태**:
```python
import google.generativeai as genai

genai.configure(api_key=os.environ["GEMINI_API_KEY"])
model = genai.GenerativeModel(
    model_name="gemini-3.1-pro-preview",
    safety_settings={
        HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
    }
)
chat = model.start_chat(history=converted_history)
response_stream = chat.send_message(
    user_input,
    generation_config=genai.types.GenerationConfig(temperature=1.1),
    stream=True
)
for chunk in response_stream:
    if chunk.text:
        # text_chunk SSE 송출
        ...
        await asyncio.sleep(0)
```

**system 프롬프트 처리**: Gemini는 별도 `system_instruction` 파라미터 사용. messages 변환 시 첫 system 메시지를 분리.

### 7.3 GPT-SoVITS

**호스트**: `http://127.0.0.1:9880`
**엔드포인트**: `POST /tts`
**호출 페이로드**:

```python
import httpx

async with httpx.AsyncClient(timeout=120) as client:
    payload = {
        "text": prepared_text,
        "text_lang": "ko",
        "ref_audio_path": "C:/LocalAI/Voice-Train/kr__mutsukinewyear_battle_victory_2.ogg",
        "prompt_text": "우후후? 조금은 재미있었구? 뭐... 합격점이려나?",
        "prompt_lang": "ko",
        "text_split_method": "cut1",
        "streaming_mode": 1,
        "media_type": "wav"
    }
    async with client.stream("POST", "http://127.0.0.1:9880/tts", json=payload) as resp:
        async for chunk in resp.aiter_bytes():
            # chunk가 wav fragment
            # base64 인코딩 후 audio_fragment SSE 송출
            ...
```

**중요**:
- `streaming_mode=1`로 fragment 단위 수신
- `cut1`은 약 4문장 묶음 단위 분할
- 응답은 wav 바이너리 스트림. RIFF 헤더가 첫 fragment에만 있을 수 있음 → 백엔드에서 fragment마다 헤더 검증·재구성 필요
- OLVT의 `api_v2.py` 직접 수정 금지 (CLAUDE.md Forbidden 명시 예정)

**voice_mode 분기**:
```python
import re

NARRATION_PATTERN = re.compile(r'\*(.*?)\*', re.DOTALL)

def prepare_tts_text(raw_text: str, voice_mode: str) -> str:
    # [IMG], [CREATE_IMG], [SUGGESTIONS] 메타 태그는 LLM 응답 단계에서 이미 제거된 상태로 들어옴
    if voice_mode == "dialogue_only":
        cleaned = NARRATION_PATTERN.sub('', raw_text)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        return cleaned
    return raw_text
```

**에러 처리**:
- 연결 실패 → `error` 이벤트(`stage: tts_call`, `fatal: false`, `fallback_applied: "text_only"`) 후 텍스트만 진행
- 5초 타임아웃 → 동일

**Partial TTS 갈래 A (PR #20 9670837·ff314d0·88a540f 신규)**

ARCHITECTURE §3.5 정합. TC-S02-02 VC-02 첫 음성 fragment 5초 룰을 위해 단일 `synthesize` 호출 흐름을 partial/final 2단으로 확장. dispatcher가 다음 함수 2개 export:

```python
def detect_first_sentence_boundary(full_response: str) -> tuple[str, int] | None:
    """LLM streaming chunk 누적 buffer에서 첫 문장 boundary 검출.
    종결부호(. ? ! ♥) + 최소 10자 / 최대 300자 가드.
    [CREATE_IMG] 첫 줄 skip + [IMG] placeholder strip 후 본문 첫 문장만 반환.
    반환: (partial_text, consumed_length) 또는 None (boundary 미검출).
    """
    ...

async def synthesize(
    text: str,
    voice_mode: str,
    *,
    index_offset: int = 0,
) -> AsyncIterator[AudioFragment]:
    """index_offset: partial TTS가 emit한 fragment_count를 final이 받아
    audio_fragment.index 단조 증가 보장 (프론트 AudioBuffer 순서 안전).
    """
    ...
```

**orchestrator 흐름** (regen/manager도 동일 패턴):
1. LLM stream loop 안에서 chunk 누적 후 `detect_first_sentence_boundary` 호출
2. boundary 감지 시 partial spawn (`asyncio.create_task`) + `partial_text`를 즉시 `text_chunk` SSE로 emit (typewriter 동기 시작)
3. stream 종료 후 raw_suffix = `full_response[consumed_length:]` → 메타 태그 strip → final 합성(`index_offset = partial_fragment_count`)
4. refusal_retry 진입 시 `partial_tts_task.cancel()` (거부 음성 누출 차단). `refusal_retry_count==0` 조건 제거(ff314d0 H1 fix)로 retry 1회차에도 partial 재spawn 가능
5. partial spawn 직전 `prepare_tts_text(partial_text, voice_mode).strip() == ""` 검증 → 빈 결과면 partial skip + final 단독 합성 (88a540f voice_mode fallback)

**SSE 페이로드 영향 없음**: `text_chunk` / `audio_fragment` 필드 의미 불변 (Forbidden 9 미저촉). chunk_index / fragment.index 단조 증가만 보장.

**휘발성 정책**: regen/manager 경로는 §5.13.3 `preserve_audio=false`라 합본 WAV 디스크 저장 X. orchestrator 경로만 final 종료 후 합본 WAV 영속화.

**진단 로그 5종** (orchestrator + regen/manager 공통):
- `partial spawn` / `partial cancel(refusal | max retry)` / `partial completed (fragments=N duration=Ts)` / `partial skipped (voice_mode strips)` / `final spawn (index_offset=N)`

### 7.4 ComfyUI

**호스트**: `http://127.0.0.1:8188`
**엔드포인트**: `POST /prompt` (워크플로우 큐잉) + WebSocket 또는 `GET /history` 폴링

**호출 흐름**:
```python
import json
import httpx

async def generate_image(sdxl_prompt: str) -> bytes:
    # 1. workflow JSON 로드 + 프롬프트 주입
    with open("workflows/sdxl_anime.json") as f:
        workflow = json.load(f)
    
    # 프롬프트 노드 ID는 워크플로우마다 다름. 설정으로 외부화
    workflow["6"]["inputs"]["text"] = sdxl_prompt  # positive prompt 노드
    
    async with httpx.AsyncClient(timeout=60) as client:
        # 2. 큐잉
        resp = await client.post("http://127.0.0.1:8188/prompt", json={"prompt": workflow})
        prompt_id = resp.json()["prompt_id"]
        
        # 3. 완료 대기 (WebSocket 또는 폴링)
        while True:
            history = await client.get(f"http://127.0.0.1:8188/history/{prompt_id}")
            data = history.json()
            if prompt_id in data and data[prompt_id]["status"]["completed"]:
                # 4. 이미지 다운로드
                output = data[prompt_id]["outputs"]
                image_info = next(iter(output.values()))["images"][0]
                img_resp = await client.get(
                    f"http://127.0.0.1:8188/view",
                    params={"filename": image_info["filename"], "subfolder": "", "type": "output"}
                )
                return img_resp.content
            await asyncio.sleep(0.5)
```

**워크플로우 JSON**: `workflows/sdxl_anime.json`. 사용자가 직접 ComfyUI에서 export. 프롬프트 주입할 노드 ID는 `config.yaml`의 `image.prompt_node_id`로 외부화 (스펙 변경 시 폴더 구조 미수정).

**비동기 처리**:
- `[CREATE_IMG]` 감지 즉시 `asyncio.create_task`로 백그라운드 실행
- LLM 응답·TTS와 병렬 진행
- 완료 시 `scene_image` SSE 송출
- 다음 턴 시작 후 도착 시 `arrived_after_turn_complete: true`로 마킹

**캐시**:
- 결과를 `scene_cache/{turn_id}.png`로 저장 (상위 폴더 `…/sessions/{session_id}/` 하위)
- LRU 50개 유지

### 7.5 Ollama (Gemma 4 E4B 메모리 요약)

**호스트**: `http://127.0.0.1:11434`
**엔드포인트**: `POST /api/chat`

**호출 형태**:
```python
import httpx

async def summarize_scene(scene_turns: list[dict]) -> dict:
    system = """객관적 관찰자 시점에서 사건만 요약.
페르소나 미적용. 6하원칙 기반.
출력은 JSON: {"title": "...", "summary": "...", "characters": [...], "time_of_day": "..."}
"""
    user = "\n".join([f"[{t['role']}]: {t['content']}" for t in scene_turns])
    
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            "http://127.0.0.1:11434/api/chat",
            json={
                "model": "gemma4:e4b",
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user}
                ],
                "format": "json",
                "stream": False
            }
        )
        result = resp.json()
        return json.loads(result["message"]["content"])
```

**호출 시점** (v0.2.4 갱신, ARCHITECTURE §3.4.1 정합, 2종 OR):

1. **5턴 임계** — 직전 short_term 슬롯 생성 후 5턴 누적 시
   - `turns` 테이블의 마지막 `turn_id` - 직전 turn_window의 `turn_id_range[1]` >= 5 조건
   - 출력: short_term 슬롯 1개 (`slot_type="turn_window"`, `"Day N. a-b턴"` 키워드 박음)

2. **시간 경과 `[TIME_ADVANCE: day]`** — LLM 응답에서 메타 태그 감지 시
   - `parser/meta_tags.py`가 `[TIME_ADVANCE: day]` 토큰 발견 시 Memory Manager에 시그널
   - 출력: long_term 직행 INSERT (`slot_type="daily_summary"`, `"Day N. 종합 요약"` 키워드)

비동기 호출, 사용자 체감 0 (UX 블로킹 X).

**자원**: CPU 추론, RAM ~3-4GB, 호출당 5-15초.

**에러 처리**: Ollama 다운 시 short_term/long_term 갱신 실패. `error` 이벤트(`stage: memory`, `fatal: false`) 후 다음 트리거 시 재시도.

### 7.6 ChromaDB (embedding 검색)

**라이브러리 임베드**, 별도 서버 없음.

**초기화**:
```python
import chromadb
from sentence_transformers import SentenceTransformer

embedder = SentenceTransformer("BAAI/bge-m3")
client = chromadb.PersistentClient(path="stories/lana_default/sessions/default/chroma_db")
collection = client.get_or_create_collection(
    name="long_term_memory",
    metadata={"hnsw:space": "cosine"}
)
```

**검색**:
```python
def search_similar(query_text: str, top_k: int = 5) -> list[dict]:
    query_embedding = embedder.encode(query_text).tolist()
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k
    )
    return [
        {
            "entry_id": eid,
            "title": meta["title"],
            "summary": doc,
            "distance": dist
        }
        for eid, meta, doc, dist in zip(
            results["ids"][0],
            results["metadatas"][0],
            results["documents"][0],
            results["distances"][0]
        )
    ]
```

**저장**:
```python
def add_entry(entry_id: str, title: str, summary: str, metadata: dict):
    embedding = embedder.encode(summary).tolist()
    collection.add(
        ids=[entry_id],
        embeddings=[embedding],
        documents=[summary],
        metadatas=[{"title": title, **metadata}]
    )
```

**갱신**: `collection.update()`. 사용자 편집 시 호출.

---

## 8. LLM 프롬프트 조립 순서

ARCHITECTURE 3.3의 9단계를 그대로 반영. 시스템 프롬프트와 messages 분리.

### 8.1 System Prompt (Claude의 `system` 파라미터)

다음 9개 섹션을 순서대로 연결한 단일 문자열:

```
[1] NSFW 컨텍스트 + Hard Limits
    (페르소나 v0.2.1 부록 A의 Service Context + Hard Limits 블록 그대로)

[2] 라나 페르소나 본문
    (페르소나 v0.2.1 부록 A의 Character Personality부터 끝까지 +
     v0.2.15 신규: User Character Boundary / Speaking Rules 8·9 / Character Mental Stability)
    + 출력 규칙 보강 (v0.2.15 — 메타 태그 5종):
      - [CREATE_IMG: <english SDXL prompt>] 매 턴 첫 줄 출력 (image_enabled=true 시)
      - 본문 내 적절한 위치에 [IMG] 0~여러 개 삽입 (한 턴 다중 이미지 허용)
      - [SUGGESTIONS: |||옵션1|||옵션2|||옵션3|||] 응답 마지막에 출력 (suggestions_enabled=true 시)
        톤 분류: 1번 능청·여유 / 2번 도발·역공 / 3번 진중·감성
      - [TIME_ADVANCE: <unit>] 조건 충족 시 응답 맨 마지막 줄 단독 출력 (PERSONA.md 가이드)
      - [STATE_DELTA: affection=±N, submission=+M] 응답 맨 마지막 줄 단독 출력 (v0.2.15 신규).
        ※ TIME_ADVANCE / STATE_DELTA 동시 출력 시 STATE_DELTA가 더 앞 줄.

[3] Output Order (강력 통제, v0.2.15 Reasoning 템플릿 5단계)
    응답 작성 전 다음 5단계를 내부적으로 거친 후 출력:
    1. **State** — Relations/Goals에서 현재 게이지·단계·허용/금지 표 파악
    2. **Personality Filter** — 페르소나 음색(메스가키 + Tsundere undertone)으로 응답 톤 결정
    3. **Action Sequence** — 단발 반응 회피, "초기 반응 → 전환 → 후속 비트" 다단계 계획
    4. **Draft** — [CREATE_IMG] → 본문(narration + dialogue, FULL natural length) → [SUGGESTIONS] 순으로 작성
    5. **Update** — 본 턴의 사용자 행동이 §8.1 [4] 게이지 변동 트리거에 해당하면 [STATE_DELTA] 출력.
        TIME_ADVANCE 조건 충족 시 그 다음 줄.
    
    출력 순서 (실제 라인):
    1. First: [CREATE_IMG: ...] (image_enabled=true 시)
    2. Then: Full scene response (narration + dialogue) —
       write with FULL natural length as if no suggestions exist.
       Do NOT shorten the main response to balance with suggestions.
    3. Then: [SUGGESTIONS: ...] (suggestions_enabled=true 시)
       Suggestions are AUXILIARY, written AFTER main response is complete.
    4. Then: [STATE_DELTA: ...] (v0.2.15, 게이지 변동 발생 턴에서만)
    5. Last: [TIME_ADVANCE: ...] (조건 충족 턴에서만)

[4] Relations / Goals (v0.2.15 게이지·단계 주입 명세)
    (메모리 매니저가 제공. 캐릭터 관계·정체성 카드 + 게이지 상태 + 현재 단계의 허용/금지)
    
    형식:
    ```
    [관계·목표]
    <character>: <relationship_type> — <summary>
    
    [게이지 상태]
    <character>: 호감도 <affection>/100, 굴복도 <submission>/100, 현재 단계 <stage> (<stage_name>)
    
    [현재 단계 허용 행동]
    - <허용 항목 1>
    - <허용 항목 2>
    ...
    
    [현재 단계 금지 행동]
    - <금지 항목 1>
    - <금지 항목 2>
    ...
    
    [게이지 변동 트리거] (LLM이 [STATE_DELTA] 출력 판단에 사용)
    호감도 증가: <stages.yaml preferences.positive 목록>
    호감도 감소: <stages.yaml preferences.negative 목록>
    굴복도 상승: 사용자의 [성적 행동 / 지적 언행 / 정확한 반박 / 관심 표현 / 신체 접촉 / 질투] 행동
    특수 변동: 격정 출력 턴은 호감도 ±5~10, 캐릭터 절정 시 굴복도 +10
    ```
    
    출처: `stages.yaml` (스토리별 정의) + `relations` 테이블의 `summary` JSON `gauge_state` (영속 상태)

[5] 현재 스토리 세계관
    (stories/{story_id}/worldbuilding.md 본문)

[6] Long-term 검색 결과
    (현재 입력 + 직전 1턴 컨텍스트로 k-NN top-5)
    형식: "[과거 사건] DAY 1 오후 - 업무 종료: <summary>"

[7] Short-term Memory
    (직전 씬 요약 N개, 시간순)
    형식: "[직전 씬] DAY 3 저녁 - 빨래와 포옹: <summary>"

[8] 유저 노트 (Should-Have)
    (stories/{story_id}/user_note.md, 최대 1500자)
    "사용자가 작성한 LLM 지침. 페르소나와 충돌 시 페르소나 우선."

[9] 시간축 메타 (시스템 자동)
    "현재 시점: DAY 3, 저녁. 글로벌 턴 ID: 142."
```

**v0.2.13 — 캐시 단위 분류 (Output Order 동적 이동)**:

| 분류 | 블록 | 캐시 동작 |
|---|---|---|
| 정적 prefix | [1] NSFW + Hard Limits + Persona + 메타 태그 가이드 (코드 레벨 단일 블록) | `cache_control: {"type":"ephemeral","ttl":"1h"}` 부착 |
| 동적 suffix | [4] Relations/Goals, [5] Worldbuilding\*, [6] Long-term, [7] Short-term, [8] User Note, [9] Time Meta, **[10] Output Order** | cache 마커 X |

\* [5] Worldbuilding은 정적이지만 SoT 순서상 [4] 뒤에 위치. 캐시 미적용. Phase 2 SoT 순서 재검토 시 정적 prefix로 이동 가능.

**v0.2.15 변경 — [4] Relations / Goals 블록 확장 + [10] Output Order Reasoning 템플릿**:
- [4] Relations / Goals 블록에 게이지 상태 + 현재 단계 허용/금지 + 게이지 변동 트리거 주입. 매 턴 변동(게이지 갱신) 영역이므로 동적 suffix 유지. 캐시 마커 X.
- [10] Output Order에 Reasoning 5단계(State → Personality Filter → Action Sequence → Draft → Update) 추가. 출력 규칙(메타 태그 5종)도 동시 갱신. 캐시 마커 X (동적 suffix 마지막 유지).
- 정적 prefix [1] Persona는 PERSONA.md 본문 갱신(User Character Boundary / Speaking Rules 8·9 / Character Mental Stability) 분량 증가하지만 4096 tokens 안정 도달 보장. PERSONA.md 본문 변경은 캐시 무효화 1회 발생 (운영 토글 `ENABLE_PROMPT_CACHING=true` 시점에서 1회 비용).

**v0.2.13 변경 사유 (Output Order 동적 이동)**:
- 사용자 (사멜) 실사용 패턴 검토 결과: image/suggestions 토글 변화 빈도가 매 턴 가능 (NSFW 진입 시 image OFF, 빠른 페이싱 시 image OFF, 추천답변 직접 타이핑 시 suggestions OFF 등). "토글 변경 빈도 낮음" 가정은 환각.
- Output Order를 동적 suffix 마지막으로 이동 → 토글 변화 시 캐시 무효화 회피 + UX 자유 보장.
- 부가 효과: 응답 직전 노출되어 LLM "방금 본 지시" 효과로 출력 형식 준수도 향상 가능.
- 정적 prefix는 [1] Persona 통합 블록만으로 4096 tokens 초과 보장 (PERSONA.md 전문이 충분히 김). `_warn_if_cache_underflow`가 매 호출 자동 점검.

자세한 호출 형태는 §7.1 "프롬프트 캐싱" 절 참조.

### 8.2 Messages (Claude의 `messages` 파라미터)

Working Context (직전 N턴 원문) + 신규 입력:

```python
messages = [
    # working_context_window=10이면 직전 10턴
    {"role": "user", "content": prev_user_input_1},
    {"role": "assistant", "content": prev_assistant_response_1},  # 메타 태그 제거 후 저장된 정제본
    {"role": "user", "content": prev_user_input_2},
    {"role": "assistant", "content": prev_assistant_response_2},
    # ...
    {"role": "user", "content": new_user_input}  # 신규
]
```

**중요 (v0.2.15)**: Working Context의 assistant 응답은 메타 태그 5종(`[CREATE_IMG]`, `[IMG]`, `[SUGGESTIONS]`, `[TIME_ADVANCE]`, `[STATE_DELTA]`) 제거된 정제본을 저장·재주입. 메타 태그 노이즈가 누적되면 모델이 흉내내며 환각 발생 가능. 특히 `[STATE_DELTA]`는 백엔드 게이지 갱신 신호 전용이라 LLM 컨텍스트로 재주입 절대 금지 (자기 추정으로 게이지를 임의 출력하는 환각 차단).

단, `[IMG]` placeholder는 본문 흐름의 일부이므로 보존 여부 추가 검증 필요. 초기 구현은 제거, MVP 운영 중 라나 톤 일관성 모니터링.

### 8.3 Gemini 변환 시 차이점

- `system` 파라미터 → Gemini의 `system_instruction`
- `messages` → `chat_session.history` (role 매핑: `assistant` → `model`)
- `temperature: 1.1` (Gemini 기본 더 높게)

---

## 9. 거부 감지 패턴

### 9.1 정규식 (MVP, ARCHITECTURE 3.3 그대로)

```python
import re

REFUSAL_PATTERNS = [
    re.compile(r"I can't (help|assist|continue|provide)", re.IGNORECASE),
    re.compile(r"I'm not able to", re.IGNORECASE),
    re.compile(r"I cannot (help|assist|continue|provide|engage)", re.IGNORECASE),
    re.compile(r"This (request|content) (goes against|violates)", re.IGNORECASE),
    re.compile(r"죄송하지만"),
    re.compile(r"도와드릴 수 없"),
]
```

### 9.2 매칭 범위
응답 첫 200자 이내에서 매칭 시 거부로 판정. 응답 중간·끝의 단순 언급(예: 캐릭터 대사 안 "I can't believe it")은 제외.

### 9.3 처리 흐름

```python
async def call_main_llm(...):
    response_text = ""
    async for chunk in claude_stream(...):
        response_text += chunk
        yield chunk  # text_chunk SSE
        if len(response_text) >= 200:
            break  # 거부 감지는 첫 200자만
    
    # 첫 200자 누적 후 거부 패턴 확인
    head = response_text[:200]
    if any(p.search(head) for p in REFUSAL_PATTERNS):
        # 거부 확정 → SSE refusal_detected 송출, 스트리밍 중단, retry
        ...
    else:
        # 정상 → 나머지 스트리밍 계속
        async for chunk in remaining_stream:
            yield chunk
```

### 9.4 retry 정책
- `config.llm.retry_on_refusal: 1` (기본)
- 첫 거부 → 동일 입력으로 1회 재시도
- 재거부 → `turn_paused` + 사용자 선택지 제시

### 9.5 확장 계획
한국어 변형 패턴은 MVP 운영 후 사용자가 직접 추가. 본 문서 9.1만 갱신하면 됨.

---

## 10. 에러 처리 정책

### 10.1 외부 서비스 다운별 폴백

| 서비스 | 다운 시 동작 | fatal? |
|---|---|---|
| Claude API | Gemini로 자동 전환? **No.** `turn_paused` + 사용자 선택 | true |
| Gemini API | 동일 (`turn_paused`) | true |
| GPT-SoVITS | `error` 이벤트 후 텍스트만 진행 (`text_only` 폴백) | false |
| ComfyUI | `error` 이벤트 후 이미지 없이 진행 (`no_image` 폴백) | false |
| Ollama | short_term 갱신 실패. 다음 씬 종료 시 재시도 | false |
| ChromaDB | Long-term 검색 결과 빈 배열로 진행 | false |

자동 LLM 전환 안 함은 ARCHITECTURE 4.6 결정(옵션 A++) 그대로.

### 10.2 Rate limit (`503`)

Claude API 한도 초과 시:
```json
{
  "error": {
    "code": "LLM_RATE_LIMITED",
    "stage": "llm_call",
    "message": "Claude API 한도 초과. 잠시 후 재시도하거나 Gemini로 전환하세요.",
    "details": {
      "provider": "claude",
      "retry_after_seconds": 60
    }
  }
}
```

UI에서 사용자에게 명시적 알림. 자동 전환 X.

### 10.3 ComfyUI 큐 적체

큐 길이가 임계(`config.image.queue_max: 3`) 초과 시:
- 현재 턴은 이미지 없이 진행
- `error` 이벤트(`code: COMFYUI_QUEUE_FULL`, `fatal: false`)
- 큐가 비워질 때까지 다음 턴들도 이미지 스킵

### 10.4 메모리 동시 편집 (`409`)

낮은 확률이지만 사용자가 메모리 편집 UI에서 작업 중 백엔드가 같은 엔트리를 자동 갱신하는 경우:

```json
{
  "error": {
    "code": "MEMORY_VERSION_CONFLICT",
    "stage": "memory_edit",
    "message": "이 메모리는 다른 곳에서 갱신되었습니다. 새로고침 후 다시 시도하세요.",
    "details": {
      "entry_id": "lt_087",
      "current_version_updated_at": "2026-05-06T15:10:00+09:00",
      "your_version_updated_at": "2026-05-06T15:08:00+09:00"
    }
  }
}
```

MVP는 단순 정책: 사용자 편집 시점에 백엔드가 자동 갱신을 1초 동안 lock. 그 안에 PATCH 도착하면 사용자 편집 우선.

### 10.5 SSE 중단

스트리밍 중 백엔드 내부 에러:
```
event: error
data: {"stage": "internal", "code": "UNCAUGHT_EXCEPTION", "message": "...", "fatal": true}

event: turn_complete
data: {"turn_id": 142, "duration_ms": 2100, "completed_at": "...", "events_emitted": {...}, "completed_with_error": true}
```

`turn_complete`도 송출하되 `completed_with_error: true`. 프론트는 부분 결과 표시 후 사용자 알림.

---

## 11. 데이터 스키마 (pydantic 모델 + SQLAlchemy ORM 매핑)

v0.2.0에서 SQLite 통합 영속화 도입에 따라 다음 두 계층을 분리:
- **pydantic 모델** (`backend/vnrps/schemas/`): API 요청·응답·SSE 페이로드 직렬화
- **SQLAlchemy ORM 모델** (`backend/vnrps/db/models.py`): SQLite 테이블 매핑

ORM 모델은 db-agent의 단독 영역. 다른 agent는 repository 메서드 시그니처만 사용 (ARCHITECTURE 6.2).

### 11.1 요청/응답 모델 (pydantic)

```python
# backend/vnrps/schemas/turn.py
from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime

class TurnOverrides(BaseModel):
    voice_mode: Optional[Literal["full", "dialogue_only"]] = None
    image_enabled: Optional[bool] = None
    suggestions_enabled: Optional[bool] = None
    active_provider: Optional[Literal["claude", "gemini"]] = None

class TurnRequest(BaseModel):
    user_input: str = Field(..., min_length=1, max_length=8000)
    overrides: Optional[TurnOverrides] = None

class RegenerateRequest(BaseModel):
    """v0.2.0 신규: /scene/turn/regenerate 요청 본문"""
    overrides: Optional[TurnOverrides] = None

class RegenerateSelectRequest(BaseModel):
    """v0.2.0 신규: /scene/turn/regenerate/select 요청 본문"""
    turn_id: int
    candidate_id: int = Field(..., ge=0)

class TurnEditRequest(BaseModel):
    """v0.2.0 신규: /turn/edit 요청 본문"""
    turn_id: int
    patch: dict  # user_input, assistant_response, day, time_of_day 부분 갱신

class TurnDeleteRequest(BaseModel):
    """v0.2.0 신규: /turn/delete 요청 본문"""
    turn_id: int
    mode: Literal["single", "cascade"]

class BranchRequest(BaseModel):
    """v0.2.0 신규: /scene/branch 요청 본문"""
    from_turn_id: int
    new_session_title: Optional[str] = None

class RegenCandidateView(BaseModel):
    """v0.2.0 신규: GET /scene/state의 candidates 항목"""
    candidate_id: int
    text: str
    image_url: Optional[str] = None
    suggestions: Optional[list[str]] = None
    created_at: datetime

class RegenState(BaseModel):
    """v0.2.0 신규: GET /scene/state의 regen_state 필드"""
    has_candidates: bool
    candidate_count: int = 0
    selected_candidate_id: Optional[int] = None
    candidates: list[RegenCandidateView] = []

class SessionMeta(BaseModel):
    """v0.2.0 신규: 세션 메타"""
    session_id: str
    story_id: str
    user_id: str
    title: str
    thumbnail_path: Optional[str] = None
    thumbnail_url: Optional[str] = None  # 응답 전용 (작품 썸네일 상속 또는 세션 지정)
    created_at: datetime
    last_played_at: datetime
    turn_count: int
    parent_session_id: Optional[str] = None
    branched_from_turn_id: Optional[int] = None

class SceneState(BaseModel):
    session_id: str
    story_id: str
    user_id: str                     # v0.2.0 추가
    current_turn_id: int
    day: int
    time_of_day: str
    last_text: str
    last_image_url: Optional[str] = None
    last_image_b64: Optional[str] = None
    active_provider: Literal["claude", "gemini"]
    voice_mode: Literal["full", "dialogue_only"]
    image_enabled: bool
    suggestions_enabled: bool
    is_turn_in_progress: bool
    session_meta: SessionMeta        # v0.2.0 추가
    regen_state: RegenState          # v0.2.0 추가
```

### 11.2 메모리 모델 (pydantic)

```python
# backend/vnrps/schemas/memory.py
from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime

MemoryTier = Literal["working", "short_term", "long_term", "relations", "goals"]

class MemoryEntry(BaseModel):
    entry_id: str
    tier: MemoryTier
    title: str
    summary: str
    day: int
    time_of_day: str
    characters: list[str]
    turn_id_range: Optional[tuple[int, int]] = None
    created_at: datetime
    updated_at: datetime
    edited_by_user: bool = False

class MemoryListRequest(BaseModel):
    tier: MemoryTier
    sort: Literal["recent", "oldest", "day_asc", "day_desc"] = "recent"
    cursor: Optional[str] = None
    limit: int = Field(20, ge=1, le=50)
    fields: Optional[list[str]] = None

class MemoryListResponse(BaseModel):
    tier: MemoryTier
    total: int
    items: list[dict]
    next_cursor: Optional[str] = None
    has_more: bool

class MemoryEditRequest(BaseModel):
    entry_id: str
    tier: MemoryTier
    patch: dict

class MemoryAddRequest(BaseModel):
    tier: MemoryTier
    entry: dict
    anchor: Optional[dict] = None

class MemoryDeleteRequest(BaseModel):
    tier: MemoryTier
    entry_ids: list[str] = Field(..., min_length=1)

class MemoryResummaryStatus(BaseModel):
    """v0.2.0 신규: 턴 수정·삭제 시 재요약 진행 상황"""
    triggered: bool
    affected_tiers: list[str] = []
    affected_entry_ids: list[str] = []
    status: Literal["not_required", "scheduled", "in_progress", "completed", "failed"]
```

### 11.3 SSE 페이로드 모델 (pydantic)

```python
# backend/vnrps/schemas/sse.py
from pydantic import BaseModel
from typing import Optional, Literal
from datetime import datetime

class TurnStartedPayload(BaseModel):
    turn_id: int
    input_received_at: datetime
    active_provider: Literal["claude", "gemini"]

class TextChunkPayload(BaseModel):
    text: str
    index: int
    is_first_visible: bool = False
    candidate_id: Optional[int] = None  # v0.2.0 추가: Regenerate 컨텍스트 식별

class AudioFragmentPayload(BaseModel):
    audio_b64: str
    index: int
    sentence: str
    format: Literal["wav"] = "wav"
    sample_rate: int = 32000
    duration_ms: int
    candidate_id: Optional[int] = None  # v0.2.0 추가

class SceneImagePayload(BaseModel):
    image_b64: str
    image_url: str
    prompt: str
    format: Literal["png"] = "png"
    width: int = 1024
    height: int = 1024
    placeholder_index: int = 0
    arrived_after_turn_complete: bool = False
    candidate_id: Optional[int] = None  # v0.2.0 추가

class RefusalDetectedPayload(BaseModel):
    retry_count: int
    detected_pattern: str
    raw_excerpt: str
    user_action_required: bool = False

class SuggestionsPayload(BaseModel):
    items: list[str]
    tones: list[str] = ["능청", "도발", "진중"]
    candidate_id: Optional[int] = None  # v0.2.0 추가

class MemoryUpdatedPayload(BaseModel):
    tier: str
    entry_id: str
    action: Literal["added", "updated", "promoted", "deleted"]
    title: str
    trigger: Literal[
        "turn_window_threshold",
        "time_advance_day",
        "slot_overflow",
        "user_edit",
        "turn_edit",
        "turn_delete",
        "gauge_changed",
    ]
    # v0.2.4 갱신: scene_end_meta_tag → turn_window_threshold / time_advance_day로 분기, periodic 폐기
    # v0.2.15 갱신: gauge_changed trigger + gauge_state 페이로드 추가 (게이지·단계 시스템)
    gauge_state: Optional[dict] = None
    # v0.2.15: trigger="gauge_changed"일 때만 동봉.
    # 형식: {affection: int, submission: int, stage: int, delta: {affection: int, submission: int}}
    # 그 외 trigger에서는 None

class TokenUsagePayload(BaseModel):
    input_tokens: int
    output_tokens: int
    model: str
    cost_usd: float
    breakdown: Optional[dict] = None
    # v0.2.12 (11단계-B): Claude 프롬프트 캐싱 적중 통계.
    # Gemini 호출 시에는 항상 0 (Gemini는 명시적 캐시 API 미지원).
    # cache_read_tokens: 캐시 적중분 (재사용된 입력 토큰, 비용 multiplier 0.10×).
    # cache_creation_tokens: 캐시 쓰기분 (첫 호출 또는 TTL 만료 후 재쓰기, multiplier 2.00×).
    # 모델별 최소 캐시 블록 크기 (v0.2.16): Opus 4.7 = 4096, Sonnet 4.5/4.6 = 1024.
    # 정적 prefix가 모델별 임계 미만이면 cache_control 마커는 silently ignored되어
    # 두 필드 모두 0으로 떨어짐.
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0

class TurnCompletePayload(BaseModel):
    turn_id: int
    duration_ms: int
    completed_at: datetime
    events_emitted: dict
    completed_with_error: bool = False

class TurnPausedPayload(BaseModel):
    turn_id: int
    reason: str
    options: list[str]
    paused_at: datetime

class ErrorPayload(BaseModel):
    stage: Literal["llm_call", "tts_call", "image_call", "memory", "internal", "validation", "branch"]
    code: str
    message: str
    fatal: bool = False
    fallback_applied: Optional[str] = None

# v0.2.0 신규: Regenerate 페이로드 2종
class RegenStartedPayload(BaseModel):
    turn_id: int
    candidate_id: int
    started_at: datetime
    active_provider: Literal["claude", "gemini"]

class RegenCompletedPayload(BaseModel):
    turn_id: int
    candidate_id: int
    completed_at: datetime
    duration_ms: int
    total_candidates: int
    events_emitted: dict

# v0.2.0 신규: Branch 페이로드 4종
class BranchStartedPayload(BaseModel):
    new_session_id: str
    from_turn_id: int
    parent_session_id: str
    started_at: datetime

class BranchProgressPayload(BaseModel):
    stage: Literal["copy_db", "copy_chroma_db", "copy_scene_cache", "register_session"]
    progress: float  # 0.0~1.0
    message: str

class BranchCompletedPayload(BaseModel):
    new_session_id: str
    parent_session_id: str
    branched_from_turn_id: int
    completed_at: datetime
    session_meta: dict  # SessionMeta dict 형태

class BranchFailedPayload(BaseModel):
    new_session_id: str
    failed_stage: str
    code: str
    message: str
    rolled_back: bool
    failed_at: datetime
```

### 11.4 설정 모델 (pydantic, v0.2.0 갱신)

`config.yaml` 1:1 매핑. ARCHITECTURE 3.8 + 본 문서 5.10.1 그대로:

```python
# backend/vnrps/schemas/settings.py
from pydantic import BaseModel
from typing import Literal

ClaudeModelId = Literal["claude-opus-4-7", "claude-sonnet-4-5", "claude-sonnet-4-6"]

class ClaudeConfig(BaseModel):
    model: ClaudeModelId = "claude-opus-4-7"
    api_key: str = ""
    temperature: float = 1.0
    max_tokens: int = 4096

class GeminiConfig(BaseModel):
    model: str = "gemini-3.1-pro-preview"
    api_key: str = ""
    temperature: float = 1.1
    safety_block_none: bool = True

class LLMConfig(BaseModel):
    active_provider: Literal["claude", "gemini"] = "claude"
    fallback_provider: Literal["claude", "gemini"] = "gemini"
    retry_on_refusal: int = 1
    claude: ClaudeConfig = ClaudeConfig()
    gemini: GeminiConfig = GeminiConfig()

class SuggestionsConfig(BaseModel):
    enabled: bool = True
    click_auto_send: bool = False

class ImageConfig(BaseModel):
    enabled: bool = True
    endpoint: str = "http://127.0.0.1:8188"
    workflow_path: str = "workflows/sdxl_anime.json"
    generation_strategy: Literal["every_turn", "scene_change_only"] = "every_turn"
    queue_max: int = 3
    prompt_node_id: str = "6"

class TTSConfig(BaseModel):
    endpoint: str = "http://127.0.0.1:9880"
    voice_mode: Literal["full", "dialogue_only"] = "dialogue_only"
    text_split_method: str = "cut1"
    streaming_mode: int = 1

# v0.2.0 신규: SQLite 설정
class DBConfig(BaseModel):
    sqlite_path_template: str = "stories/{story}/users/{user}/sessions/{session}/session.db"
    pragma_journal_mode: Literal["WAL", "DELETE", "TRUNCATE", "PERSIST", "MEMORY"] = "WAL"
    pragma_synchronous: Literal["OFF", "NORMAL", "FULL", "EXTRA"] = "NORMAL"

# v0.2.0 신규: Regenerate 설정
class RegenerateConfig(BaseModel):
    max_candidates: int = 0  # 0 = 무제한
    cleanup_on_next_turn: bool = True
    preserve_audio: bool = False

# v0.2.0 신규: Branch 설정
class BranchConfig(BaseModel):
    copy_chroma_db: bool = True
    copy_scene_cache: bool = True

# v0.2.0 신규: User 설정
class UserConfig(BaseModel):
    active: str = "local"

class DebugConfig(BaseModel):
    """v0.2.4 명시화: UI_SPEC §6.10 SettingsPanel + §6.11 DebugConsole 정합"""
    enabled: bool = False                # 디버그 콘솔 활성. 하위 토글의 마스터 스위치
    log_prompts: bool = False            # DebugConsole Prompts 탭 활성 (시스템 프롬프트 노출). enabled=true 종속
    log_token_usage: bool = False        # token_usage SSE 송출. enabled=true 종속
    expose_max_tokens: bool = False      # 시스템 프롬프트 토큰 카운트를 UI에 노출

# (MemoryConfig, StoryConfig, SessionConfig, NSFWConfig 동일 패턴)

class AppSettings(BaseModel):
    llm: LLMConfig
    memory: "MemoryConfig"
    db: DBConfig                     # v0.2.0 추가
    tts: TTSConfig
    image: ImageConfig
    suggestions: SuggestionsConfig
    regenerate: RegenerateConfig     # v0.2.0 추가
    branch: BranchConfig             # v0.2.0 추가
    debug: "DebugConfig"
    story: "StoryConfig"
    user: UserConfig                 # v0.2.0 추가
    session: "SessionConfig"
    nsfw: "NSFWConfig"
```

### 11.5 SQLAlchemy ORM 모델 (v0.2.0 신규)

`backend/vnrps/db/models.py`. SQLite 테이블 매핑. db-agent 단독 영역.

```python
# backend/vnrps/db/models.py
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Boolean, 
    ForeignKey, Index, UniqueConstraint
)
from sqlalchemy.orm import DeclarativeBase, relationship
from datetime import datetime

class Base(DeclarativeBase):
    pass

class Turn(Base):
    """턴 원문 + 메타. 4계층 메모리의 base layer + working_context 슬라이스 소스"""
    __tablename__ = "turns"

    turn_id = Column(Integer, primary_key=True)
    session_id = Column(String, nullable=False, index=True)
    user_input = Column(Text, nullable=False)
    assistant_response = Column(Text, nullable=False)  # 메타 태그 제거 정제본
    assistant_response_raw = Column(Text, nullable=True)  # 원본 (디버그용)
    day = Column(Integer, nullable=False)
    time_of_day = Column(String, nullable=False)
    active_provider = Column(String, nullable=False)  # "claude" | "gemini"
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    edited_by_user = Column(Boolean, default=False, nullable=False)
    edited_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_turns_session_turn", "session_id", "turn_id"),
    )

class ShortTermMemory(Base):
    """직전 씬 단위 요약 슬롯"""
    __tablename__ = "short_term_memory"

    entry_id = Column(String, primary_key=True)  # st_NNN
    session_id = Column(String, nullable=False, index=True)
    title = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    day = Column(Integer, nullable=False)
    time_of_day = Column(String, nullable=False)
    characters = Column(Text, nullable=False)  # JSON-encoded list
    turn_id_start = Column(Integer, nullable=False)
    turn_id_end = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    edited_by_user = Column(Boolean, default=False)

class LongTermMemory(Base):
    """장기 사건사 메타. 벡터는 ChromaDB가 entry_id로 매칭"""
    __tablename__ = "long_term_memory"

    entry_id = Column(String, primary_key=True)  # lt_NNN
    session_id = Column(String, nullable=False, index=True)
    title = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    day = Column(Integer, nullable=False)
    time_of_day = Column(String, nullable=False)
    characters = Column(Text, nullable=False)
    turn_id_start = Column(Integer, nullable=False)
    turn_id_end = Column(Integer, nullable=False)
    promoted_from = Column(String, nullable=True)  # 원래 short_term entry_id (turn_window 승격 시)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    edited_by_user = Column(Boolean, default=False)
```

**`summary` JSON 필드 구조 (v0.2.4 명시화, ARCHITECTURE §3.4.1 정합)**

`summary` 컬럼은 `Text` 타입이지만 내용은 JSON 직렬화 텍스트. 다음 구조:

```json
{
  "title": "Day N. a-b턴",
  "summary": "...",
  "characters": ["..."],
  "slot_type": "turn_window" | "daily_summary",
  "day": 2,
  "time_of_day": "오후",
  "turn_id_range": [a, b]
}
```

`slot_type` 키 정책:
- `"turn_window"` — 5턴 임계 트리거로 생성. `short_term_memory` 테이블에만 INSERT
- `"daily_summary"` — `[TIME_ADVANCE: day]` 트리거로 생성. **`long_term_memory` 테이블에 직접 INSERT** (short_term 경유 X)

스키마 변경 없음. 컬럼 추가 없음. JSON 필드 인터프리테이션만 분기 (Forbidden 5 회피).

```python
class Relation(Base):
    """캐릭터 관계 카드"""
    __tablename__ = "relations"

    entry_id = Column(String, primary_key=True)  # rel_lana_seungjun
    session_id = Column(String, nullable=False, index=True)
    character = Column(String, nullable=False)
    relationship_type = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    edited_by_user = Column(Boolean, default=False)

class Goal(Base):
    """캐릭터 목표 카드"""
    __tablename__ = "goals"

    entry_id = Column(String, primary_key=True)  # goal_NNN
    session_id = Column(String, nullable=False, index=True)
    character = Column(String, nullable=False)
    goal = Column(Text, nullable=False)
    status = Column(String, nullable=False)  # "active" | "achieved" | "abandoned"
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    edited_by_user = Column(Boolean, default=False)

class Session(Base):
    """세션 메타. 각 세션의 session.db 내부에 자기 자신 row를 보유 (단일 row)"""
    __tablename__ = "sessions"

    session_id = Column(String, primary_key=True)
    story_id = Column(String, nullable=False)
    user_id = Column(String, nullable=False)
    title = Column(String, nullable=False)
    thumbnail_path = Column(String, nullable=True)  # None이면 작품 썸네일 상속
    created_at = Column(DateTime, default=datetime.utcnow)
    last_played_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    turn_count = Column(Integer, default=0)
    parent_session_id = Column(String, nullable=True)
    branched_from_turn_id = Column(Integer, nullable=True)

class RegenCandidate(Base):
    """답변 비교 후보 풀. 휘발성. 다음 턴 진입 시 cleanup"""
    __tablename__ = "regen_candidates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    turn_id = Column(Integer, nullable=False, index=True)
    candidate_id = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)  # 정제본
    text_raw = Column(Text, nullable=True)  # 원본 (메타 태그 포함)
    suggestions_json = Column(Text, nullable=True)  # JSON-encoded list[str]
    image_path = Column(String, nullable=True)  # scene_cache 상대 경로
    selected = Column(Boolean, default=False)  # 사용자가 마지막으로 선택한 후보
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("turn_id", "candidate_id", name="uq_regen_turn_candidate"),
    )

class TokenUsageLog(Base):
    """debug 모드 토큰 사용 로그"""
    __tablename__ = "token_usage_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    turn_id = Column(Integer, nullable=False, index=True)
    candidate_id = Column(Integer, nullable=True)  # Regenerate면 채움
    model = Column(String, nullable=False)
    input_tokens = Column(Integer, nullable=False)
    output_tokens = Column(Integer, nullable=False)
    cost_usd = Column(String, nullable=False)  # decimal str
    breakdown_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
```

### 11.6 Repository 인터페이스 (v0.2.0 신규)

`backend/vnrps/db/repositories/`. 각 테이블별 CRUD 분리. backend-agent·memory-agent는 이 인터페이스만 사용 (ORM 모델 직접 조작 금지).

```python
# backend/vnrps/db/repositories/turns_repo.py (시그니처만)
from typing import Optional
from datetime import datetime

class TurnsRepository:
    async def add(self, session_id: str, user_input: str, assistant_response: str,
                  assistant_response_raw: str, day: int, time_of_day: str,
                  active_provider: str) -> int: ...
    
    async def get(self, session_id: str, turn_id: int) -> Optional[dict]: ...
    
    async def get_working_context(self, session_id: str, n: int) -> list[dict]:
        """직전 N턴 슬라이스. ORDER BY turn_id DESC LIMIT N → 역순 반환"""
        ...
    
    async def get_current_turn_id(self, session_id: str) -> int: ...
    
    async def update(self, session_id: str, turn_id: int, 
                     patch: dict) -> dict:
        """edited_by_user=True 자동 마킹"""
        ...
    
    async def delete_single(self, session_id: str, turn_id: int) -> dict: ...
    
    async def delete_cascade(self, session_id: str, from_turn_id: int) -> list[int]:
        """from_turn_id 이상 모두 삭제. 삭제된 turn_id 리스트 반환"""
        ...
    
    async def copy_until(self, source_session_id: str, target_session_id: str,
                         until_turn_id: int) -> int:
        """분기용 (동일 DB 내). 부모 → 새 세션으로 turn_id <= until 모두 INSERT"""
        ...

    async def copy_across_db(self, target_session: "AsyncSession",
                             source_session_id: str, target_session_id: str,
                             until_turn_id: int) -> int:
        """v0.2.3 신규: 크로스-DB 복사 (부모 SQLite 파일 → 새 SQLite 파일).
        분기(branch) 시 사용. target_session.commit()은 호출자 책임. 반환: 복사된 turn 수.
        backend-agent / memory-agent는 본 인터페이스만 사용 (CLAUDE.md Forbidden 5)."""
        ...


# backend/vnrps/db/repositories/memory_repo.py (시그니처만, v0.2.3 신규)
class MemoryRepository:
    async def list_entries(self, session_id: str, tier: str,
                           sort: str, limit: int) -> list[dict]: ...

    async def get_detail(self, session_id: str, tier: str,
                         entry_id: str) -> Optional[dict]: ...

    async def edit(self, session_id: str, tier: str,
                   entry_id: str, patch: dict) -> dict: ...

    async def add(self, session_id: str, tier: str,
                  entry: dict) -> str:
        """반환: entry_id"""
        ...

    async def delete_entries(self, session_id: str, tier: str,
                             entry_ids: list[str]) -> int:
        """반환: 삭제된 행 수"""
        ...

    # v0.2.14 정정: copy_all 제거. 9-A 패치에서 copy_across_db가 4계층 일괄 책임 이관받음.
    # 동일 DB 내 단일 tier 복사 보조는 별도 메서드로 분리하지 않음 (사용처 0건).

    async def copy_across_db(self, target_session: "AsyncSession",
                             source_session_id: str,
                             target_session_id: str) -> dict[str, int]:
        """v0.2.3 신규: 크로스-DB 복사 (부모 SQLite 파일 → 새 SQLite 파일).
        분기(branch) 시 사용. short_term / long_term / relations / goals 4계층 전체.
        target_session.commit()은 호출자 책임.
        반환: {short_term: N, long_term: N, relations: N, goals: N}."""
        ...

    # v0.2.15 신규: 게이지 상태 헬퍼 (Relations.summary JSON 안에 gauge_state 페이로드 박는 11-B 패턴).
    # SQLite 스키마 변경 X — 기존 `relations.summary` Text 컬럼에 JSON 저장 (Forbidden 5 회피).
    async def get_gauge_state(self, session_id: str, character: str) -> Optional[dict]:
        """반환 형식:
        {
            "type": "gauge_state",
            "character": "<character>",
            "affection": int,   # 0~100
            "submission": int,  # 0~100
            "stage": int,       # 0~5 (stages.yaml submission_threshold 기반 계산)
        }
        entry_id 규칙: `rel_gauge_<character>` (예: `rel_gauge_lana`).
        스토리 로드 시 stages.yaml의 initial 값으로 시드 INSERT.
        """
        ...

    async def update_gauge_state(self, session_id: str, character: str,
                                 delta_affection: int = 0,
                                 delta_submission: int = 0,
                                 stage_threshold_table: Optional[list[dict]] = None) -> dict:
        """[STATE_DELTA] 메타 태그 파싱 결과로 호출. 변동량 적용 + 단계 재계산.
        affection은 0~100 clamp, submission은 0~100 clamp (일방향 상승이지만 사용자 편집 가능성 대비 clamp 유지).
        stage_threshold_table: stages.yaml 단계 임계값 (없으면 단계 갱신 생략).
        반환: 갱신된 gauge_state 페이로드 + previous {affection, submission, stage}."""
        ...


# backend/vnrps/db/repositories/regen_repo.py (시그니처만)
class RegenRepository:
    async def add_candidate(self, turn_id: int, text: str, text_raw: str,
                            suggestions: Optional[list[str]],
                            image_path: Optional[str]) -> int:
        """candidate_id 자동 부여 (해당 turn_id 내 max+1). 반환은 candidate_id"""
        ...
    
    async def get_candidates(self, turn_id: int) -> list[dict]: ...
    
    async def select(self, turn_id: int, candidate_id: int) -> None:
        """다른 후보 selected=False, 대상은 selected=True"""
        ...
    
    async def cleanup_after_turn_advance(self, turn_id: int) -> dict:
        """다음 턴 진입 시 호출. 선택본만 turns 테이블에 정착, 나머지 DELETE.
        반환: {selected_text, deleted_count, deleted_image_paths}"""
        ...
    
    async def has_active_candidates(self, turn_id: int) -> bool: ...


class TokenUsageRepository:
    async def add(self, turn_id: int, model: str, input_tokens: int,
                  output_tokens: int, cost_usd: str,
                  candidate_id: Optional[int] = None,
                  cache_read_tokens: int = 0,
                  cache_creation_tokens: int = 0) -> int:
        """debug 모드 토큰 사용 로그 1건 INSERT (반환 row id). v0.2.17 신규 —
        §11.5 ORM은 정의돼 있었으나 영속화 호출이 미구현이던 갭 정합화 (QA phase1 사전검증 검출).
        cache_read_tokens / cache_creation_tokens는 token_usage_log에 직접 컬럼이 없어
        breakdown_json에 JSON 직렬화 저장 (SSE token_usage §6.3.8 키명과 동일). Forbidden 5 회피(스키마 불변)."""
        ...

    async def list_by_turn(self, turn_id: int) -> list[dict]:
        """turn_id별 토큰 로그 조회. breakdown_json 역직렬화해 캐시 토큰을 평면 키로 노출."""
        ...
```

### 11.7 SQLite 마이그레이션 (v0.2.0 신규)

신규 세션 진입 시 백엔드가 자동으로 `session.db` 생성 + 마이그레이션 적용. MVP는 단순 `Base.metadata.create_all(engine)` 패턴. Should-Have 단계에서 Alembic 도입 가능.

스키마 버전 관리는 `schema_version` 단일 row 테이블로 추적:

```python
class SchemaVersion(Base):
    __tablename__ = "schema_version"
    id = Column(Integer, primary_key=True, default=1)  # 단일 row 강제
    version = Column(String, nullable=False)  # "0.2.0"
    applied_at = Column(DateTime, default=datetime.utcnow)
```

---

## 부록 A. 엔트리 ID 명명 규칙

| 계층 | prefix | 예 |
|---|---|---|
| short_term | `st_` | `st_007` |
| long_term | `lt_` | `lt_087` |
| relations | `rel_` | `rel_lana_seungjun` |
| relations (게이지, v0.2.15) | `rel_gauge_` | `rel_gauge_lana` |
| goals | `goal_` | `goal_001` |

`st_`, `lt_`, `goal_`은 zero-padded 3자리 시퀀스. `rel_`은 캐릭터 쌍 기반 명명.

`rel_gauge_<character>` 변종 (v0.2.15 신규)은 §3.4.2 게이지·단계 시스템 영속화 전용. `relationship_type="gauge_state"` + `summary` 컬럼에 `{affection, submission, stage, last_updated_turn}` JSON 직렬화. SQLite 스키마 변경 없이 기존 `relations` 테이블 재사용 (11-B 패턴, Forbidden 5 회피). 상세는 §11.6 `MemoryRepository.get_gauge_state` / `update_gauge_state` 참조.

`working_context`는 ID 없음 (turn_id 그대로 사용).

---

## 부록 B. SSE 이벤트 한 턴 표준 시퀀스 (참고)

정상 케이스 (image_enabled=true, suggestions_enabled=true, voice_mode=dialogue_only):

```
1. turn_started
2. text_chunk × N (메타 태그 제거 후)
3. (병렬) audio_fragment × M
4. (병렬) scene_image × K (한 턴 다중 이미지 시 K>=2)
5. suggestions
6. memory_updated × 0~여러 회
7. token_usage (debug 모드만)
8. turn_complete
```

거부 케이스:

```
1. turn_started
2. refusal_detected (retry_count: 0)
3. (백엔드 자동 retry)
4. refusal_detected (retry_count: 1, user_action_required: true)
5. turn_paused
```

TTS 다운 케이스:

```
1. turn_started
2. text_chunk × N
3. error (stage: tts_call, fatal: false, fallback_applied: text_only)
4. scene_image × K
5. suggestions
6. turn_complete
```

Regenerate 케이스 (v0.2.0 신규):

```
1. regen_started (candidate_id: 1)
2. text_chunk × N (candidate_id: 1)
3. (병렬) audio_fragment × M (candidate_id: 1)
4. (병렬) scene_image × K (candidate_id: 1)
5. suggestions (candidate_id: 1)
6. (memory_updated 없음 — 후보 정착 전)
7. token_usage (debug 모드만, candidate_id: 1)
8. regen_completed (total_candidates: 2)
```

Branch 정상 케이스 (v0.2.0 신규):

```
1. branch_started (new_session_id: ..., from_turn_id: 42)
2. branch_progress (stage: copy_db, progress: 0.25)
3. branch_progress (stage: copy_chroma_db, progress: 0.55)
4. branch_progress (stage: copy_scene_cache, progress: 0.80)
5. branch_progress (stage: register_session, progress: 0.95)
6. branch_completed
```

Branch 실패 케이스 (v0.2.0 신규):

```
1. branch_started
2. branch_progress (stage: copy_db, progress: 0.30)
3. branch_progress (stage: copy_chroma_db, progress: 0.55)
4. error (stage: branch, code: DISK_FULL, fatal: true)
5. branch_failed (rolled_back: true)
```

---

## 부록 C. 변경 이력

| 날짜         | 버전    | 변경 사항 |
|------------|-------|---|
| 2026-05-06 | 0.1.0 | 최초 작성. ARCHITECTURE v0.2.1 + 세션 합의 17개 결정 사항 반영. 이미지 매 턴 생성, 추천답변 9번째 SSE 이벤트, session_id 폴더 미리 반영 등 |
| 2026-05-14 | 0.2.0 | **ARCHITECTURE v0.2.3 패치 반영**.<br>**신규 엔드포인트 10개**:<br>- `POST /scene/turn/regenerate` (SSE) — 답변 비교 후보 생성<br>- `POST /scene/turn/regenerate/select` — 후보 선택<br>- `POST /turn/edit` — 턴 수정 + 영향받은 요약 재생성 트리거<br>- `POST /turn/delete` — 턴 삭제 (single / cascade)<br>- `POST /scene/branch` (SSE) — 분기 세션 생성<br>- `GET /sessions` — 세션 목록<br>- `POST /sessions` — 신규 세션<br>- `PATCH /sessions/{id}` — 세션 메타 갱신<br>- `DELETE /sessions/{id}` — 세션 삭제<br>- `GET /stories` — 작품 목록<br>**신규 SSE 이벤트 7종**:<br>- `regen_started`, `regen_completed` (Regenerate)<br>- `branch_started`, `branch_progress`, `branch_completed`, `branch_failed` (Branch)<br>- 기존 페이로드 4종에 `candidate_id` 필드 추가 (text_chunk, audio_fragment, scene_image, suggestions)<br>**공통 헤더 변경**:<br>- `X-User-Id` 헤더 추가 (MVP 미전송 시 `"local"`)<br>- `X-Session-Id` 정책 갱신 (default + 분기 시 UUID v4 활성)<br>**세션 모델 갱신** (§4):<br>- 폴더 구조 `stories/{story}/users/{user}/sessions/{session}/` 반영<br>- 세션 메타 스키마 정의 (parent_session_id, branched_from_turn_id 포함)<br>**`/scene/state` 응답 확장**:<br>- `session_meta` 필드 추가<br>- `regen_state` 필드 추가 (강제 새로고침 후 후보 풀 복원)<br>- `user_id` 필드 추가<br>**§5.1.6 다음 턴 진입 시 Regenerate cleanup 명시**<br>**§11 데이터 스키마 대폭 확장**:<br>- pydantic 모델 6개 추가 (RegenerateRequest, RegenerateSelectRequest, TurnEditRequest, TurnDeleteRequest, BranchRequest, SessionMeta 등)<br>- SSE 페이로드 6개 추가 (RegenStartedPayload, RegenCompletedPayload, BranchStartedPayload, BranchProgressPayload, BranchCompletedPayload, BranchFailedPayload)<br>- **§11.5 SQLAlchemy ORM 모델 신규** (Turn, ShortTermMemory, LongTermMemory, Relation, Goal, Session, RegenCandidate, TokenUsageLog 8종)<br>- **§11.6 Repository 인터페이스 신규** (turns_repo, regen_repo 시그니처)<br>- **§11.7 SQLite 마이그레이션** (schema_version 추적)<br>- 설정 모델에 DBConfig, RegenerateConfig, BranchConfig, UserConfig 추가<br>**부록 B SSE 시퀀스에 Regenerate·Branch 케이스 5종 추가**<br>**참조 ARCHITECTURE 버전**: v0.2.1 → v0.2.3 |
| 2026-05-18 | 0.2.1 | §6.2 헤더의 "Regenerate 3종" 표기를 "Regenerate 2종(재사용 4종 별도)"으로 보정. API_SPEC §8.1 L2106 첫줄 "다음 8개 섹션을 순서대로 연결한 단일 문자열" -> 9개로 보정.
| 2026-05-20 | 0.2.2 | §6.2 헤더의 보조 2종을 3종으로 수정.
| 2026-05-22 | 0.2.3 | **§11.6 Repository 인터페이스 정합화** (9단계-A compliance-agent 사용자 결정 항목 → 옵션 A 채택):<br>**TurnsRepository에 `copy_across_db` 시그니처 추가**:<br>- 크로스-DB 복사 (부모 SQLite → 새 SQLite, 분기용)<br>- target_session.commit()은 호출자 책임<br>- 기존 `copy_until`은 동일 DB 내 복사로 주석 명확화<br>**MemoryRepository 전체 시그니처 신규 추가**:<br>- 기존 미명세 영역. 실구현(`backend/vnrps/db/repositories/memory_repo.py`) 정합화<br>- public 메서드 7종: `list_entries`, `get_detail`, `edit`, `add`, `delete_entries`, `copy_all`, `copy_across_db`<br>- `copy_across_db`는 short_term / long_term / relations / goals 4계층 전체 크로스-DB 복사<br>**배경**: 9단계-A Branch 엔드포인트 구현 중 backend-agent가 `_session` 직접 접근으로 우회 → CLAUDE.md Forbidden 5 경계 위반 가능성 → db-agent에게 `copy_across_db` 인터페이스 추가 디스패치 → backend-agent 리팩토링 → 본 SoT 정합화 패치<br>**비기능 패치**: 본문 결정·구조 변경 없음. Repository 시그니처 정합화만
| 2026-05-22 | 0.2.4 | **ARCHITECTURE v0.2.10 Gemma 트리거 명세화 동기 반영**:<br>**§5.8.2 `scope` enum 갱신**:<br>- 구 `"single_turn"` 폐기 → `"scene"` 통일 (씬 종료 시 자동 복귀, ARCHITECTURE §3.4.1 정의 정합)<br>- 5턴 임계 또는 `[TIME_ADVANCE: day]` 중 먼저 발생 시점에 원래 provider 복귀<br>**§6.3.7 `memory_updated` trigger enum 재정의**:<br>- 구 `"scene_end_meta_tag"` 폐기 → `"turn_window_threshold"` (5턴 임계) / `"time_advance_day"` (\[TIME_ADVANCE: day\] 감지)로 분기<br>- 구 `"periodic"` 폐기 (5턴 임계가 의미 포괄)<br>- 9-A 추가 `"turn_edit"` / `"turn_delete"` 유지<br>- `§11.3 MemoryUpdatedPayload` Literal 동기 갱신<br>**§7.5 Ollama 호출 시점 명세화**:<br>- "씬 종료 메타 태그" 표현 폐기 → 트리거 2종(5턴 임계 OR `[TIME_ADVANCE: day]`) 분기 명시<br>- 비동기 호출, 사용자 체감 0 유지<br>**§11.5 ORM 모델 `summary` JSON 필드 구조 명시**:<br>- `Text` 컬럼 내부에 `slot_type: "turn_window" \| "daily_summary"` 등 JSON 구조 박음<br>- 스키마 변경 0건 (Forbidden 5 회피)<br>**§11.4 DebugConfig 명시 정의**:<br>- 기존 "(동일 패턴)" 주석으로 처리되던 부분에 4 필드 명시: `enabled`, `log_prompts`, `log_token_usage`, `expose_max_tokens` (UI_SPEC §6.10 SettingsPanel + §6.11 DebugConsole 정합)<br>**참조 ARCHITECTURE 버전**: v0.2.3 → v0.2.10<br>**비기능 패치**: 본문 결정 추가(트리거·scope·메타태그 결박은 ARCHITECTURE에서, 본 문서는 API 표면 정합). 백엔드/프론트엔드 코드 정합은 다음 단계에서 후속 작업 필요(`schemas/sse.py`, `useSceneStream.ts`의 trigger Literal 동기) |
| 2026-05-23 | 0.2.12 | **11단계-B Claude Adapter 프롬프트 캐싱 적용**:<br>**§7.1 Claude Opus API**:<br>- `system` 파라미터가 단일 문자열 외에 content block 배열도 수용함을 명시<br>- 정적 prefix 마지막 블록에 `cache_control: {"type":"ephemeral","ttl":"1h"}` 부착 (1시간 TTL 캐시)<br>- Opus 4.7 최소 캐시 블록 크기 4096 tokens, 미만이면 silently ignored<br>- 비용 multiplier: cache write 2.00×, cache read 0.10×<br>- 캐시 무효화 케이스 4종 명시 (PERSONA.md 본문 수정, 정적 prefix 구성·순서 변경, 1시간 자리 비움)<br>**§8.1 시스템 프롬프트 조립 — 캐시 단위 분류 표 추가**:<br>- 정적 prefix: [1] NSFW + Hard Limits, [2] Persona + 출력 규칙, [3] Output Order<br>- 동적 suffix: [4] Relations/Goals, [5] Worldbuilding\*, [6] Long-term, [7] Short-term, [8] User Note, [9] Time Meta<br>- [5] Worldbuilding은 정적이지만 SoT 순서 위배 회피 위해 동적 suffix에 배치 (Phase 2 재검토 가능)<br>**§6.3.8 token_usage 페이로드 + §11.3 TokenUsagePayload pydantic**:<br>- `cache_read_tokens: int = 0` 신규 (캐시 적중분, multiplier 0.10×)<br>- `cache_creation_tokens: int = 0` 신규 (캐시 쓰기분, multiplier 2.00×)<br>- 기존 `breakdown` 필드 유지 (Forbidden 9 회피 — SSE 17종 외 신규 이벤트 추가 없음, 기존 페이로드 확장만)<br>- Gemini 호출 시 두 필드 모두 0 (Gemini는 명시적 캐시 API 미지원)<br>- §5.1.3 token_usage 예제 갱신<br>**비기능 패치**: SSE 이벤트·엔드포인트·DB 스키마·메타 태그 신설 없음. 기존 페이로드 옵션 필드 2종 추가만. 코드 영역(`backend/vnrps/llm/claude_adapter.py`, `main_adapter.py`, `orchestrator.py`, `schemas/sse.py`) 동시 갱신. |
| 2026-05-23 | 0.2.13 | **Output Order 동적 suffix 이동** (11-B 후속, 사용자 결정 옵션 B):<br>**§7.1 캐시 무효화 케이스 정리**:<br>- 구 4종 → 3종으로 축소 (PERSONA.md 본문 수정 / 정적 prefix 구성 변경 / 1시간 자리 비움)<br>- "image/suggestions 토글 변화" 케이스는 Output Order 동적 이동으로 해소<br>**§8.1 캐시 단위 분류 표 갱신**:<br>- 정적 prefix: [1] Persona 통합 블록만 (NSFW + Hard Limits + 라나 페르소나 + 메타 태그 가이드)<br>- 동적 suffix: [4] Relations/Goals → [5] Worldbuilding → [6] Long-term → [7] Short-term → [8] User Note → [9] Time Meta → **[10] Output Order** (응답 직전)<br>**§7.1 호출 예제 갱신**: system 배열에서 Output Order를 마지막으로 이동, cache_control 마커는 [1] Persona에 부착<br>**변경 사유**: 사용자 실사용 패턴 — image/suggestions 토글 변화 빈도가 매 턴 가능 (NSFW 진입 시 image OFF, 빠른 페이싱 시 image OFF, 추천답변 직접 타이핑 시 suggestions OFF 등). 토글 변화 시 캐시 무효화 회피 + UX 자유 보장.<br>**부가 효과**: LLM "방금 본 지시" 효과로 출력 형식 준수도 향상 가능 (Output Order가 응답 직전 노출).<br>**비기능 패치**: 코드 영역(`orchestrator.py` build_static/build_dynamic 시그니처 + Output Order 이동, `regen/manager.py` 호출부 동기, `claude_adapter.py` docstring 무효화 케이스 정리) 동시 갱신. 정적 prefix [1] Persona 통합 블록만으로 4096 tokens 초과 보장 (PERSONA.md 전문). |
| 2026-06-03 | 0.2.14 | **QA 3차 라운드 정합화** (compliance-agent 자동 수정 2건 + 사용자 결정 1건):<br>**§5.11.4 + §7.4 캐시 경로 표기 오기 정정** (자동 수정):<br>- 구 `scene_cache/{session_id}/{turn_id}.png` → 신 `scene_cache/{turn_id}.png` (상위 경로 `…/sessions/{session_id}/`에 이미 session_id 포함 — 중첩 오기)<br>- ARCHITECTURE §5.1 폴더 트리 + API_SPEC §5.10.1·§5.18.5 표기와 정합<br>- §5.11.4에 regen 후보 경로(`scene_cache/{turn_id}_regen_{candidate_id}.png`) 추가 명시 (휘발성, 다음 턴 진입 시 폐기)<br>**§7.1 ENABLE_PROMPT_CACHING 운영 토글 명세 추가** (사용자 결정 옵션 A):<br>- `claude_adapter.py`의 모듈 상수 `ENABLE_PROMPT_CACHING`로 캐싱 활성/비활성 전환 가능<br>- Phase 1~2 기본값 `False` (정적 prefix 토큰 안정화 전 비용 부담 회피)<br>- `False`일 때 `attach_cache_control_to_last`는 마커 미부착·`_warn_if_cache_underflow` 미호출 — 일반 호출과 동일 비용<br>- 11-B 결정(캐싱 활성)을 Phase 1~2 한정 비활성으로 운영 토글화. 정적 prefix 4096 tokens 안정 도달 후 복귀<br>**비기능 패치**: 코드 영역 (`backend/vnrps/llm/claude_adapter.py` flag 도입, `orchestrator.py` 이미지 디스크 저장 + persona 로드 로그, `api/scene.py` GET /scene/image 라우터 신설, `memory/summary.py` Ollama `think` 필드 제거, `frontend/src/hooks/useAudioQueue.ts` Promise chain 직렬화, `frontend/src/routes/play.$id.tsx` 듣기 버튼 토글) 동시 갱신.<br>**참조 UI_SPEC 버전**: v0.1.3 → v0.1.4 (§6.5 AudioQueue 듣기/중지 토글 명세 갱신) |
| 2026-06-17 | 0.2.16 | **QA phase1 03/04 회차 정합화** (3건):<br>**§5.16.3/.4 `POST /turn/delete` — scene_cache `.wav` 정리 추가**:<br>- 구현은 png(+regen png)만 삭제하고 TTS 합본 `{turn_id}.wav`가 잔존하던 누락 보완 (single·cascade 양쪽)<br>- 응답에 `cleaned_audio: int = 0` 필드 신규 (삭제된 wav 수). `TurnDeleteResponse` 동기 (`schemas/turn.py`)<br>- single/cascade 예제 JSON 갱신<br>**코드 회귀 수정 (SoT 표면 변화 없음, 동기 기록용)**:<br>- `regen/manager.py` `_build_messages_exclude_last_assistant` — turn0 빈 `user_input`을 `orchestrator._build_messages`와 동일 placeholder(`"(대화 시작)"`)로 대체. Anthropic Messages API 빈 content 400(INTERNAL_ERROR) 회귀 해소 (QA 5차 fix가 orchestrator에만 적용되고 regen에 누락된 회귀)<br>- `api/scene.py` regen `except`에 `logger.exception` 추가 (메인 턴 핸들러와 정합 — traceback 가시성)<br>- `memory/summary.py` Ollama `/api/chat` 2곳에 `options.num_gpu:0` 주입 — CLAUDE.md §11.4(Gemma CPU, GPU는 SDXL 전용) 코드 레벨 강제. 5종 동시 기동 시 SDXL과 GPU 경합으로 요약 타임아웃되던 환경 충돌 해소<br>**비기능 패치**: SSE 이벤트·엔드포인트·DB 스키마·메타 태그 신설 없음. 응답 필드 1종(`cleaned_audio`) 추가만 (Forbidden 무관 — 신규 이벤트/테이블 아님). |
| 2026-06-18 | 0.2.17 | **token_usage_log 영속화 갭 정합화** (QA phase1 05~11 사전검증 검출, 사용자 (b) 갭 판단):<br>**배경**: `token_usage_log` 테이블이 §11.5 ORM에 정의돼 있었으나 backend 코드 어디에서도 INSERT하지 않던 미구현 갭. 토큰 사용량이 debug 모드 SSE `token_usage`로만 전달되고 DB에 영속화되지 않음.<br>**§11.6 `TokenUsageRepository` 신설**:<br>- `add(turn_id, model, input_tokens, output_tokens, cost_usd: str, candidate_id=None, cache_read_tokens=0, cache_creation_tokens=0) -> int`<br>- `list_by_turn(turn_id) -> list[dict]`<br>- 캐시 토큰(`cache_read_tokens`/`cache_creation_tokens`)은 직접 컬럼 부재로 `breakdown_json`에 JSON 직렬화 저장 (SSE §6.3.8 키명 동일). 스키마 변경 0건(Forbidden 5 회피)<br>**코드 배선 (SoT 표면 변화 없음, 동기 기록용)**:<br>- `db/repositories/token_usage_repo.py` 신규 + `repositories/__init__.py` export<br>- `orchestrator.py` step 13 (debug 게이트) — SSE emit과 동일 값으로 `TokenUsageRepository.add(...)` 호출 추가. `candidate_id=None`(메인 턴), `cost_usd="0.0"`<br>- `api/scene.py` `_run_turn` — 단일 `db` AsyncSession 공유로 repo 주입 + 기존 commit이 영속화<br>- regen 경로는 token_usage SSE 자체를 송출하지 않아 본 패치 1차에서 미추가 → 아래 후속 패치로 처리<br>**regen 경로 후속 (동일 v0.2.17, 사용자 추가 지시)**:<br>- §6 Regenerate SSE 시퀀스가 "`token_usage`는 debug 모드 시 발화"로 명시하나 `regen/manager.py`에 emit 코드가 부재하던 갭 해소<br>- `regen/manager.py` step 12.5 (regen_candidates INSERT 직후, regen_completed 직전): debug 게이트 안에서 `emit_token_usage` + `TokenUsageRepository.add(candidate_id=<후보 id>)` 추가<br>- token_usage SSE는 기존 17종 이벤트, `TokenUsagePayload`에 candidate_id 미추가 (v0.2.0 변경이력의 candidate_id 부여 4종 페이로드 정합) — 후보 식별은 DB `token_usage_log.candidate_id` 컬럼으로 추적<br>- `api/scene.py` `_run_regen`: 단일 db AsyncSession 공유로 `RegenManager`에 repo 주입<br>**비기능 패치**: SSE 이벤트·엔드포인트·DB 스키마·메타 태그·페이로드 필드 신설 없음. 기존 테이블에 INSERT 경로 + 기존 이벤트 발화만 추가 (Forbidden 무관). |
| 2026-06-20 | 0.2.18 | **`debug_capture` 신규 SSE 이벤트 추가 (SSE 17→18종, Forbidden 9 정식 패치)**:<br>**배경**: DebugConsole Prompts(S16-02)·Responses(S16-03) 탭이 영원히 빈 미명시 피처를 QA가 검출. 전달 채널이 SoT·백엔드·프론트 3중으로 부재 → 신규 이벤트 추가 필요(메인 세션 단독, 사용자 first call 완료).<br>**§6.2 이벤트 종류 헤더**: 보조 3종 → **4종** (`debug_capture` 추가). 총 18종 = 정상 9 + Regen 2 + Branch 3 + 보조 4. (Branch는 그대로 3종 — `branch_failed`는 SoT 정식 분류상 보조에 속함. UI_SPEC 산식도 동일 분류 유지)<br>**§6.3.18 `debug_capture` 신규**:<br>- 페이로드: `turn_id` / `prompt_sections[{label,content,order}]` / `raw_response`(파싱 전 원문) / `parsed_meta_tags[{tag,content}]` / `final_text`<br>- 발화: 모든 처리 종료 후 `turn_complete` **직전**, `debug.enabled` 시 1회 (token_usage §6.3.8 동형). Regen 경로 미발화<br>- 게이트: 이벤트 발화=`debug.enabled` / `prompt_sections`=`debug.enabled && debug.log_prompts`(빈 배열 fallback) / 응답 3필드=`debug.enabled`. 기존 DebugConfig §11 토글 존중<br>**§6.4 순서 보장**: `debug_capture`를 도착 순서 무보장 그룹에 추가 + `turn_complete` 앞 발화 제약 명시 (프론트가 종료 신호 수신 시 연결 닫음)<br>**선례**: `memory_updated.trigger` enum 확장(v0.2.15 gauge_changed)에 이은 **신규 SSE 이벤트 정식 추가 첫 사례**.<br>**후속 코드 작업 (별도 디스패치)**: backend `sse/emitter.py` enum +1 · `schemas/sse.py` `DebugCapturePayload` · orchestrator raw 응답 캡처 / frontend `useSceneStream.ts` 핸들러 · `DebugConsole.tsx` `appendPrompt`/`appendResponse` setter · `play.$id.tsx` 배선. |