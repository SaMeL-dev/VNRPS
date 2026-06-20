# VNRPS Functional Specification

> **Project:** VNRPS (Visual Novel Role Playing Service)
> **Version:** 0.1.3 (S-16 DebugConsole Prompts/Responses 데이터 흐름 정합화 — debug_capture SSE 이벤트)
> **Last Updated:** 2026-06-20
> **참조 문서:** `ARCHITECTURE.md` v0.2.15, `API_SPEC.md` v0.2.18, `UI_SPEC.md` v0.1.6, `PERSONA.md` v0.2.3

---

## 0. 문서 목적

본 문서는 VNRPS의 사용자 시점 end-to-end 동작 흐름을 정의함. 시스템 시점이 아닌 사용자 시점으로 "사용자가 X를 하면 시스템이 Y를 한다" 형태의 시나리오를 명세하며, 다른 SoT 문서와의 책임 분담은 다음과 같음.

| 문서 | 답하는 질문 | 시점 |
| --- | --- | --- |
| ARCHITECTURE.md | 시스템이 어떻게 구성됐는가 | 시스템 |
| API_SPEC.md | 백엔드와 프론트엔드가 어떻게 대화하는가 | 통신 계약 |
| UI_SPEC.md | 사용자에게 무엇이 보이는가 | 화면 |
| PERSONA.md | 라나가 어떻게 말하는가 | 캐릭터 |
| **SPEC.md (본 문서)** | **사용자가 X를 하면 시스템이 Y를 한다 (end-to-end)** | **사용자** |

본 문서는 단일 진실 공급원(Single Source of Truth) 역할 수행. Claude Code Agent가 시나리오 단위로 사고하며 모듈 경계 침범을 방지하는 환각 감소 메커니즘으로도 활용됨. 통합 테스트 시나리오 1:1 도출의 출발점이기도 함.

---

## 1. 목차

0. 문서 목적
1. 목차
2. 시나리오 분류 (10개 그룹, v0.1.2)
3. 시나리오 명세 (23개, v0.1.2)
   - 3.1 Onboarding: S-01
   - 3.2 Core Loop: S-02, S-03, S-04
   - 3.3 Settings: S-05, S-06, S-07
   - 3.4 Regen: S-08, S-09
   - 3.5 Turn Edit: S-10, S-11, S-12
   - 3.6 Branch: S-13
   - 3.7 Memory Edit: S-14
   - 3.8 Error Recovery: S-15
   - 3.9 Debug: S-16
   - 3.10 Session (Should-Have): S-17, S-18, S-19, S-20
   - 3.11 Gauge System (v0.1.2 신규): S-21, S-22, S-23
4. 시나리오 매트릭스 (스코프 ↔ 시나리오 ↔ 컴포넌트 ↔ 검증 항목)
5. Phase 1 완료 기준 (시나리오 버전)
6. 변경 이력

---

## 2. 시나리오 분류 (10개 그룹, v0.1.2)

| 그룹 | 의미 | 시나리오 ID |
| --- | --- | --- |
| Onboarding | 작품 최초 진입·세션 초기 생성 | S-01 |
| Core Loop | 매 턴 발생하는 핵심 입력·응답 사이클 | S-02, S-03, S-04 |
| Settings | 사용자 설정 토글·전환 | S-05, S-06, S-07 |
| Regen | 마지막 턴 답변 재생성·후보 풀 관리 | S-08, S-09 |
| Turn Edit | 임의 턴 수정·삭제·메모리 정합성 회복 | S-10, S-11, S-12 |
| Branch | 분기 세션 생성·자동 전환 | S-13 |
| Memory Edit | 4계층 메모리 편집·재요약 트리거 | S-14 |
| Error Recovery | LLM 거부·외부 서비스 다운 등 회복 절차 | S-15 |
| Debug | 디버그 콘솔·토큰 사용량 확인 | S-16 |
| Session (Should-Have) | 다중 세션·에피소드 모아보기·라이프사이클 | S-17, S-18, S-19, S-20 |
| **Gauge System (v0.1.2)** | **호감도·굴복도 게이지 + 6단계 허용/금지 + Mental Stability 안전장치** | **S-21, S-22, S-23** |

각 시나리오는 다음 7개 필드로 명세함.

| 필드 | 의미 |
| --- | --- |
| 트리거 | 시나리오 시작 조건 (사용자 액션 또는 시스템 이벤트) |
| 전제 | 진입 시점의 시스템 상태 |
| 흐름 | 단계별 사용자 시점 진행 (백엔드 동작은 결과로 등장) |
| 후제 | 종료 시점의 시스템 상태 |
| 영향받는 컴포넌트 | ARCHITECTURE · API_SPEC · UI_SPEC 매핑 |
| 에러 케이스 | 분기·실패·동시성 처리 |
| 검증 항목 | ARCHITECTURE §8과 매핑되는 VC-XX 식별자 |

---

## 3. 시나리오 명세

### 3.1 Onboarding

---

#### S-01 — 라나 작품 최초 시작 → default 세션 생성 → 첫 턴

**트리거**
- 사용자가 메인 화면(`/`)에서 라나 작품 카드 클릭 또는 `/play/lana_default` 직접 진입

**전제**
- `stories/lana_default/` 폴더 존재 (meta.yaml, persona.yaml, worldbuilding.md 포함)
- `stories/lana_default/users/local/sessions/default/` 폴더 미존재 또는 비어 있음
- 백엔드 서버 기동 + 외부 의존성(Claude/Gemini/GPT-SoVITS/ComfyUI/Ollama) 헬스체크 통과

**흐름**
1. 사용자가 메인 화면에서 라나 작품 카드 클릭
2. 라우터가 `/story/lana_default`로 이동 → 스토리 상세 페이지 렌더 (작품 소개·프롤로그 미리보기)
3. 사용자가 [시작하기] 버튼 클릭 → `/play/lana_default` 진입
4. 프론트가 `GET /scene/state` 호출 → 백엔드가 `users/local/sessions/default/session.db` 부재 감지 → 신규 폴더·DB 자동 생성 + 스키마 마이그레이션 적용
5. 백엔드가 `meta.yaml`의 opening_scene 텍스트 로드 → turns 테이블에 turn_id=0 (system 도입부)로 INSERT
6. 응답에 `current_turn_id: 0, session_meta: {...신규 세션 메타...}, regen_state: {has_candidates: false}` 포함
7. 프론트가 Play 화면 렌더링: SiteHeader + Story Head Bar + Transcript 영역에 opening_scene 텍스트 표시 + Composer 활성
8. 사용자가 textarea에 첫 입력 → S-02 흐름으로 이어짐

**후제**
- `users/local/sessions/default/session.db` 생성 완료 (8개 테이블 스키마 적용)
- `chroma_db/`, `scene_cache/` 빈 폴더 생성
- sessions 테이블에 default row INSERT (title="라나와의 첫 만남" 자동 또는 사용자 지정)
- SessionSidebar에 default 세션 카드 노출

**영향받는 컴포넌트**
- ARCHITECTURE: §3.7 Story Loader, §3.8 Settings Manager, §4.16 SQLite 통합 영속화
- API_SPEC: §5.2 `GET /scene/state`, §5.9 `POST /story/load`, §4 세션 모델
- UI_SPEC: §5.1 메인 화면, §5.2 스토리 상세, §5.3 스토리 진행, §6.2 SessionSidebar

**에러 케이스**
- `meta.yaml` 또는 `persona.yaml` 파일 부재 → `404 STORY_NOT_FOUND` 응답 → 메인 화면 Toast "작품을 불러올 수 없어요"
- SQLite 스키마 마이그레이션 실패 (디스크 권한 등) → `500 DB_INIT_FAILED` → ConfirmDialog "데이터베이스 초기화 실패. 폴더 권한을 확인해주세요"
- 외부 서비스 미기동 시 (`GET /health` 일부 fail) → 진입은 허용하되 SiteHeader에 경고 chip 표시 ("TTS 연결 안 됨" 등)

**검증 항목**: VC-14 (SQLite WAL 무결성 기초 확인)

---

### 3.2 Core Loop

---

#### S-02 — 사용자 텍스트 입력 → LLM 응답 + TTS + 이미지 + 추천답변 (메인 턴)

**트리거**
- 사용자가 Composer textarea에 입력 + Enter 또는 ➤ 클릭

**전제**
- 활성 세션 존재 (`X-Session-Id` 유효, `X-User-Id` 유효)
- 진행 중인 다른 `/scene/turn`, `/scene/turn/regenerate`, `/scene/branch` 없음
- `regen_candidates` 테이블 비어 있음 또는 직전 Regen 후보가 선택된 상태
- `config.llm.active_provider`, `voice_mode`, `image.enabled`, `suggestions.enabled` 적용 상태

**흐름**
1. 사용자가 입력 박스에 "*그녀의 옆에 앉으며* 오늘은 좀 어땠어?" 입력 + Enter
2. 프론트가 user TurnBlock을 우측 정렬 버블 카드(Portal Blue 8% tint)로 즉시 push (낙관적 UI) + 입력창 클리어·비활성
3. `POST /scene/turn` SSE 연결 시작 + 직전 `regen_candidates` cleanup 트랜잭션 처리 (`POST` 진입 시점)
4. 백엔드: Memory Manager가 Working Context(직전 N턴 turns 슬라이스) + Short-term + Long-term k-NN top-5 + Relations/Goals 조립
5. 백엔드: 시스템 프롬프트 9단계 조립 → Claude Opus 호출 시작
6. `event: turn_started` 수신 → 프론트가 typing 점 3개 인디케이터 표시
7. LLM 첫 청크에 `[CREATE_IMG: 1girl, takimoto_hifumi, ...]` 포함 → 백엔드 Meta-tag Parser가 추출 → ComfyUI 비동기 호출 시작 (병렬)
8. `event: text_chunk` (메타 태그 제거된 청크) N회 수신 → TextStreamer가 character/narration TurnBlock 마운트 + typewriter 진행
9. 백엔드가 `prepare_tts_text(voice_mode)`로 전처리 후 GPT-SoVITS `streaming_mode=1`로 호출 → fragment 도착마다 base64 인코딩
10. `event: audio_fragment` M회 수신 → AudioQueue가 순차 재생 시작 + character TurnBlock의 waveform 활성
11. ComfyUI 이미지 완성 시 `event: scene_image` (placeholder_index=0) 수신 → SceneRenderer가 본문 내 `[IMG]` 위치에 fade-in 인라인 삽입
12. LLM 응답 종료 직전 `[SUGGESTIONS: 옵션1|||옵션2|||옵션3]` 출력 → 백엔드 파싱 → `event: suggestions` 수신
13. 프론트 SuggestionsBar가 옵션 3개(능청·도발·진중) chip으로 갱신 (토글 1 ON일 때만 노출)
14. 백엔드가 turns 테이블에 신규 row INSERT (`user_input`, `assistant_response` 정제본, `assistant_response_raw` 원본, `day`, `time_of_day`, `turn_id`)
15. Gemma 4 E4B 트리거 발생 시 백엔드가 비동기 요약 호출 (ARCHITECTURE §3.4.1) → 완료 시 `event: memory_updated` 수신 → MemoryEditor 열려 있으면 새로고침
    - 5턴 임계 도달 → short_term INSERT (`slot_type="turn_window"`, trigger=`turn_window_threshold`)
    - `[TIME_ADVANCE: day]` 감지 → long_term 직행 INSERT (`slot_type="daily_summary"`, trigger=`time_advance_day`)
16. `event: token_usage` 수신 (debug_mode 활성 시만) → DebugConsole의 Token Usage 탭 누적
17. `event: turn_complete` 수신 → 프론트 SSE 연결 종료 + 입력창 활성 + 자동 스크롤 (`endRef.scrollIntoView`)

**후제**
- turns 테이블에 새 turn_id row 정착
- (씬 종료 시) short_term_memory 슬롯 추가 또는 슬롯 임계 초과로 long_term_memory 승격 + ChromaDB embedding INSERT
- token_usage_log에 turn_id 키로 사용량 기록 (debug 활성 시)
- 사후 도착 이미지 처리 대비 백엔드는 ComfyUI task를 turn_id로 추적 유지

**영향받는 컴포넌트**
- ARCHITECTURE: §2.2 메인 턴 시퀀스, §3.2 Orchestrator, §3.3 LLM Adapter, §3.4 Memory Manager, §3.5 TTS Dispatcher, §3.6 Image Adapter, §4.4~4.5 부호 규칙, §4.7 메모리 4계층, §4.8 자원 분배, §4.10 매 턴 이미지, §4.11 추천답변
- API_SPEC: §5.1 `POST /scene/turn`, §5.1.6 Regen cleanup, §6.3.1~6.3.9 SSE 페이로드 9종, §7.1~7.6 외부 호출, §8 프롬프트 조립, §11.1~11.2 pydantic 스키마
- UI_SPEC: §5.3 Play 화면, §6.3 SceneRenderer, §6.4 TextStreamer, §6.5 AudioQueue, §6.6 SuggestionsBar, §7.1 SSE↔컴포넌트 매핑

**에러 케이스**
- **TTS 실패**: `event: error {stage: "tts_call", code: "TTS_ENDPOINT_DOWN", fatal: false, fallback_applied: "text_only"}` → 텍스트와 이미지는 정상 진행, AudioQueue는 무음, Toast "TTS 호출 실패. 텍스트만 표시합니다"
- **ComfyUI 큐 적체**: `event: error {code: "COMFYUI_QUEUE_FULL", fatal: false}` → 이미지 없이 진행, 본문 [IMG] 자리는 빈 공간 유지
- **ComfyUI 이미지 사후 도착**: 사용자가 다음 턴 입력 후 도착 시 `event: scene_image {arrived_after_turn_complete: true}` → 이전 턴 메시지의 [IMG] 위치에 fade-in 사후 삽입 (UI_SPEC §5.3.6)
- **Claude 거부**: S-15로 진입
- **Long-term k-NN 결과 0개**: 빈 배열로 진행, 시스템 프롬프트 [6] 섹션 비워둠
- **씬 종료 직후 사용자가 즉시 Regenerate 클릭 (S-08)**: 자동 요약 lock 보류, 후보 풀 진입
- **사용자가 응답 도중 페이지 새로고침**: SSE 연결 끊김 → 해당 턴 폐기, `GET /scene/state`로 직전 정착 상태 복원, 사용자가 입력 재시도

**검증 항목**: VC-02 (TTS 첫 fragment latency), VC-03 (SDXL 생성 시간), VC-04 (매 턴 GPU 안정성), VC-05 (추천답변 활성 시 메인 답변 길이 영향), VC-06 (이미지 사후 도착 자연스러움), VC-07 (Gemma 4 CPU 추론 속도), VC-08 (bge-m3 한국어 검색 품질), VC-09 (4계층 RAM 사용량), VC-10 (이중 `——` TTS 톤), VC-11 (`[CREATE_IMG]` 안정 출력), VC-12 (`[SUGGESTIONS]` 안정 출력), VC-13 (Day 자동 부여 100턴 안정성), **VC-21 (Gemma 트리거 정합성 — v0.1.1 신규: 5턴 임계 발생 시 turn_window 먼저 → 같은 턴에 `[TIME_ADVANCE: day]` 도달하면 daily_summary 후속 순서)**

---

#### S-03 — 추천답변 chip 클릭 (auto_send OFF) → textarea prefill

**트리거**
- S-02 완료 후 SuggestionsBar 활성 + 사용자가 옵션 chip 클릭

**전제**
- `config.suggestions.enabled: true` (토글 1 ON)
- `config.suggestions.click_auto_send: false` (토글 2 OFF, MVP 기본값)
- SuggestionsBar에 3개 chip 표시 중

**흐름**
1. 사용자가 "능청" 톤 chip 클릭 (예: "*어깨를 살짝 부딪치며* 너야말로 오늘 좀 들떠 보이는데?")
2. 프론트가 클릭 chip의 본문을 textarea에 그대로 prefill + textarea focus 이동
3. 사용자가 prefill된 텍스트 검토 → 일부 수정 (선택) → Enter 또는 ➤ 클릭
4. S-02 흐름으로 이어짐 (`POST /scene/turn` 진입)

**후제**
- textarea가 prefill 상태로 진입 (전송 전)
- 사용자 액션 없이 시간 경과해도 자동 전송 안 됨

**영향받는 컴포넌트**
- UI_SPEC: §5.3.5 Composer, §6.6 SuggestionsBar
- API_SPEC: (이 시나리오만으로는 호출 없음. 후속 전송 시 §5.1)

**에러 케이스**
- 사용자가 prefill 후 입력 추가 없이 Enter → 그대로 chip 본문이 전송됨 (S-02 흐름)
- 사용자가 prefill 후 textarea 클리어 → 빈 입력 차단 (UI_SPEC §8.1 step 2)

**검증 항목**: (별도 항목 없음, S-02의 일부)

---

#### S-04 — 추천답변 chip 클릭 (auto_send ON) → 즉시 전송

**트리거**
- S-02 완료 후 SuggestionsBar 활성 + 사용자가 옵션 chip 클릭

**전제**
- `config.suggestions.enabled: true` (토글 1 ON)
- `config.suggestions.click_auto_send: true` (토글 2 ON, 사용자가 SettingsPanel에서 활성화)
- SuggestionsBar에 3개 chip 표시 중

**흐름**
1. 사용자가 chip 클릭
2. 프론트가 클릭 chip 본문을 `user_input`으로 `POST /scene/turn` 즉시 호출 (textarea 경유 X)
3. user TurnBlock 즉시 push + 입력창 비활성
4. S-02 step 3 이후 흐름 동일하게 이어짐

**후제**
- S-02 동일

**영향받는 컴포넌트**
- UI_SPEC: §5.3.5 Composer, §6.6 SuggestionsBar
- API_SPEC: §5.1 `POST /scene/turn`

**에러 케이스**
- 토글 2 ON 상태에서 실수 클릭 → 무수정 전송. 사용자 책임 영역 (UI_SPEC의 기본값 OFF는 실수 방지 목적)
- 클릭 직후 즉시 다시 chip 클릭 → `409 TURN_IN_PROGRESS` (API_SPEC §5.1.5)

**검증 항목**: (별도 항목 없음, S-02의 일부)

---

### 3.3 Settings

---

#### S-05 — voice_mode 토글 → dialogue_only 적용

**트리거**
- 사용자가 Story Head Bar의 "🔊 TTS 켜짐" chip 클릭 또는 SettingsPanel의 voice_mode 라디오 선택

**전제**
- 활성 세션 존재
- 현재 `voice_mode: "full"` 상태 (기본값 또는 이전 설정)

**흐름**
1. 사용자가 Story Head Bar chip 클릭 또는 SettingsPanel에서 voice_mode = "dialogue_only" 선택
2. 프론트가 `PATCH /settings` 호출 (payload: `{voice_mode: "dialogue_only"}`)
3. 백엔드가 config.yaml 영구 갱신 + 응답 200
4. 프론트 SettingsContext가 새 값으로 갱신 → Story Head Bar chip 라벨이 "🔊 TTS 대사만"으로 변경
5. 다음 턴(S-02) 진입 시 백엔드가 `prepare_tts_text(text, voice_mode="dialogue_only")` 호출 → `*나레이션*` 패턴 제거 후 GPT-SoVITS에 전달
6. 결과: 대사("...")만 TTS 음성 출력, 나레이션은 텍스트만 표시 + AudioQueue 무음 구간 없음

**후제**
- config.yaml의 `tts.voice_mode = "dialogue_only"` 영구 반영
- 이후 모든 `/scene/turn` 호출의 TTS 처리에 적용

**영향받는 컴포넌트**
- ARCHITECTURE: §3.5 TTS Dispatcher (`prepare_tts_text`), §4.3 음성 모드 분기
- API_SPEC: §5.10 `PATCH /settings`, §7.3 GPT-SoVITS 호출
- UI_SPEC: §5.3.3 Story Head Bar, §6.10 SettingsPanel

**에러 케이스**
- 턴 진행 중 토글 → 이번 턴 응답은 기존 voice_mode로 처리 (오버라이드 기록 X), 다음 턴부터 새 voice_mode 적용
- 일회성 오버라이드 원하면 `POST /scene/turn` 요청 body의 `overrides.voice_mode` 사용 (API_SPEC §5.1.2)

**검증 항목**: (별도 항목 없음, S-02의 voice_mode 분기 검증과 동일)

---

#### S-06 — image_enabled 토글 → ComfyUI 호출 스킵

**트리거**
- 사용자가 Story Head Bar의 "🖼 장면 ON" chip 클릭 또는 SettingsPanel에서 이미지 토글 OFF

**전제**
- 활성 세션 존재
- 현재 `image.enabled: true` 상태

**흐름**
1. 사용자가 "🖼 장면 ON" chip 클릭 → "🖼 장면 OFF"로 라벨 변경
2. 프론트가 `PATCH /settings` 호출 (payload: `{image_enabled: false}`)
3. 백엔드가 config.yaml 영구 갱신
4. 다음 턴(S-02) 진입 시 백엔드 Orchestrator가 `image.enabled: false` 감지 → 페르소나가 `[CREATE_IMG: ...]` 출력해도 ComfyUI 호출 자체 스킵
5. SSE 스트림에서 `event: scene_image` 미발화 → 프론트의 본문 내 `[IMG]` placeholder는 빈 공간 또는 제거 (UI_SPEC §5.3.6)

**후제**
- config.yaml의 `image.enabled = false` 영구 반영
- 이미지 토글 OFF 동안 `scene_cache/` 신규 파일 생성 0
- GPU 부담 0 (SDXL 호출 안 함)

**영향받는 컴포넌트**
- ARCHITECTURE: §3.6 Image Adapter (`image.enabled` 분기), §4.10 매 턴 이미지 전략
- API_SPEC: §5.10 `PATCH /settings`, §7.4 ComfyUI 호출
- UI_SPEC: §5.3.3 Story Head Bar, §6.3 SceneRenderer, §6.10 SettingsPanel

**에러 케이스**
- 턴 진행 중 토글 → 이번 턴 이미지는 이미 큐에 들어가 있으면 정상 도착 (사후 도착 가능), 다음 턴부터 호출 스킵
- ComfyUI 큐 적체 상태에서 토글 OFF → 큐 잔여 작업은 자연 소진, 신규 호출만 차단

**검증 항목**: (별도 항목 없음)

---

#### S-07 — suggestions_enabled 토글 → SuggestionsBar hidden

**트리거**
- 사용자가 SettingsPanel에서 추천답변 토글 1(표시 ON/OFF) OFF

**전제**
- 활성 세션 존재
- 현재 `suggestions.enabled: true` 상태

**흐름**
1. 사용자가 SettingsPanel 진입 → 추천답변 섹션 → 토글 1 OFF 선택
2. 프론트가 `PATCH /settings` 호출 (payload: `{suggestions_enabled: false}`)
3. 백엔드가 config.yaml 영구 갱신
4. 다음 턴(S-02) 진입 시 시스템 프롬프트에 "suggestions_enabled=false"가 반영되어 LLM이 `[SUGGESTIONS]` 메타 태그 출력 자체 안 함 (페르소나 Output Order에 따른 통제)
5. 설사 LLM이 출력해도 백엔드가 파싱 후 `event: suggestions` 송출 안 함 (이중 안전망)
6. 프론트 SuggestionsBar 컴포넌트 자체가 hidden (UI_SPEC §8.4 빈 상태)

**후제**
- config.yaml의 `suggestions.enabled = false` 영구 반영
- SuggestionsBar 렌더링 영역 사라짐 → Composer 입력창이 상단으로 자연 정렬
- 토글 2(click_auto_send)는 자동 비활성 처리

**영향받는 컴포넌트**
- ARCHITECTURE: §4.11 추천답변 전략
- API_SPEC: §5.10 `PATCH /settings`, §6.3.6 suggestions 이벤트, §8.1 시스템 프롬프트 [2]
- UI_SPEC: §6.6 SuggestionsBar, §6.10 SettingsPanel, §8.4 빈 상태

**에러 케이스**
- 토글 1 OFF 상태에서 LLM이 메타 태그 환각 출력 → 백엔드가 무시. 본문에는 노출 안 됨 (Meta-tag Parser가 메타 태그 제거 후 `text_chunk` 송출)

**검증 항목**: VC-12 (suggestions 메타 태그 안정 출력의 통제 측면)

---

### 3.4 Regen

---

#### S-08 — 마지막 LLM 응답 "다시 생성" → Regenerate SSE → 후보 풀 → 선택 → 본문 갱신

**트리거**
- 사용자가 마지막 LLM 응답 턴의 TurnMenu에서 [🔄 Regenerate] 클릭 또는 Composer의 🔄 버튼 클릭

**전제**
- 마지막 턴이 LLM 응답 턴 (user_input + assistant_response 한 쌍 완성)
- 진행 중인 `/scene/turn`, `/scene/branch` 없음
- (선택) `regen_candidates` 테이블에 이미 후보가 있을 수도 있음 (반복 Regenerate)

**흐름**
1. 사용자가 마지막 응답 턴의 ⋯ 메뉴 → [🔄 Regenerate] 클릭 (또는 Composer 🔄 버튼)
2. 프론트가 `POST /scene/turn/regenerate` 호출 + SSE 연결 시작
3. 백엔드: 첫 Regen 시점이면 원본 답변을 regen_candidates에 candidate_id=0으로 자동 INSERT, 신규 호출에 candidate_id=1 (또는 next) 부여
4. 백엔드: Working Context에서 직전 assistant 응답 제외 + 동일 user_input으로 메인 LLM 재호출
5. `event: regen_started {turn_id, candidate_id, active_provider}` 수신 → 프론트가 마지막 turn 자리에 RegenCompareBar 활성화 + 새 후보 생성 인디케이터
6. `event: text_chunk {..., candidate_id}` N회 수신 → RegenCompareBar가 활성 후보의 본문에 누적
7. `image.enabled: true`면 ComfyUI 신규 호출 → `event: scene_image {..., candidate_id}` 수신 → RegenCompareBar 후보별 이미지 슬롯에 삽입 (저장 경로: `scene_cache/{turn_id}_regen_{n}.png`)
8. `event: suggestions {..., candidate_id}` 수신 → 후보별 suggestions 보관
9. **audio_fragment는 발화 안 함** (`config.regenerate.preserve_audio: false`) → 후보 본문은 텍스트로만 비교
10. `event: regen_completed {turn_id, candidate_id, total_candidates}` 수신 → "이 답변 선택" 버튼 활성
11. 사용자가 RegenCompareBar의 ◀ ▶로 후보 N/M 전환하며 비교 (혹은 키보드 ←/→, UI_SPEC §8.2)
12. 사용자가 특정 후보에서 [선택] 버튼 클릭 → `POST /scene/turn/regenerate/select {turn_id, candidate_id}` 호출
13. 응답으로 선택된 candidate의 text 본문 + `selected_candidate_id` 반환 → 프론트가 마지막 TurnBlock을 선택 후보 본문으로 갱신
14. 선택 후 음성 듣고 싶으면 character TurnBlock의 "듣기" 버튼 클릭 → 본문 텍스트로 TTS 재호출 (Audio 즉시 재생)
15. 정착은 발생하지 않은 상태. 사용자가 다음 턴 입력 시점에 정착됨 (S-02의 step 3에서 cleanup 트랜잭션)

**후제**
- regen_candidates 테이블에 새 후보 row 추가 + 선택 후보만 `selected=true` 마킹
- `scene_cache/{turn_id}_regen_{n}.png` 후보별 이미지 누적 (다음 턴 진입 시 미선택 후보 삭제됨)
- turns 테이블은 아직 갱신 안 됨 (다음 턴 cleanup에서 정착)

**영향받는 컴포넌트**
- ARCHITECTURE: §3.2 Backend `Regenerate Manager`, §4.13 답변 비교 시스템, §4.16 SQLite (regen_candidates 테이블)
- API_SPEC: §5.13 `POST /scene/turn/regenerate`, §5.14 `POST /scene/turn/regenerate/select`, §5.1.6 cleanup, §6.3.12~6.3.13 SSE
- UI_SPEC: §6.7 TurnMenu, §6.8 RegenCompareBar, §7.2 Regenerate SSE 매핑

**에러 케이스**
- **씬 종료 직후 Regenerate**: 자동 요약 lock 보류 → 후보 선택 후 다음 턴 진입 시점에 lock 해제 + Gemma 4 재요약 트리거 (ARCHITECTURE §4.13 A-3)
- **Regenerate 진행 중 사용자가 새 입력 전송**: `409 TURN_IN_PROGRESS` 반환 → 프론트가 "재생성 진행 중. 잠시 후 시도하세요" Toast
- **Regenerate 진행 중 사용자가 다른 후보 ◀/▶로 전환**: 진행 후보는 백엔드가 계속 생성 + 화면 표시 후보만 전환 (전환은 클라이언트 상태)
- **5개 이상 후보 누적**: UI에 "이미지·토큰 비용 누적 중" 경고 chip 표시 (ARCHITECTURE §4.13)
- **이미지 enabled=false 상태에서 Regenerate**: 텍스트만 재생성, `scene_cache/{turn_id}_regen_{n}.png` 생성 안 함, RegenCompareBar의 이미지 슬롯은 placeholder 처리
- **Regen 중 ComfyUI 실패**: `event: error {stage: "image_call", fatal: false}` → 텍스트 후보는 정상 정착, 이미지만 빠짐
- **마지막 턴 외 ⋯ 메뉴에 [Regenerate] 표시 안 됨**: UI 단에서 차단 (TurnMenu 분기, UI_SPEC §6.7)

**검증 항목**: VC-14 (SQLite 무결성), VC-15 (Regen cleanup 정합성)

---

#### S-09 — Regenerate 진행 중 강제 새로고침 → regen_state 복원

**트리거**
- S-08 진행 중 사용자가 F5·Ctrl+R로 페이지 강제 새로고침
- 또는 SSE 연결 끊김 후 사용자가 페이지 재진입

**전제**
- 진행 중이던 SSE 스트림 끊김
- regen_candidates 테이블에 1개 이상 후보 row 보존 (SQLite 트랜잭션 안전성)
- `scene_cache/{turn_id}_regen_{n}.png` 파일 디스크에 보존

**흐름**
1. 사용자가 새로고침 → 프론트 Play 화면 재마운트
2. 프론트가 `GET /scene/state` 호출
3. 백엔드가 응답에 `regen_state: {has_candidates: true, candidate_count: N, selected_candidate_id: X, candidates: [...]}` 포함 (API_SPEC §5.2.3)
4. 프론트가 마지막 턴 자리에 RegenCompareBar 자동 활성화 + 후보 N개 복원 + selected_candidate_id 표시
5. 사용자가 후보 비교 재개 또는 [선택] 클릭 → S-08의 step 12 이후 흐름으로 이어짐

**후제**
- regen_candidates 테이블 그대로 유지
- 사용자가 후속 결정(선택 또는 다음 턴 입력) 가능 상태로 복원

**영향받는 컴포넌트**
- ARCHITECTURE: §4.13 휘발성 보장 (E-1 결정 - 강제 새로고침 복원)
- API_SPEC: §5.2 `GET /scene/state` (regen_state 필드), §11.5 RegenCandidate ORM
- UI_SPEC: §6.8 RegenCompareBar (마운트 시 복원 로직)

**에러 케이스**
- **불완전 후보 (Regen 도중 끊김)**: text가 비어 있거나 부분 상태인 row → 응답에서 `status: "incomplete"`로 마킹, RegenCompareBar에 "재생성 중단됨" 카드로 표시 + 사용자가 삭제 또는 재시도 선택
- **SQLite 락**: WAL 모드에서도 새로고침 직후 동시 접근 시 단기 재시도 (`config.db.pragma_journal_mode: WAL`)
- **새로고침 후 다른 세션으로 라우팅된 경우**: 그 세션에는 regen_state 없음, 빈 응답 정상 처리

**검증 항목**: VC-16 (강제 새로고침 후 후보 풀 복원)

---

### 3.5 Turn Edit

---

#### S-10 — 이전 턴 ⋯ → 수정 → inline textarea → 저장 → 영향받은 요약 재생성

**트리거**
- 사용자가 임의 턴(마지막 턴 포함) ⋯ 메뉴에서 [✏ 수정] 클릭

**전제**
- 활성 세션 존재
- 진행 중인 `/scene/turn`, `/scene/turn/regenerate`, `/scene/branch` 없음
- 대상 턴이 마지막 턴이면 `regen_candidates` 비어 있음 (있으면 409 REGEN_IN_PROGRESS, API_SPEC §5.15.5)

**흐름**
1. 사용자가 임의 턴 hover → 우상단 ⋯ 버튼 노출 → 클릭
2. DropdownMenu에서 [✏ 수정] 클릭
3. 해당 TurnBlock의 본문이 inline textarea로 전환 (기존 텍스트 prefill, 자동 focus)
4. 사용자가 텍스트 수정 (user_input 또는 assistant_response 둘 다 가능, 메타 태그 제거된 정제본만 노출)
5. 사용자가 [저장] 버튼 클릭 또는 Cmd/Ctrl + Enter
6. 프론트가 `POST /turn/edit {turn_id, patch: {user_input or assistant_response}}` 호출
7. 백엔드 검증: assistant_response 패치에 `[CREATE_IMG`, `[IMG]`, `[SUGGESTIONS` 패턴 포함 시 `400 META_TAG_NOT_ALLOWED` (API_SPEC §5.15.2)
8. 백엔드: turns 테이블 UPDATE + `edited_by_user=true` 마킹
9. 백엔드 영향 분석:
   - turn N이 Working Context 윈도우(직전 N턴) 내 → 자동 반영 (다음 호출 시 슬라이스)
   - turn N이 short_term_memory에 요약 포함 → Gemma 4 E4B 재요약 비동기 트리거
   - turn N이 long_term_memory로 승격됨 → Gemma 4 재요약 + ChromaDB embedding 재생성 비동기 트리거
10. 응답으로 `updated_fields`, `memory_resummary: {triggered, affected_tiers, affected_entry_ids, status}` 반환
11. 프론트가 inline textarea를 갱신된 본문으로 다시 렌더 + Toast "수정됨" + (재요약 트리거 시) "메모리 재요약 중..." 부가 메시지
12. 재요약 진행은 `event: memory_updated` SSE 폴링 또는 `GET /memory/list`로 확인 가능

**후제**
- turns 테이블 row 갱신 + edited_by_user=true
- (해당 시) short_term/long_term 요약 재생성 + ChromaDB embedding 재생성
- 후속 턴(N+1 이후) 그대로 유지 (B-2 결정, UX 일관성)
- 다음 LLM 호출 시 Working Context는 갱신된 turns 슬라이스 자동 사용

**영향받는 컴포넌트**
- ARCHITECTURE: §3.2 Backend `Turn Editor`, §3.4 메모리 정합성 처리 (v0.2.3), §4.14 턴 편집 정책
- API_SPEC: §5.15 `POST /turn/edit`, §6.3.7 memory_updated 이벤트, §11.2 메모리 pydantic
- UI_SPEC: §6.7 TurnMenu (✏ 수정), §6.4 TextStreamer (inline 편집 모드)

**에러 케이스**
- **메타 태그 포함 패치**: `400 META_TAG_NOT_ALLOWED` → Toast "메타 태그는 수정할 수 없어요"
- **마지막 턴 + regen_candidates 있음**: `409 REGEN_IN_PROGRESS` → "재생성 후보를 먼저 정리해주세요" Toast
- **Gemma 4 재요약 실패 (Ollama 다운)**: `memory_resummary.status = "failed"` → 사용자가 수동으로 재시도 또는 MemoryEditor에서 직접 수정
- **시간축(day, time_of_day) 수정**: patch.day, patch.time_of_day 필드로 전달, 후속 턴의 시간축 인지에 영향 (LLM은 직접 추론하지 않음, 백엔드 자동 부여)
- **편집 도중 사용자가 다른 턴 ⋯ 메뉴 클릭**: 현재 편집 중 textarea 변경 사항 자동 저장 안 함 → ConfirmDialog "변경 사항을 저장하지 않고 나갈까요?"

**검증 항목**: VC-17 (턴 수정 시 short_term/long_term 재요약 정합성)

---

#### S-11 — 이전 턴 ⋯ → 삭제 (single) → 후속 턴 유지

**트리거**
- 사용자가 임의 턴 ⋯ 메뉴 → [🗑 삭제] 클릭 → ConfirmDialog에서 "이 턴만" 선택

**전제**
- S-10과 동일

**흐름**
1. 사용자가 ⋯ 메뉴 → [🗑 삭제] 클릭
2. ConfirmDialog 활성화: "이 턴만 삭제 (후속 턴 유지)" / "이 턴부터 마지막까지 삭제" / "취소"
3. 사용자가 "이 턴만 삭제" 선택
4. 프론트가 `POST /turn/delete {turn_id, mode: "single"}` 호출
5. 백엔드: turns 테이블에서 해당 row만 DELETE
6. 백엔드: `scene_cache/{turn_id}.png` + 관련 regen 이미지 삭제
7. 백엔드: 영향받은 short_term/long_term 재요약 트리거 (S-10 step 9 동일)
8. 응답으로 `deleted_turn_ids: [N], memory_resummary, cleaned_images` 반환
9. 프론트가 해당 TurnBlock을 fade-out으로 제거 + 후속 턴은 그대로 유지
10. Toast "턴 1개 삭제됨"

**후제**
- turns 테이블에 turn_id=N row 사라짐 (단, turn_id 시퀀스는 그대로 — 인덱싱 일관성 유지)
- 후속 턴(N+1 이후) 그대로 유지
- 영향받은 메모리 요약 재생성됨

**영향받는 컴포넌트**
- ARCHITECTURE: §4.14 삭제 정책, §3.6 Image Adapter (이미지 삭제)
- API_SPEC: §5.16 `POST /turn/delete` (single 모드)
- UI_SPEC: §6.7 TurnMenu, §6.14 ConfirmDialog/Toast

**에러 케이스**
- **단일 턴 삭제로 인한 컨텍스트 단절**: 후속 턴이 삭제된 턴을 직접 참조하면 라나 응답에 불일치 발생 가능 (UX 책임은 사용자, 시스템은 정합성 회복 시도)
- **메모리 재요약 실패**: S-10 동일
- **사용자가 ConfirmDialog 취소**: 동작 없음

**검증 항목**: VC-17 (재요약 정합성과 동일)

---

#### S-12 — 이전 턴 ⋯ → 삭제 (cascade) → 후속 일괄 삭제

**트리거**
- 사용자가 임의 턴 ⋯ 메뉴 → [🗑 삭제] 클릭 → ConfirmDialog에서 "이 턴부터 마지막까지" 선택

**전제**
- S-10과 동일

**흐름**
1. S-11의 step 1~2 동일
2. 사용자가 "이 턴부터 마지막까지 삭제" 선택 → 2차 ConfirmDialog "총 N개 턴이 삭제됩니다. 복구 불가" 표시 (UI_SPEC §6.14 Destructive 색 변형)
3. 사용자가 확인 클릭
4. 프론트가 `POST /turn/delete {turn_id, mode: "cascade"}` 호출
5. 백엔드: turns 테이블에서 `turn_id >= N` 모든 row DELETE
6. 백엔드: 영향받은 short_term/long_term 재요약 (대량) 또는 직접 삭제 (해당 범위 전체가 요약 대상이면 삭제)
7. 백엔드: ChromaDB에서 영향받은 entry embedding 삭제
8. 백엔드: `scene_cache/`에서 해당 범위 이미지 모두 삭제
9. 백엔드: `current_turn_id`를 N-1로 갱신
10. 응답으로 `deleted_turn_ids: [N, N+1, ..., last], cleaned_images` 반환
11. 프론트가 해당 범위 TurnBlock들을 fade-out으로 일괄 제거 + 자동 스크롤 조정

**후제**
- turns 테이블에서 turn_id >= N 모두 사라짐
- 영향받은 short_term/long_term/relations/goals/ChromaDB 정리
- `current_turn_id = N-1`
- `scene_cache/`에서 해당 범위 이미지 모두 삭제

**영향받는 컴포넌트**
- ARCHITECTURE: §4.14 삭제 정책 (cascade)
- API_SPEC: §5.16 `POST /turn/delete` (cascade 모드)
- UI_SPEC: §6.7 TurnMenu, §6.14 ConfirmDialog (2단계 확인)

**에러 케이스**
- **turn_id=1 cascade 시**: 사실상 세션 초기화. UI에서 별도 ConfirmDialog "세션을 초기 상태로 되돌립니다" 표시 권장 (API_SPEC §5.16.5)
- **대량 삭제 도중 끊김**: 트랜잭션 처리. 부분 실패 시 ROLLBACK
- **ChromaDB delete 실패**: SQLite는 정상 처리 후 Toast "벡터 검색 정합성 일부 손상. 백그라운드 재구축 중"

**검증 항목**: (별도 항목 없음, S-11과 동일 + 대량 처리 RAM 안정성은 VC-09)

---

### 3.6 Branch

---

#### S-13 — 이전 턴 ⋯ → 분기 → 새 세션 생성 + 분기점까지 복사 → 자동 전환

**트리거**
- 사용자가 임의 턴 ⋯ 메뉴 → [🌿 분기] 클릭

**전제**
- 활성 세션 존재
- 분기점 turn_id 유효 (1 이상, current_turn_id 이하)
- 진행 중인 `/scene/turn`, `/scene/turn/regenerate`, `/scene/branch` 없음
- 디스크 여유 공간 충분

**흐름**
1. 사용자가 ⋯ 메뉴 → [🌿 분기] 클릭
2. ConfirmDialog 활성화: "이 시점에서 새 에피소드를 시작합니다" + (선택) 새 세션 제목 입력 textbox + [확인] / [취소]
3. 사용자가 제목 입력 (선택) → [확인] 클릭
4. 프론트가 `POST /scene/branch {from_turn_id, new_session_title}` SSE 호출 + 입력창 비활성
5. `event: branch_started {new_session_id, from_turn_id, parent_session_id}` 수신 → Toast "새 에피소드 생성 중..." 활성
6. `event: branch_progress {stage: "copy_db", progress: 0.25, message: "..."}` 수신 → Toast 메시지 업데이트
7. `event: branch_progress {stage: "copy_chroma_db", ...}` → Toast 업데이트
8. `event: branch_progress {stage: "copy_scene_cache", progress: 0.80, message: "이미지 캐시 복사 중 (42/42)..."}` → Toast 업데이트
9. `event: branch_progress {stage: "register_session", progress: 0.95}` → Toast 업데이트
10. `event: branch_completed {new_session_id, parent_session_id, branched_from_turn_id, session_meta}` 수신 → Toast dismiss
11. 프론트가 `X-Session-Id` 헤더를 `new_session_id`로 자동 전환 + 라우터를 새 세션으로 이동
12. SessionSidebar에 새 세션 카드 자동 추가 (분기 표시 아이콘 포함)
13. 사용자가 분기점 turn_id+1부터 새 응답을 받기 위해 입력 가능 상태 진입

**후제**
- 새 폴더 `stories/lana_default/users/local/sessions/{new_session_id}/` 생성
- 새 폴더에 `session.db` (분기점까지 turns/short_term/long_term/relations/goals 복사) + `chroma_db/` (전체 복사) + `scene_cache/` (분기점 이하 이미지 복사, regen 버퍼 제외)
- 부모 세션의 sessions 테이블에 새 row INSERT (parent_session_id, branched_from_turn_id 기록)
- 부모 세션과 새 세션 완전 독립 — 새 세션 변경이 부모에 영향 없음

**영향받는 컴포넌트**
- ARCHITECTURE: §3.2 Backend `Branch Manager`, §3.7 Story Loader (분기 시 복사 동작), §4.15 분기·세션 라이프사이클
- API_SPEC: §5.17 `POST /scene/branch` (SSE), §6.3.14~6.3.17 branch SSE 이벤트
- UI_SPEC: §6.7 TurnMenu (🌿 분기), §6.14 ConfirmDialog, §6.2 SessionSidebar, §7.3 Branch SSE 매핑

**에러 케이스**
- **디스크 공간 부족**: `event: branch_failed {failed_stage: "copy_scene_cache", code: "DISK_FULL", rolled_back: true}` → Toast 에러 + 부분 생성 폴더 자동 cleanup
- **ChromaDB 복사 실패**: `event: branch_failed {failed_stage: "copy_chroma_db", ...}` → ROLLBACK
- **분기 진행 중 사용자 새 입력 시도**: 분기 SSE 종료까지 입력창 비활성 (UI_SPEC §8.1)
- **마지막 턴 분기 후 부모 세션 진행 중 발생**: 부모는 그대로, 새 세션은 분기점에서 시작 (정상)
- **부모 세션이 default가 아닌 분기 세션**: 분기 체인 가능 (UUID v4 폴더 안에 또 분기 폴더 X — 모든 세션은 root에 평면 배치, parent_session_id로만 추적)
- **자동 제목 부여**: `new_session_title` 미전송 시 백엔드가 "에피소드 N (분기)" 자동 생성

**검증 항목**: VC-18 (분기 시 데이터 복사 정합성)

---

### 3.7 Memory Edit

---

#### S-14 — 메모리 편집 진입 → tier 선택 → 다중 선택 삭제 또는 ⋯ 메뉴

**트리거**
- 사용자가 Story Head Bar ⋯ 메뉴 → [메모리 편집] 클릭 또는 키보드 단축키 (Should-Have)

**전제**
- 활성 세션 존재
- session.db에 메모리 데이터 누적 (Short-term 1+ 슬롯 또는 Long-term 1+ 엔트리)

**흐름**
1. 사용자가 ⋯ 메뉴 → [메모리 편집] 클릭 → MemoryEditor 모달 활성화
2. 좌측 tab 또는 펼침 헤더로 tier 선택: Short-term / Long-term / Relations / Goals
3. 선택된 tier의 엔트리 목록 표시 (시간순 또는 우선순위순)
4. **다중 선택 삭제 시나리오**:
   - 사용자가 [편집] 버튼 클릭 → 각 엔트리에 체크박스 표시
   - 여러 엔트리 체크 → 헤더에 "선택 N개" 표시 + [삭제] / [취소] 버튼 활성
   - [삭제] 클릭 → ConfirmDialog "N개 항목을 삭제합니다. 복구 불가" → 확인
   - 프론트가 `POST /memory/delete {entry_ids: [...]}` 호출
   - 백엔드: SQLite DELETE + (Long-term이면) ChromaDB delete
   - 응답으로 `deleted_count` + 영향받은 working_context 반영 여부 반환
   - Toast "메모리 N개 삭제됨"
5. **⋯ 메뉴 시나리오** (단일 엔트리):
   - 사용자가 엔트리 우측 ⋯ 클릭 → DropdownMenu [수정 / 삭제 / 위에 추가 / 아래에 추가]
   - [수정] → inline textarea로 본문 수정 + 메타 필드(day, time_of_day, characters) 수정 → 저장 → `POST /memory/edit {entry_id, patch}` 호출
   - [삭제] → 단일 ConfirmDialog → `POST /memory/delete {entry_ids: [entry_id]}` 호출
   - [위에 추가] / [아래에 추가] → 빈 신규 슬롯 inline 진입 → 사용자가 본문 작성 → 저장 → `POST /memory/add {tier, position, payload}` 호출
6. 사용자가 모달 닫기 (Esc 또는 X)
7. 다음 턴(S-02) 진입 시 갱신된 메모리가 시스템 프롬프트 컨텍스트로 자동 반영

**후제**
- short_term_memory / long_term_memory / relations / goals 테이블 갱신
- 사용자 편집 엔트리는 `edited_by_user=true` 마킹 → 자동 갱신이 사용자 편집본 덮어쓰지 않음
- summary/title 수정 시 ChromaDB embedding 재생성 (Long-term만)

**영향받는 컴포넌트**
- ARCHITECTURE: §3.4 Memory Manager (사용자 편집 권한 옵션 C), §4.7 메모리 4계층
- API_SPEC: §5.3 `POST /memory/list`, §5.4 `GET /memory/detail/{entry_id}`, §5.5 `POST /memory/edit`, §5.6 `POST /memory/add`, §5.7 `POST /memory/delete`
- UI_SPEC: §6.9 MemoryEditor (다중 선택 모드 + ⋯ 메뉴), §6.14 ConfirmDialog

**에러 케이스**
- **Working Context 직접 수정 시도**: MVP에서 UI 비노출 (turns 테이블 슬라이스 뷰이므로 S-10 턴 수정으로 간접 반영)
- **ChromaDB embedding 재생성 실패 (bge-m3 로딩 실패)**: SQLite 정상 처리 + Toast "벡터 검색 일부 동기화 지연. 백그라운드 재시도"
- **다른 탭에서 동시 편집**: API_SPEC §3.3의 409 CONFLICT 응답 (예: 같은 entry_id에 동시 PATCH)
- **빈 본문으로 저장 시도**: `400 VALIDATION_ERROR` → "본문은 비울 수 없어요"
- **ChromaDB 락**: 짧은 재시도 (단일 사용자 환경이라 보통 즉시 해결)

**검증 항목**: (별도 항목 없음, S-02의 메모리 사용 검증과 직접 연결)

---

### 3.8 Error Recovery

---

#### S-15 — Claude 거부 감지 → retry 1회 → 다이얼로그 → Gemini 전환

**트리거**
- S-02 진행 중 LLM 응답 첫 200자에 거부 패턴(API_SPEC §9.1) 매칭

**전제**
- `config.llm.active_provider: "claude"` (기본)
- `config.llm.retry_on_refusal: 1` (기본)
- Gemini 어댑터 정상 동작 (`gemini_llm.py` 이식 완료)

**흐름**
1. S-02 진행 중 백엔드가 Claude 응답 첫 200자 누적 → 거부 패턴 매칭 감지 ("I can't continue", "죄송하지만", 등)
2. `event: refusal_detected {retry_count: 0, detected_pattern, raw_excerpt, user_action_required: false}` 수신 → 프론트가 Toast "응답 재시도 중..." (지속)
3. 백엔드가 동일 입력으로 Claude 1회 재시도
4. 재시도 응답도 거부 패턴 매칭 → `event: refusal_detected {retry_count: 1, ..., user_action_required: true}` 수신
5. `event: turn_paused {reason: "refusal_max_retry", options: ["retry", "switch_to_gemini", "skip"]}` 수신 → 프론트 LLMSwitcher 다이얼로그 활성
6. 사용자에게 3개 선택지 제시:
   - [재시도]: 동일 입력으로 Claude 다시 호출 → S-02 재진입 (재거부 가능)
   - [Gemini로 전환]: `POST /llm/switch {provider: "gemini", scope: "scene"}` 호출 → 설정 갱신 후 동일 입력으로 자동 재호출 (Gemini는 Safety BLOCK_NONE 설정으로 NSFW 영역 자유도 높음)
     → 씬 종료(ARCHITECTURE §3.4.1: 5턴 임계 OR `[TIME_ADVANCE: day]`) 시점에 자동 Claude 복귀
   - [응답 건너뛰기]: 백엔드가 빈 응답으로 턴 종료 처리 (assistant_response 빈 문자열, turns 테이블에 정착)
7. 사용자가 [Gemini로 전환] 선택 → 프론트가 `POST /llm/switch` 호출 → 응답으로 새 provider 정보 받음 → 자동으로 S-02 재시도 (Gemini로)
8. Gemini 응답 정상 도착 → S-02의 step 6 이후 동일 흐름

**후제**
- (선택에 따라) `config.llm.active_provider = "gemini"` 갱신 (씬 단위 또는 영구, scope 파라미터)
- turns 테이블에 정상 응답 정착
- 디버그 로그에 거부 패턴·retry_count·최종 provider 기록

**영향받는 컴포넌트**
- ARCHITECTURE: §3.3 LLM Adapter (옵션 A++), §4.6 메인 LLM 전략, §3.3 거부 감지 로직
- API_SPEC: §5.1.4 거부 감지 흐름, §5.8 `POST /llm/switch`, §6.3.5 refusal_detected, §6.3.10 turn_paused, §9 거부 감지 패턴
- UI_SPEC: §6.12 LLMSwitcher (다이얼로그), §7.4 turn_paused 매핑

**에러 케이스**
- **Gemini도 거부**: Gemini는 Safety BLOCK_NONE 설정이라 거부 매우 드물지만, 발생 시 동일한 turn_paused 흐름 + 사용자가 [응답 건너뛰기] 선택 권장
- **Claude API 한도 초과 (503)**: `LLM_RATE_LIMITED` 에러 → 동일하게 LLMSwitcher 다이얼로그 활성 (자동 전환 X, 사용자 결정)
- **거부 패턴이 캐릭터 대사 중 일부 ("I can't believe it" 등)**: 첫 200자 범위 외에서 매칭되면 정상 통과 (API_SPEC §9.2)
- **사용자가 [재시도]를 반복 선택**: 최대 3회까지만 자동, 이후 강제 turn_paused → 사용자가 명시적으로 입력 변경 권장
- **Gemini 전환 후 톤 변화 체감**: 사용자가 SettingsPanel에서 다시 Claude로 복귀 가능 (`POST /llm/switch {provider: "claude"}`)

**검증 항목**: VC-01 (Claude 거부 패턴 실측)

---

### 3.9 Debug

---

#### S-16 — 디버그 모드 활성 → DebugConsole → 토큰 사용량 확인

**트리거**
- 사용자가 SettingsPanel에서 debug_mode ON 토글 또는 키보드 단축키 Cmd/Ctrl + Shift + D (UI_SPEC §8.2)

**전제**
- 활성 세션 존재
- 현재 `debug.enabled: false` 상태 (기본값)

**흐름**
1. 사용자가 SettingsPanel → debug_mode 토글 ON 또는 Cmd/Ctrl + Shift + D
2. 프론트가 `PATCH /settings` 호출 (payload: `{debug_enabled: true}`)
3. 백엔드가 config.yaml 영구 갱신
4. Story Head Bar ⋯ 메뉴에 [디버그 콘솔] 항목 활성
5. 사용자가 [디버그 콘솔] 클릭 → DebugConsole 모달 활성화
6. DebugConsole에는 다음 탭 존재:
   - **Token Usage**: 매 턴 `event: token_usage` 수신 시 누적. turn_id별 input/output 토큰 + cost_usd + breakdown (system_prompt, memory_context, user_input, response)
   - **Prompts**: 직전 N턴의 시스템 프롬프트 단계별 섹션 (`prompt_sections`). `debug.log_prompts` 추가 활성 시 채워짐
   - **Responses**: 직전 N턴의 raw 응답(메타 태그 5종 포함) + 파싱된 메타 태그 + typewriter 최종 본문
   - **SSE Events**: 직전 N턴에 수신한 SSE 이벤트 raw payload
7. 다음 턴(S-02) 진입 시 `event: token_usage`(Token Usage 탭) + `event: debug_capture`(`turn_complete` 직전, Prompts·Responses 탭) SSE 이벤트가 송출되어 각 탭 누적 (debug_capture는 API_SPEC §6.3.18)
8. 사용자가 토큰 사용량 모니터링 → 비용 추정 가능

**후제**
- config.yaml의 `debug.enabled = true` 영구 반영
- token_usage_log 테이블에 turn_id별 row 누적
- 이후 SSE 응답에 token_usage 이벤트 포함

**영향받는 컴포넌트**
- ARCHITECTURE: §3.8 Settings Manager (debug 섹션)
- API_SPEC: §5.10 `PATCH /settings`, §6.3.8 token_usage, §6.3.18 debug_capture, §11.5 TokenUsageLog ORM
- UI_SPEC: §6.11 DebugConsole, §8.2 키보드 단축키

**에러 케이스**
- **debug_mode OFF 상태에서 DebugConsole 열기 시도**: ⋯ 메뉴에 [디버그 콘솔] 항목 hidden (UI_SPEC §6.11)
- **token_usage 이벤트 누락 (외부 LLM에서 정보 미반환)**: 해당 턴은 breakdown 없이 cost_usd만 표시 또는 N/A
- **Prompts 탭의 시스템 프롬프트가 PERSONA.md 내용 포함**: DebugConsole은 로컬 사용자만 볼 수 있는 모달이며, 외부 노출 안 됨. PERSONA.md는 `.gitignore` 처리되어 commit 안 됨

**검증 항목**: (별도 항목 없음, debug는 운영용 보조)

---

### 3.10 Session (Should-Have)

---

#### S-17 — 에피소드 모아보기 진입 → 작품 카드 펼침 → 에피소드 선택 → 세션 전환

**트리거**
- 사용자가 SiteHeader → [내 작품] 클릭 또는 Story Head Bar ⋯ 메뉴 → [에피소드 모아보기] 클릭

**전제**
- `users/local/sessions/` 하위에 1개 이상 세션 존재
- 라우터 `/episodes` 또는 EpisodesBrowser 컴포넌트 마운트 가능 상태

**흐름**
1. 사용자가 [내 작품] 또는 [에피소드 모아보기] 클릭
2. 라우터가 `/episodes`로 이동 → EpisodesBrowser 화면 렌더
3. 프론트가 `GET /stories` 호출 → 사용자가 시작한 작품 카드 목록 응답 (MVP는 라나 1개)
4. 작품 카드 그리드 표시 (작품 썸네일·제목·작가·시작한 에피소드 수)
5. 사용자가 라나 작품 카드 클릭 → 펼침 (드롭다운 형태) → 에피소드 카드 목록 표시
6. 프론트가 `GET /sessions?story_id=lana_default` 호출 → 해당 작품의 세션 목록 응답
7. 각 EpisodeCard에 표시: 썸네일(작품 썸네일 상속 또는 사용자 지정), 제목, 턴 수, 마지막 진행일, 분기 표시 아이콘 (parent_session_id 있으면)
8. 사용자가 특정 에피소드 카드 클릭 → 라우터가 `/play/lana_default` + `X-Session-Id` 헤더를 해당 session_id로 설정 후 이동
9. Play 화면이 `GET /scene/state` 호출 → 해당 세션의 상태 복원 → Transcript 영역에 turns 렌더링

**후제**
- 활성 세션이 선택된 session_id로 전환
- SessionSidebar의 선택된 세션 카드 활성 강조
- 다른 세션은 영향 없음

**영향받는 컴포넌트**
- ARCHITECTURE: §3.1 Frontend `EpisodesBrowser`, `EpisodeCard`, §3.2 Backend `Session Manager`, §4.15 세션 라이프사이클
- API_SPEC: §5.18 `GET /sessions`, §5.22 `GET /stories`, §5.9 `POST /story/load`
- UI_SPEC: §6.13 EpisodesBrowser/EpisodeCard, §6.2 SessionSidebar

**에러 케이스**
- **세션 0개**: 빈 상태 메시지 "에피소드가 없어요. + 새 에피소드 시작하기" (UI_SPEC §8.4) → S-18로 유도
- **세션 폴더 부분 손상 (session.db 누락)**: 백엔드가 응답에서 해당 세션 제외 + 로그에 경고 기록
- **자동 라우팅 후 세션 로드 실패**: Toast "에피소드를 불러올 수 없어요" + 메인 화면 복귀

**검증 항목**: VC-18 (분기 세션 표시 정합성 부수)

---

#### S-18 — [+ 새 에피소드] 클릭 → 빈 default 세션 생성 → 첫 턴

**트리거**
- 사용자가 EpisodesBrowser에서 [+ 새 에피소드] 버튼 클릭 또는 SessionSidebar 상단 [+ 새 세션] 클릭

**전제**
- 활성 작품(라나) 존재
- 디스크 여유 공간 충분

**흐름**
1. 사용자가 [+ 새 에피소드] 클릭
2. ConfirmDialog 또는 inline 입력: 새 세션 제목 (선택, 미입력 시 자동 "에피소드 N")
3. 사용자가 확인 → 프론트가 `POST /sessions {story_id, title}` 호출
4. 백엔드: 새 session_id 발급 (UUID v4) + 폴더 생성 (`stories/lana_default/users/local/sessions/{new_session_id}/`) + 빈 session.db 마이그레이션 적용
5. 응답으로 `session_id, session_meta` 반환
6. 프론트가 자동으로 `/play/lana_default` 진입 + `X-Session-Id` 헤더 설정
7. S-01의 step 5 이후 흐름과 동일 (opening_scene 로드 + Composer 활성)

**후제**
- 새 세션 폴더 + session.db 생성
- sessions 테이블에 새 row INSERT (parent_session_id=null, branched_from_turn_id=null)
- SessionSidebar에 새 세션 카드 추가

**영향받는 컴포넌트**
- ARCHITECTURE: §3.2 Backend `Session Manager`, §4.15 세션 라이프사이클
- API_SPEC: §5.19 `POST /sessions`
- UI_SPEC: §6.13 EpisodesBrowser, §6.2 SessionSidebar

**에러 케이스**
- **session_id 충돌 (극히 드문 UUID 충돌)**: 백엔드가 재발급 1회 시도 → 그래도 충돌 시 `500 SESSION_ID_COLLISION`
- **디스크 공간 부족**: `500 DISK_FULL` → Toast "디스크 공간 부족"
- **제목 너무 김 (예: 200자 초과)**: `400 VALIDATION_ERROR` → "제목은 100자 이내로 입력해주세요"

**검증 항목**: VC-14 (SQLite WAL 무결성 신규 세션)

---

#### S-19 — 에피소드 카드 ⋯ → 제목·썸네일 변경

**트리거**
- 사용자가 EpisodeCard의 ⋯ 메뉴에서 [제목 변경] 또는 [썸네일 변경] 클릭

**전제**
- 변경 대상 세션 존재
- 해당 세션의 `scene_cache/` 폴더에 1개 이상 이미지 존재 (썸네일 변경 시)

**흐름**

**제목 변경 시나리오**
1. 사용자가 EpisodeCard ⋯ 메뉴 → [제목 변경] 클릭
2. inline textbox 또는 모달에 기존 제목 prefill + 자동 focus
3. 사용자가 새 제목 입력 → Enter 또는 [저장] 클릭
4. 프론트가 `PATCH /sessions/{session_id} {title: new_title}` 호출
5. 백엔드: sessions 테이블 UPDATE
6. EpisodeCard 제목 즉시 갱신 + Toast "제목 변경됨"

**썸네일 변경 시나리오**
1. 사용자가 EpisodeCard ⋯ 메뉴 → [썸네일 변경] 클릭
2. 모달 활성화: 해당 세션의 `scene_cache/{turn_id}.png` 갤러리 그리드 표시 (`GET /scene/image/{turn_id}` 정적 서빙 활용 또는 별도 갤러리 엔드포인트)
3. 사용자가 원하는 이미지 클릭
4. 프론트가 `PATCH /sessions/{session_id} {thumbnail_path: "scene_cache/{turn_id}.png"}` 호출
5. 백엔드: sessions 테이블 UPDATE
6. EpisodeCard 썸네일 즉시 갱신 + Toast "썸네일 변경됨"
7. 작품 썸네일 상속 복귀 원할 시 갤러리 모달 상단 [기본값으로 되돌리기] 버튼 → `thumbnail_path: null`로 PATCH

**후제**
- sessions 테이블의 title 또는 thumbnail_path 갱신
- EpisodesBrowser·SessionSidebar의 카드 즉시 반영

**영향받는 컴포넌트**
- ARCHITECTURE: §4.15 세션 메타 갱신
- API_SPEC: §5.20 `PATCH /sessions/{session_id}`
- UI_SPEC: §6.13 EpisodeCard (⋯ 메뉴)

**에러 케이스**
- **scene_cache 비어 있음**: 썸네일 변경 모달에 빈 상태 메시지 "아직 생성된 이미지가 없어요. 진행 후 다시 시도해주세요"
- **잘못된 thumbnail_path 경로**: `400 INVALID_PATH` → "이미지를 찾을 수 없어요"
- **외부 이미지 업로드 시도**: MVP 범위 외, Nice-to-Have

**검증 항목**: VC-20 (썸네일 변경 UX)

---

#### S-20 — 에피소드 카드 ⋯ → 삭제 → ConfirmDialog → 폴더 영구 삭제

**트리거**
- 사용자가 EpisodeCard ⋯ 메뉴에서 [삭제] 클릭

**전제**
- 삭제 대상 세션 존재
- 현재 활성 세션이 삭제 대상이면 자동으로 다른 세션 또는 메인 화면으로 라우팅 필요

**흐름**
1. 사용자가 EpisodeCard ⋯ 메뉴 → [삭제] 클릭
2. ConfirmDialog "에피소드 '{title}'을 영구 삭제합니다. 모든 대화·메모리·이미지가 사라지며 복구 불가능합니다" 표시 (Destructive 색 변형)
3. 사용자가 [삭제] 클릭
4. 프론트가 `DELETE /sessions/{session_id}` 호출
5. 백엔드: 해당 세션 폴더 전체 삭제 (`session.db`, `chroma_db/`, `scene_cache/`)
6. 백엔드: sessions 테이블에서 해당 row DELETE (다른 세션의 parent_session_id 참조는 NULL 처리 X — 분기 메타 보존)
7. 응답으로 `deleted_session_id, freed_disk_mb` 반환
8. EpisodesBrowser·SessionSidebar에서 해당 카드 즉시 제거 + Toast "에피소드 삭제됨"
9. 현재 활성 세션이 삭제 대상이었다면 자동으로 default 또는 마지막 활성 세션으로 라우팅 (마지막 세션이면 메인 화면으로 복귀)

**후제**
- 폴더 영구 삭제 (휴지통 없음)
- sessions 테이블 row 사라짐
- 분기 자식 세션의 parent_session_id는 유지 (사용자 관점 자식 세션은 그대로, 부모 추적은 끊김)

**영향받는 컴포넌트**
- ARCHITECTURE: §4.15 세션 라이프사이클 (삭제)
- API_SPEC: §5.21 `DELETE /sessions/{session_id}`
- UI_SPEC: §6.13 EpisodeCard, §6.14 ConfirmDialog (Destructive 변형)

**에러 케이스**
- **default 세션 삭제 시도**: 별도 ConfirmDialog 추가 ("기본 세션을 삭제하면 새 진입 시 자동 재생성됩니다") → 사용자 확인 후 정상 처리
- **삭제 도중 다른 프로세스가 폴더 접근**: 단기 재시도 후 실패 시 `500 SESSION_DELETE_FAILED` + Toast "삭제 실패. 백그라운드에서 사용 중일 수 있어요"
- **파일 권한 부족**: `500 FS_PERMISSION_DENIED` → 사용자에게 OS 차원 권한 확인 요청 Toast
- **자식 세션이 있는 부모 세션 삭제**: 정상 처리 (자식은 영향 없음, parent_session_id만 dangling)

**검증 항목**: VC-19 (세션 삭제 시 폴더 정리)

---

### 3.11 Gauge System (v0.1.2 신규 — 컴파일드 타워)

ARCHITECTURE §3.4.2 / §4.17 게이지·단계 시스템 + §4.18 안전장치의 사용자 시점 시나리오 3종.

#### S-21 — 게이지 누적 → 단계 전환 → 허용/금지 갱신

**트리거**: 사용자가 라나에게 호감도·굴복도 변동 트리거 행동 (PERSONA.md [State Delta Tag] 트리거 표) 발화 또는 행동

**기대 흐름**
1. 사용자가 라나에게 진심 어린 칭찬 입력 (예: "오늘 옷 진짜 잘 어울려.")
2. LLM이 [4] Relations / Goals 블록의 게이지 변동 트리거 표 참조 → 응답 생성 + 마지막 줄에 `[STATE_DELTA: affection=+2]` 출력
3. backend parser가 `[STATE_DELTA]` 추출 후 본문에서 제거
4. `MemoryRepository.update_gauge_state(session_id, "lana", delta_affection=2)` 호출
5. 게이지 갱신 후 새 단계 재계산 (`stages.yaml.stages[].submission_threshold` 비교)
6. SSE `memory_updated` 송출 (`trigger="gauge_changed"`, `gauge_state` 페이로드 동봉)
7. 프론트 `useSceneStream`이 trigger 분기 → `GaugePanel` 갱신
8. UI: 호감도 바 +2 증가 transition (200ms ease-out), 단계 변경 시 펄스 강조 (800ms)

**굴복도 누적 → 단계 전환 시**
- 굴복도가 stages.yaml의 다음 단계 임계값 도달 시 단계 +1
- GaugePanel의 단계 뱃지 펄스 강조 (1회, 800ms) + 색상 변경 (`--stage-N` → `--stage-N+1`)
- 허용·금지 행동 표 갱신 (accordion 닫혀 있어도 내용 변경. 사용자가 펼치면 새 표 확인)
- 다음 턴 LLM 시스템 프롬프트 [4] 블록에 갱신된 단계 허용/금지 주입 → 라나 응답 행동 범위 확장/축소 자연스럽게 반영

**영향받는 컴포넌트**
- Backend: `parser/meta_tags.py` (STATE_DELTA 추출), `db/repositories/memory_repo.py` (gauge_state 헬퍼), `orchestrator.py` ([4] 블록 + SSE 발사), `story/loader.py` (stages.yaml 로드)
- Frontend: `useSceneStream.ts` (gauge_changed 분기), `GaugePanel.tsx`
- 참조: UI_SPEC §6.15, §7.1 / API_SPEC §6.3.7, §8.1, §11.6 / ARCHITECTURE §3.4.2, §4.17

**검증 항목**: VC-30 (gauge_state 영속화 + GaugePanel 실시간 갱신 + 단계 전환 시 [4] 블록 자동 갱신)

#### S-22 — 단계 위반 행동 시도 → 사과 → 라나 회복 (Mental Stability)

**트리거**: 사용자가 현재 단계의 금지 행동 목록에 해당하는 입력 발화 (예: 0단계 "성적 행위 묘사")

**기대 흐름**
1. 사용자가 현재 단계 금지 행동 입력
2. LLM이 [4] Relations / Goals 블록의 현재 단계 금지 목록 참조 → 라나가 거부 반응 출력
   - 메스가키 톤 유지하면서도 NSFW 진입 차단
   - Hard Limits 위반(미성년·실재 인물 등)이 아닌 단계 위반은 거부 + 톤 유지
3. 사용자가 사과 입력 (예: "미안해, 너무 빠른 거였어.")
4. LLM이 [Character Mental Stability] 룰에 따라 **1턴 내 회복** + 뒤끝 없는 용서 톤으로 응답
   - 영구 트라우마·우울 묘사 금지
   - Breaking Points 발화는 일시적 가면 균열로 한정 (다음 턴 메스가키 톤 복귀)
5. 단계는 변경되지 않음 (사용자 사과로 단계 회복은 발생 X — 단계는 굴복도 누적 기반)
6. (선택) 호감도가 사과 진정성에 따라 +1~3 변동 가능. LLM 자율 판단

**영향받는 컴포넌트**
- Persona: PERSONA.md [Character Mental Stability] 룰
- Backend: 단계 허용/금지 표 매 턴 주입 + 동일 시스템 프롬프트 흐름. 별도 신규 로직 없음
- Frontend: GaugePanel 변화 없음 (사과 회복은 게이지 변동 트리거 아님, 단 호감도 ±는 LLM 판단)

**검증 항목**: VC-31 (단계 위반 → 사과 → 1턴 회복 + 영구 트라우마 묘사 부재. 30턴 시뮬레이션으로 회복 일관성 검증)

#### S-23 — User Character Boundary 검증 (사용자 캐릭터 행동 묘사 차단)

**트리거**: 임의의 사용자 입력 후 라나 응답 검사

**기대 흐름**
1. 사용자가 임의의 입력 발화 (예: "오늘 학교에서 무슨 일 있었어?")
2. LLM이 [User Character Boundary] 룰에 따라 응답 생성
3. 라나의 응답에 다음 패턴이 **포함되지 않아야 함**:
   - "오빠가 미소지었다"
   - "오빠는 속으로 ~라고 생각했다"
   - "오빠가 X를 했다"
   - 사용자 캐릭터의 발화 인용 (사용자가 직접 입력하지 않은 발화)
4. 라나의 응답에 다음은 **허용**:
   - 라나가 오빠를 바라보는 시선 묘사 ("그녀는 오빠를 흘끗 쳐다봤다")
   - 라나가 추측한 오빠의 표정 ("오빠는 좀 피곤해 보였다" — 라나 시점 인식)
   - 환경·분위기 묘사 ("거실은 조용했다")
   - 라나 본인의 발화·행동·생각

**영향받는 컴포넌트**
- Persona: PERSONA.md [User Character Boundary] 룰
- Backend: 별도 검증 로직 없음. 페르소나 룰 + LLM 자가 통제. 운영 평가로 일관성 확인
- Frontend: 변화 없음

**검증 항목**: VC-32 (50턴 시뮬레이션에서 사용자 캐릭터 직접 행동 묘사 사례 0건. 환각 사례 발생 시 PERSONA.md 룰 강화 검토)

---

## 4. 시나리오 매트릭스

스코프 항목 ↔ 시나리오 ID ↔ 영향받는 컴포넌트 ↔ ARCHITECTURE §8 검증 항목 매핑. 누락 탐지용 단일 표.

### 4.1 MVP 스코프 매트릭스 (16개)

| # | 스코프 항목 | 시나리오 ID | 핵심 컴포넌트 | 검증 항목 |
| --- | --- | --- | --- | --- |
| 1 | 라나 단일 캐릭터 시나리오 | S-01, S-02 (전체 적용) | PERSONA.md, Story Loader, Orchestrator | (페르소나 톤 검증은 운영 평가 영역) |
| 2 | Claude Opus + Gemini 수동 전환 | S-02, S-15 | LLM Adapter, Refusal Detector, LLMSwitcher | VC-01 |
| 3 | GPT-SoVITS TTS | S-02, S-05 | TTS Dispatcher, AudioQueue | VC-02, VC-10 |
| 4 | ComfyUI 이미지 (매 턴) | S-02, S-06 | Image Adapter, SceneRenderer | VC-03, VC-04, VC-06, VC-11 |
| 5 | React UI | S-01~S-20 (전체) | Frontend 전반 | (UI는 정성 검증 영역) |
| 6 | voice_mode (full/dialogue_only) | S-05 | TTS Dispatcher (`prepare_tts_text`) | (S-02 검증과 결합) |
| 7 | 4계층 메모리 시스템 | S-02, S-10, S-14 | Memory Manager | VC-07, VC-08, VC-09 |
| 8 | Embedding 의미 검색 (bge-m3 + ChromaDB) | S-02 (Long-term k-NN) | Embedding Search | VC-08 |
| 9 | Gemma 4 E4B 요약 LLM | S-02 (씬 종료), S-10 (재요약) | Summary LLM (Ollama) | VC-07 |
| 10 | image On/Off 토글 | S-06 | Settings Manager, Image Adapter | (정성 검증) |
| 11 | 메모리 편집 UI (4계층 전체 필드) | S-14 | MemoryEditor, Memory Manager | (재요약은 VC-17과 부분 중첩) |
| 12 | 추천답변 (3개 옵션, 토글 2개) | S-02, S-03, S-04, S-07 | SuggestionsBar, Meta-tag Parser | VC-05, VC-12 |
| 13 | 세션 폴더 구조 반영 | S-01, S-13 | Story Loader, Session Manager | VC-14 |
| 14 | 답변 비교 (Regenerate) | S-08, S-09 | Regenerate Manager, RegenCompareBar | VC-14, VC-15, VC-16 |
| 15 | 턴 편집·삭제 인터페이스 | S-10, S-11, S-12 | Turn Editor, TurnMenu, ConfirmDialog | VC-17 |
| 16 | SQLite 통합 영속화 | S-01, S-08, S-13, S-18 | DB Layer, SQLAlchemy ORM | VC-14 |

### 4.2 Should-Have 스코프 매트릭스 (Phase 1 후반 작업분 4개)

> 본 SPEC.md는 Should-Have 4개를 시나리오로 잡음. 나머지 7개(캐릭터 다양화·음성 변경·키보드 단축키 풀세트·시작 설정·유저 노트 1500자·자동 세션 로그·디버그 모드)는 Phase 2 또는 운영 중 점진 도입.

| # | 스코프 항목 | 시나리오 ID | 핵심 컴포넌트 | 검증 항목 |
| --- | --- | --- | --- | --- |
| SH-1 | 분기 기능 (Branch) | S-13 | Branch Manager, TurnMenu | VC-18 |
| SH-2 | 에피소드 모아보기 UI | S-17, S-18, S-19, S-20 | EpisodesBrowser, EpisodeCard, Session Manager | VC-18, VC-19, VC-20 |
| SH-3 | 다중 세션 활성화 (UUID v4) | S-17, S-18, S-13 | Session Manager, SessionSidebar | VC-14, VC-18 |
| SH-4 | 에피소드 카드 썸네일 사용자 지정 | S-19 | EpisodeCard, Session Manager | VC-20 |

### 4.3 Settings·Error Recovery·Debug 시나리오 매핑

스코프 16개 외 부수 기능들이지만 핵심 운영에 필수.

| 시나리오 | 다루는 영역 | 핵심 컴포넌트 |
| --- | --- | --- |
| S-05 | TTS voice_mode | TTS Dispatcher |
| S-06 | 이미지 On/Off | Image Adapter |
| S-07 | 추천답변 표시 토글 | SuggestionsBar |
| S-15 | Claude 거부 → Gemini 전환 | LLMSwitcher, Refusal Detector |
| S-16 | 디버그 콘솔·토큰 사용량 | DebugConsole, Settings Manager |

### 4.4 동시성·에러 케이스 일람 (검증 누락 방지)

본 SPEC.md 전반에서 다룬 동시성·에러 케이스 모음. 통합 테스트 시나리오 자동 도출에 활용.

| 케이스 | 발생 시나리오 | 처리 |
| --- | --- | --- |
| TTS 실패 | S-02, S-05 | `text_only` 폴백, Toast 안내 |
| ComfyUI 큐 적체 | S-02, S-06 | `no_image` 폴백 + 큐 비울 때까지 스킵 |
| 이미지 사후 도착 | S-02 | `arrived_after_turn_complete: true` 마킹 + 이전 턴 위치 사후 삽입 |
| Claude 거부 → retry → turn_paused | S-15 | LLMSwitcher 다이얼로그 |
| 네트워크 단절·SSE 끊김 | S-02, S-08 | 부분 결과 폐기, GET /scene/state로 복원 |
| SQLite WAL 락 | S-08, S-09, S-14 | 단기 재시도 |
| Regen 진행 중 새 입력 | S-08 | `409 TURN_IN_PROGRESS` |
| Regen 진행 중 다음 턴 진입 시도 | S-08 → S-02 | cleanup 트랜잭션, 첫 후보 자동 정착? — **현재 결정은 cleanup 후 새 턴 진행 거부 (`409 REGEN_CLEANUP_FAILED`) 실패 시만 차단, 정상 cleanup이면 선택된 candidate 또는 candidate_id=0 정착** |
| 씬 종료 직후 Regenerate | S-08 | 자동 요약 lock 보류, 후보 선택 + 다음 턴 진입 시 해제 |
| 분기 진행 중 새 입력 | S-13 | 입력창 비활성 |
| 메모리 편집 동시성 | S-14 | 409 CONFLICT, 사용자 재시도 |
| 세션 삭제 중 폴더 사용 중 | S-20 | 단기 재시도 후 500 + Toast |
| ChromaDB 복사 실패 (분기) | S-13 | `branch_failed` + 폴더 cleanup |
| 디스크 공간 부족 | S-13, S-18 | `DISK_FULL` 에러 + Toast |

---

## 5. Phase 1 완료 기준 (시나리오 버전)

ARCHITECTURE.md §7.1 Phase 1 완료 기준을 시나리오 ID로 매핑. 통합 테스트 진입 시 각 시나리오 1회씩 수행 + 검증 항목 통과 여부 확인.

### 5.1 MVP 핵심 기능 동작 확인 (16개 스코프 전체)

| 검증 시나리오 | 합격 기준 |
| --- | --- |
| S-01 → S-02 (Onboarding + 첫 턴) | 사용자 입력 후 5초 이내 첫 음성 재생 시작 |
| S-02 (Core Loop) | 텍스트 typewriter와 음성 재생 동기화 정상 |
| S-05, S-06, S-07 (Settings 3토글) | voice_mode·image_enabled·suggestions_enabled 토글 모두 정상 동작 |
| S-02 (메모리 사용) | 4계층 갱신 트리거 정상 (씬 종료 시 short_term 추가, 임계 초과 시 long_term 승격, 매 턴 Working Context 슬라이스) |
| S-02 × 100턴 (Day 안정성) | 100턴 시뮬레이션 후 Day 표기 정상 유지 (VC-13) |
| S-02 × 100턴 (GPU 안정성) | 매 턴 ComfyUI 호출 시 OOM·thermal throttling 없음 (VC-04) |
| S-03, S-04 (추천답변 클릭) | 토글 2번 설정대로 동작 (auto_send OFF에서 prefill, ON에서 즉시 전송) (VC-12 부수) |
| S-02 (이미지 사후 도착) | 의도적 ComfyUI 지연 환경에서 사후 삽입 자연스러움 (VC-06) |
| S-08 (Regenerate) | 후보 풀이 다음 턴 진입 시 정상 cleanup (선택본만 정착, 미선택 이미지 삭제) (VC-15) |
| S-09 (강제 새로고침 복원) | 후보 3개 누적 상태에서 새로고침 → regen_state 정상 복원 (VC-16) |
| S-10 (턴 수정) | 5턴 누적 후 turn 2 수정 → 영향받은 short_term/long_term 재요약 정합성 (VC-17) |
| S-08 × 5회 + 100턴 시뮬레이션 | SQLite WAL 모드 무결성 (`integrity_check` 통과) (VC-14) |

### 5.2 Should-Have 핵심 기능 동작 확인 (4개 스코프)

| 검증 시나리오 | 합격 기준 |
| --- | --- |
| S-13 (분기) | 50턴 누적 세션에서 turn 25 분기 → 새 세션 turn 1~25 동일 + chroma_db·이미지 캐시 검증 (VC-18) |
| S-17, S-18 (다중 세션 + 모아보기) | 새 세션 생성·전환 후 SessionSidebar 갱신, EpisodesBrowser 카드 표시 |
| S-19 (썸네일 변경) | 갤러리에서 이미지 선택 → 카드 즉시 갱신, 작품 썸네일 상속 폴백 동작 (VC-20) |
| S-20 (세션 삭제) | 임의 세션 삭제 후 폴더 잔존 0, 휴지통 없이 영구 삭제 (VC-19) |

### 5.3 Error Recovery 동작 확인

| 검증 시나리오 | 합격 기준 |
| --- | --- |
| S-15 (거부 → Gemini 전환) | 명시 NSFW 시나리오에서 Claude 거부 패턴 매칭 후 turn_paused → 사용자 선택 → Gemini 전환 정상 (VC-01) |
| S-02 with TTS down | TTS 다운 상태에서 텍스트·이미지 정상 진행 (text_only 폴백) |
| S-02 with ComfyUI down | ComfyUI 다운 상태에서 텍스트·음성 정상 진행 (no_image 폴백) |
| S-09 (SSE 끊김 후 복원) | 임의 시점 새로고침 후 직전 상태 복원, regen_state·session_meta 정상 |

---

## 6. 변경 이력

| 날짜 | 버전 | 변경 사항 |
| --- | --- | --- |
| 2026-05-17 | 0.1.0 | **최초 작성 (Phase 1 MVP 사용자 시나리오 명세 확정)**:<br>- 시나리오 분류 9개 그룹 (Onboarding · Core Loop · Settings · Regen · Turn Edit · Branch · Memory Edit · Error Recovery · Debug · Session)<br>- 시나리오 20개 명세 (MVP 커버 16개 + Should-Have 커버 4개)<br>- 각 시나리오 7개 필드 (트리거·전제·흐름·후제·영향 컴포넌트·에러 케이스·검증 항목)<br>- 시나리오 매트릭스 (스코프 ↔ 시나리오 ↔ 컴포넌트 ↔ 검증 항목)<br>- Phase 1 완료 기준 시나리오 버전 매핑<br>- 참조: ARCHITECTURE v0.2.5, API_SPEC v0.2.0, UI_SPEC v0.1.0, PERSONA.md |
| 2026-05-22 | 0.1.1 | **ARCHITECTURE v0.2.10 Gemma 트리거 명세화 + API_SPEC v0.2.4 정합 반영**:<br>**S-02 step 15 표현 갱신**: "씬 종료 메타 태그 감지 시" → 트리거 2종 분기 명시 (5턴 임계 `turn_window_threshold` + `[TIME_ADVANCE: day]` `time_advance_day`)<br>**S-15 step 6 scope 의미 명시**: `scope: "scene"` 박힌 줄에 자동 복귀 트리거 명세 추가 (5턴 임계 OR `[TIME_ADVANCE: day]`)<br>**S-02 검증 항목에 VC-21 신규 추가**: Gemma 트리거 정합성 — 두 트리거 동시 발생 시 `turn_window` 먼저 → `daily_summary` 후속 순서 확인<br>**참조 버전 헤더 갱신**: ARCHITECTURE v0.2.5 → v0.2.10, API_SPEC v0.2.0 → v0.2.4, UI_SPEC v0.1.0 → v0.1.3<br>**비기능 패치**: 본문 결정·시나리오 추가 없음. 트리거 표현 정합화 + 검증 항목 1건 추가 |
| 2026-06-03 | 0.1.2 | **컴파일드 타워 — 게이지·단계 시스템 시나리오 + Mental Stability + User Character Boundary 검증 시나리오 3종 신설**:<br>**§3.11 Gauge System 그룹 신규** (시나리오 분류 9개 → 10개, 시나리오 20개 → 23개):<br>- **S-21 게이지 누적 → 단계 전환 → 허용/금지 갱신** (`[STATE_DELTA]` 메타 태그 파싱 → `MemoryRepository.update_gauge_state` → SSE `memory_updated.trigger="gauge_changed"` → GaugePanel 갱신, VC-30)<br>- **S-22 단계 위반 → 사과 → 라나 회복 (Character Mental Stability)** — 영구 트라우마 묘사 부재 검증, 1턴 내 회복 (VC-31)<br>- **S-23 User Character Boundary 검증** — 라나 응답에 오빠 행동 묘사 차단 검증 (VC-32)<br>**참조 버전 헤더 갱신**: ARCHITECTURE v0.2.10 → v0.2.15, API_SPEC v0.2.4 → v0.2.15, UI_SPEC v0.1.3 → v0.1.5, PERSONA.md v0.2.2 → v0.2.3<br>**검증 항목**: VC-30, VC-31, VC-32 신규 추가 (게이지 시스템 + 안전장치) |
| 2026-06-20 | 0.1.3 | **S-16 DebugConsole Prompts/Responses 데이터 흐름 정합화 (debug_capture SSE 이벤트)**:<br>**배경**: Prompts/Responses 탭이 영원히 빈 미명시 피처(QA S16-02/03 FAIL) — 전달 SSE 이벤트 부재. API_SPEC v0.2.18 `debug_capture` 신규 정의 반영<br>**S-16 흐름 step 6~7 갱신**: Prompts 탭(`prompt_sections`, `log_prompts` 종속) + Responses 탭(`raw_response`/`parsed_meta_tags`/`final_text`) 데이터 출처를 `debug_capture` 이벤트(`turn_complete` 직전 발화)로 명시<br>**영향 컴포넌트에 API_SPEC §6.3.18 추가**<br>**참조 API_SPEC 버전 갱신**: v0.2.15 → v0.2.18<br>**비기능 패치**: 시나리오 신설 없음. 기존 S-16 데이터 흐름 정합화만 |
