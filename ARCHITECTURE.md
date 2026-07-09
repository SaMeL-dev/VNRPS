# VNRPS Architecture

> **Project:** VNRPS (Visual Novel Role Playing Service)
> **Version:** 0.2.15 (컴파일드 타워 — 게이지·단계 시스템 도입 + STATE_DELTA 메타 태그 신설(4종→5종) + Character Mental Stability + User Character Boundary 안전장치)
> **Last Updated:** 2026-06-03
> **Status:** Architecture Draft (Phase 1: 라나 단일 캐릭터 MVP)

---

## 1. 프로젝트 개요

### 1.1 정의
- 로컬 환경 기반 비주얼 노벨 롤플레이 플랫폼
- 사용자 입력에 대해 LLM이 텍스트 전개, TTS가 음성 출력, 이미지 생성기가 장면 시각화 담당
- 턴제 방식. 사용자 입력 발생 시에만 캐릭터 응답 생성

### 1.2 목표
- 크랙(crack.wrtn.ai) 등 기존 텍스트 전용 RP 서비스의 정적 한계 보완
- 크랙에서 발견된 약점 보완: Day 표기 버그, 200턴 누적 환각, 요약 갱신 주기 불투명
- 사용자 본인 입맛에 맞는 페르소나·세계관·UX 자유 수정 가능 환경 구축
- OLVT 자산(라나 페르소나, GPT-SoVITS 음성, AMD 최적화, Gemini 백엔드) 재활용 극대화
- Penumbra(Unity 정적 비주얼 노벨)에 공급할 대사·씬 자산 발굴 도구 역할 겸용

### 1.3 스코프

**MVP (Must-Have, 16개)**
- 라나 단일 캐릭터 시나리오
- Claude Opus 기반 메인 텍스트 전개 + Gemini 백엔드 수동 전환
- GPT-SoVITS 기반 음성 출력 (라나 fine-tuned 보이스, CPU 추론)
- ComfyUI 기반 장면 이미지 생성 (**매 턴 생성**)
- React 기반 비주얼 노벨 UI
- 음성 모드 분기 (full / dialogue_only)
- 4계층 메모리 시스템 (Working / Short-term / Long-term / Relations·Goals)
- Embedding 기반 의미 검색 (k-NN, BAAI/bge-m3 + ChromaDB)
- 메모리 요약 전용 LLM (Gemma 4 E4B + Ollama, CPU 추론)
- 상황 이미지 On/Off 토글 (매 턴 생성 환경에서 전체 비활성화 옵션)
- 사용자 메모리 편집 UI (4계층 전체 필드 수정·추가·삭제 가능)
- 추천답변 (Suggested Replies) — 매 턴 3개 옵션 (능청·도발·진중)
- 세션 폴더 구조 반영 (`stories/{story}/users/{user_id}/sessions/{session_id}/`)
- **답변 비교 (Regenerate) — 마지막 턴 한정 휘발성 후보 풀 (v0.2.3 신규)**
- **턴 편집·삭제 인터페이스 (사용자 입력·LLM 응답 둘 다, v0.2.3 신규)**
- **SQLite 통합 영속화 (turns·메모리·sessions·regen 통합 관리, v0.2.3 신규)**

**Should-Have**
- 캐릭터 다양화 (캐릭터별 ref audio 또는 fine-tuning)
- 음성 캐릭터 변경 선택 기능
- 디버그 모드 (프롬프트·응답·토큰 사용량 가시화)
- 키보드 단축키
- 시작 설정 (스토리 시작 지점 선택)
- 유저 노트 (작품별 사용자 LLM 지침, 1500자)
- 자동 세션 로그 저장 (Phase 2 자산 수집용)
- **분기 기능 (Branch) — 특정 턴에서 새 세션 생성 + 분기점까지 복사 (v0.2.3 신규)**
- **에피소드 모아보기 UI — 작품 카드 + 에피소드 카드 펼침 (v0.2.3 신규)**
- **다중 세션 활성화 (UUID v4 기반, MVP는 default + 분기 시 UUID, v0.2.3 Should-Have 승격)**
- **에피소드 카드 썸네일 사용자 지정 (작품 썸네일 상속 → scene_image 갤러리 선택, v0.2.3 신규)**

**Nice-to-Have**
- 멀티 사용자 (현재 user_id="local" 고정, 클라우드 진입 시 활성화)
- 사용자 음성 입력 (STT 연동)
- 클라우드 배포 (로컬 검증 후 확장 옵션)
- 플레이 가이드 (제작자 README 탭)
- 대화 프로필 (사용자 페르소나 저장·스위칭)
- UI/롤플레잉 텍스트 글꼴 변경
- 외부 이미지 업로드 (에피소드 썸네일 외부 파일 지정)

### 1.4 비스코프 (의도적 제외)
- OLVT처럼 라이브 음성 대화 모드 (VNRPS는 턴제 전제)
- 사용자 인증·결제 (개인 사용 전제)
- LLM 최대 토큰 출력량 사용자 노출 (디버그 콘솔로 한정 — 일반 UX 변수로는 부적합)

---

## 2. 시스템 구성

### 2.1 컴포넌트 다이어그램

```mermaid
graph TB
    subgraph Frontend["Frontend (React)"]
        UI[Visual Novel UI]
        Settings[Settings Panel]
        Debug[Debug Console]
        MemEdit[Memory Editor]
        Suggestions[Suggestions Bar]
        TurnMenu[Turn Menu<br/>Regenerate / Edit / Delete / Branch]
        Episodes[Episodes Browser<br/>작품·에피소드 카드]
    end

    subgraph Backend["Backend (Python / FastAPI)"]
        Orchestrator[Scene Orchestrator]
        RegenMgr[Regenerate Manager<br/>v0.2.3 신규]
        TurnEditor[Turn Editor<br/>v0.2.3 신규]
        BranchMgr[Branch Manager<br/>v0.2.3 신규]
        SessionMgr[Session Manager<br/>v0.2.3 신규]
        MetaParser[Meta-tag Parser<br/>CREATE_IMG / IMG / SUGGESTIONS]
        LLMAdapter[Main LLM Adapter<br/>Claude / Gemini]
        MemoryMgr[Memory Manager<br/>4-tier]
        SummaryLLM[Summary LLM<br/>Gemma 4 E4B]
        EmbedSearch[Embedding Search<br/>bge-m3 + ChromaDB]
        TTSDispatcher[TTS Dispatcher]
        ImgAdapter[Image Adapter]
        StoryLoader[Story Loader]
        DBLayer[SQLite DB Layer<br/>v0.2.3 신규]
    end

    subgraph External["External / Local Services"]
        ClaudeAPI[Claude Opus API]
        GeminiAPI[Gemini API<br/>fallback]
        OllamaSrv[Ollama<br/>:11434]
        GPTSoVITS[GPT-SoVITS api_v2.py<br/>:9880, CPU]
        ComfyUI[ComfyUI<br/>:8188, GPU]
    end

    subgraph Storage["Local Storage"]
        Stories[(stories/)]
        SessionDB[(sessions/&#42;/session.db<br/>v0.2.3 신규)]
        VoiceAssets[(voice_refs/)]
        SceneCache[(scene_cache/)]
        VectorDB[(chroma_db/)]
    end

    UI --> Orchestrator
    Settings --> Orchestrator
    Debug --> Orchestrator
    MemEdit --> MemoryMgr
    Suggestions --> Orchestrator
    TurnMenu --> RegenMgr
    TurnMenu --> TurnEditor
    TurnMenu --> BranchMgr
    Episodes --> SessionMgr

    Orchestrator --> LLMAdapter
    Orchestrator --> MetaParser
    Orchestrator --> MemoryMgr
    Orchestrator --> TTSDispatcher
    Orchestrator --> ImgAdapter
    Orchestrator --> StoryLoader
    Orchestrator --> DBLayer

    RegenMgr --> Orchestrator
    RegenMgr --> DBLayer
    TurnEditor --> DBLayer
    TurnEditor --> SummaryLLM
    BranchMgr --> DBLayer
    BranchMgr --> SessionMgr
    SessionMgr --> DBLayer

    MetaParser --> ImgAdapter
    MetaParser --> Suggestions

    MemoryMgr --> SummaryLLM
    MemoryMgr --> EmbedSearch
    MemoryMgr --> DBLayer

    LLMAdapter --> ClaudeAPI
    LLMAdapter --> GeminiAPI
    SummaryLLM --> OllamaSrv
    EmbedSearch --> VectorDB
    TTSDispatcher --> GPTSoVITS
    TTSDispatcher --> VoiceAssets
    ImgAdapter --> ComfyUI
    ImgAdapter --> SceneCache
    StoryLoader --> Stories
    DBLayer --> SessionDB
```

### 2.2 단일 턴 데이터 흐름

```mermaid
sequenceDiagram
    participant U as 사용자
    participant FE as React UI
    participant BE as Backend Orchestrator
    participant MP as Meta-tag Parser
    participant MM as Memory Manager
    participant LLM as Claude Opus
    participant TTS as GPT-SoVITS
    participant IMG as ComfyUI

    U->>FE: 입력 (텍스트)
    FE->>BE: POST /scene/turn (SSE)
    
    BE->>MM: 컨텍스트 조립 요청
    MM->>MM: Working Context (직전 N턴 원문)
    MM->>MM: Short-term Memory 로드
    MM->>MM: Long-term embedding 검색 (k-NN, top-5)
    MM->>MM: Relations / Goals 로드
    MM-->>BE: 조립된 컨텍스트
    
    BE->>LLM: chat_completion (시스템 + 컨텍스트 + 입력)
    LLM-->>BE: 첫 청크 (보통 [CREATE_IMG: ...] 메타 태그 포함)

    BE->>MP: 첫 청크 파싱
    MP-->>BE: SDXL 프롬프트 추출

    par 병렬 처리
        BE->>IMG: ComfyUI 호출 (비동기 task)
        Note over BE,IMG: 매 턴 생성. image_enabled=false면 스킵
    and
        LLM-->>BE: 본문 청크 스트리밍 (*나레이션* + "대사" + [IMG])
        BE->>FE: event: text_chunk × N (메타 태그 제거 후)
    and
        BE->>BE: prepare_tts_text (voice_mode 분기)
        BE->>TTS: streaming_mode=1, cut1
        TTS-->>BE: fragment 1, 2, ...
        BE->>FE: event: audio_fragment × M (base64)
    end

    LLM-->>BE: 응답 종료 ([SUGGESTIONS: |||...|||...|||...|||] 포함)
    BE->>MP: SUGGESTIONS 파싱
    MP-->>BE: 추천답변 3개 추출
    BE->>FE: event: suggestions

    IMG-->>BE: 이미지 PNG 완성
    BE->>FE: event: scene_image (base64, placeholder_index)

    Note over BE,IMG: 늦게 도착 케이스 (옵션 A)
    Note over BE,IMG: 사용자가 다음 턴 입력 보낸 후<br/>이전 턴 이미지 도착 시<br/>arrived_after_turn_complete: true로 사후 송출

    BE->>FE: event: turn_complete
    FE->>U: typewriter + 음성 + 배경 + 추천답변 표시

    Note over BE,MM: 씬 종료 메타 태그 감지 시
    BE->>MM: 비동기 요약 트리거
    MM->>SummaryLLM: 직전 씬 요약 요청 (Gemma 4 E4B)
    SummaryLLM-->>MM: 객관적 요약 텍스트
    MM->>MM: turn_id, day, time_of_day 시스템 부여
    MM->>MM: Short-term 슬롯 추가
    MM->>MM: 임계 초과 시 Long-term 승격 + embedding 저장
    MM-->>BE: event: memory_updated
```

### 2.3 외부 의존성

| 컴포넌트 | 종류 | 호스트 | 자원 | 비고 |
|---|---|---|---|---|
| Claude Opus API | 외부 클라우드 | api.anthropic.com | 외부 | 메인 응답, API 키 필요 |
| Gemini API | 외부 클라우드 | generativelanguage.googleapis.com | 외부 | 수동 전환 fallback |
| Ollama (Gemma 4 E4B) | 로컬 서버 | `127.0.0.1:11434` | RAM ~3-4GB, CPU | 메모리 요약 전용 |
| GPT-SoVITS | 로컬 서버 | `127.0.0.1:9880` | RAM ~4-6GB, CPU | OLVT와 공유 |
| ComfyUI | 로컬 서버 | `127.0.0.1:8188` | VRAM ~6-8GB, GPU | SDXL 애니 모델, **매 턴 호출** |
| ChromaDB | 라이브러리 임베드 | 로컬 파일 | RAM ~500MB | embedding 검색 |

**중요:** OLVT의 `start_amd.bat`로 GPT-SoVITS 1회 기동 후 OLVT/VNRPS 양쪽이 동일 서버 공유. VNRPS 전용 서버 별도 기동 불필요.

---

## 3. 컴포넌트별 상세

### 3.1 Frontend (React)

**책임 범위**
- 비주얼 노벨 UI 렌더링 (배경 이미지, 텍스트 박스, 캐릭터 컷인)
- 사용자 입력 수집 및 전송
- Backend SSE 응답 수신 → typewriter 텍스트 표시 + 음성 재생 동기화
- 본문 내 `[IMG]` placeholder 위치에 `scene_image` 이벤트로 받은 이미지 삽입
- 추천답변(Suggestions Bar) 표시 + 토글 2개 관리
- 설정 패널 (voice_mode, image_mode, debug_mode, suggestions_mode, 폰트 크기 등)
- 디버그 콘솔 (debug_mode=true 시)
- 메모리 편집 UI (4계층 조회·편집·삭제·추가, 다중 선택 삭제 모드)
- LLM 수동 전환 UI (Claude / Gemini)
- **턴 메뉴 UI (v0.2.3 신규): 마지막 턴 Regenerate / 모든 턴 수정·삭제·분기 (⋯ 메뉴)**
- **답변 비교 UI (v0.2.3 신규): 마지막 턴 Regenerate 후보 풀 표시 + 후보 간 전환 + 선택**
- **에피소드 모아보기 UI (v0.2.3 신규): 작품 카드 + 클릭 시 에피소드 카드 펼침**

**핵심 모듈**
- `SceneRenderer`: 배경 이미지 + 텍스트 박스 + 컷인 합성
- `TextStreamer`: typewriter 효과 + 음성 재생 시간 기반 속도 조절 + `[IMG]` 위치 이미지 삽입
- `AudioQueue`: 수신된 audio fragment 순차 재생 큐
- `MemoryEditor`: 4계층 메모리 조회·편집·삭제·추가. 펼침/접힘 + 다중 선택 + `⋯` 메뉴
- `LLMSwitcher`: 메인 LLM 수동 전환 (씬 단위 또는 영구)
- `SuggestionsBar`: 추천답변 3개 표시 + 연필 아이콘 + 토글 2개(표시 on/off, 클릭 시 자동 전송 on/off)
- `SettingsContext`: 전역 설정 상태 관리
- `TurnMenu` (v0.2.3): 턴 우측 하단 ⋯ 메뉴. 마지막 턴은 [Regenerate / 수정 / 삭제 / 분기], 이전 턴은 [수정 / 삭제 / 분기]
- `RegenCompareBar` (v0.2.3): 답변 비교 풀 UI. "답변 비교 N/M" 캐러셀 + 후보 선택 시 본문 갱신
- `EpisodesBrowser` (v0.2.3): 작품 카드 그리드 + 클릭 시 에피소드 카드 펼침 (드롭다운 형태)
- `EpisodeCard` (v0.2.3): 에피소드 카드 (썸네일·제목·턴 수·마지막 진행일 + ⋯ 메뉴)

**기술 스택**
- React 18+
- Tailwind CSS
- Web Audio API (audio fragment 순차 재생용)
- EventSource (SSE 수신용)

> UI 레이아웃·디자인 토큰·컴포넌트 명세는 별도 문서 `UI_SPEC.md`에서 관리. Lovable / Google Stitch 같은 AI 디자인 도구로 와이어프레임 작업 후 본 문서에 참조 첨부 예정.

### 3.2 Backend (Python / FastAPI)

**책임 범위**
- LLM·TTS·이미지 생성기·메모리 매니저 오케스트레이션
- 컨텍스트 조립 (메모리 매니저 결과 통합)
- LLM 응답 파싱 (메타 태그 4종 분리, v0.2.10 갱신: `[CREATE_IMG]`, `[IMG]`, `[SUGGESTIONS]`, `[TIME_ADVANCE]`)
  - `[CREATE_IMG: <prompt>]` — 매 턴 첫 줄, ComfyUI 이미지 생성 트리거
  - `[IMG]` — 본문 내 이미지 placeholder (백엔드 처리 후 본문에서 제거)
  - `[SUGGESTIONS: a\|\|\|b\|\|\|c]` — 매 턴 마지막 줄, 추천답변 3종
  - `[TIME_ADVANCE: <unit>]` (v0.2.10 신규) — 시간 경과 명시
    - `<unit>` 값: `morning` | `afternoon` | `evening` | `night` | `day`
    - 시간대 4종(`morning`/`afternoon`/`evening`/`night`): `turns.time_of_day` 갱신만 (Gemma 미호출)
    - `day`: 날짜 전환 → Gemma 4 일일 요약 트리거 (long_term INSERT, §3.4.1 트리거 2)
    - LLM 출력 가이드는 `PERSONA.md` [메타 태그 출력 규칙] 절 참조
- voice_mode에 따른 TTS 텍스트 전처리
- 매 턴 ComfyUI 호출 + 늦게 도착한 이미지 사후 삽입 처리
- 추천답변 메타 태그 파싱 + SSE 송출
- 씬 종료 감지 시 메모리 비동기 요약 트리거
- SSE로 프론트에 결과 스트리밍 (9종 이벤트)
- **답변 비교(Regenerate) 후보 풀 관리 (v0.2.3 신규): 마지막 턴 한정 휘발성 보존, 다음 턴 진입 시 선택본만 영속화**
- **턴 편집·삭제 처리 (v0.2.3 신규): 후속 턴 유지 + 영향받은 short_term/long_term 요약 재생성**
- **분기(Branch) 처리 (v0.2.3 신규): 분기점까지 SQLite·ChromaDB·scene_cache 복사 + 새 세션 ID 발급**
- **세션 라이프사이클 관리 (v0.2.3 신규): 신규·로드·삭제·메타 갱신**

**핵심 모듈**

| 모듈 | 파일 (가안) | 책임 |
|---|---|---|
| Scene Orchestrator | `vnrps/orchestrator.py` | 한 턴의 전체 흐름 조율 |
| Meta-tag Parser | `vnrps/parser/meta_tags.py` | `[CREATE_IMG]` / `[IMG]` / `[SUGGESTIONS]` 파싱·분리 |
| LLM Adapter | `vnrps/llm/main_adapter.py` | Claude/Gemini 추상화, 수동 전환 처리 |
| Claude Adapter | `vnrps/llm/claude_adapter.py` | Claude Opus API 호출 |
| Gemini Adapter | `vnrps/llm/gemini_adapter.py` | Gemini API 호출 (OLVT 이식) |
| Refusal Detector | `vnrps/llm/refusal.py` | 첫 200자 기반 거부 패턴 매칭 + retry |
| Memory Manager | `vnrps/memory/manager.py` | 4계층 메모리 통합 관리 |
| Summary LLM | `vnrps/memory/summary.py` | Gemma 4 E4B 요약 호출 |
| Embedding Search | `vnrps/memory/embedding.py` | bge-m3 + ChromaDB k-NN 검색 |
| TTS Dispatcher | `vnrps/tts/dispatcher.py` | voice_mode 분기, GPT-SoVITS 호출 |
| Image Adapter | `vnrps/image/comfyui_adapter.py` | ComfyUI workflow 호출 + 사후 도착 처리 |
| Story Loader | `vnrps/story/loader.py` | 스토리 폴더 + 세션 로드 |
| Settings Manager | `vnrps/settings/manager.py` | config.yaml 기반 설정 관리 |
| SSE Emitter | `vnrps/sse/emitter.py` | SSE 이벤트 송출 표준화 |
| **Regenerate Manager** | `vnrps/regen/manager.py` | **답변 비교 후보 풀 관리·정리 (v0.2.3 신규)** |
| **Turn Editor** | `vnrps/turn/editor.py` | **턴 수정·삭제 + 영향받은 요약 재생성 트리거 (v0.2.3 신규)** |
| **Branch Manager** | `vnrps/branch/manager.py` | **분기점까지 데이터 복사 + 새 세션 발급 (v0.2.3 신규)** |
| **Session Manager** | `vnrps/session/manager.py` | **세션 생성·목록·삭제·메타 갱신 (v0.2.3 신규)** |
| **DB Layer** | `vnrps/db/` | **SQLite 통합 영속화 계층 (v0.2.3 신규)** |

**기술 스택**
- Python 3.11+
- FastAPI + uvicorn
- httpx (비동기 HTTP 클라이언트)
- pydantic (설정·요청 스키마 검증)
- anthropic (공식 SDK, Claude)
- google-generativeai (Gemini SDK)
- ollama (Python 클라이언트)
- chromadb (벡터 DB)
- sentence-transformers (embedding 모델 로더)
- **sqlite3 (Python 표준 라이브러리, v0.2.3 추가)**
- **SQLAlchemy 2.0+ (ORM, v0.2.3 추가)**

### 3.3 Main LLM Adapter (Claude Opus + Gemini)

**전략: 옵션 A++ (Claude 메인 + 사용자 수동 전환 fallback)**

크랙·OLVT 분석 결과를 종합한 절충안. 자동 폴백이 아닌 사용자 수동 전환 방식.

**호출 분기 흐름**

```
사용자 입력
   ↓
config.active_provider 확인 (default: "claude")
   ↓
Claude Adapter 호출
   ↓
Refusal Detector: 첫 200자 거부 패턴 매칭?
   ↓
   YES → retry 1회 → 다시 거부 시
         → 프론트에 SSE refusal_detected → turn_paused
         → 사용자 선택: [재시도 / Gemini로 전환 / 응답 건너뛰기]
   ↓
   NO  → 정상 응답 스트리밍 + 메타 태그 파싱
```

**프롬프트 조립 순서 (9단계, API_SPEC §8.1과 1:1)**

1. NSFW 컨텍스트 + Hard Limits (시스템 프롬프트 헤더)
2. 라나 페르소나 + 출력 규칙 (`[CREATE_IMG]`, `[IMG]`, `[SUGGESTIONS]` 사용법)
3. **Output Order (강력 통제)** — 메인 답변 길이 보호
4. Relations / Goals (메모리 매니저 제공)
5. 현재 스토리 세계관 (`worldbuilding.md`)
6. Long-term 검색 결과 (top-5)
7. Short-term Memory (직전 씬 요약 N개)
8. 유저 노트 (1500자, Should-Have)
9. 시간축 메타 (현재 day, time_of_day, turn_id)

**Output Order — 매 턴 출력 강제 순서**

```
1. First: [CREATE_IMG: <english SDXL prompt>]
   (image_enabled=true 시 매 턴 첫 줄)
2. Then: Full scene response (narration + dialogue)
   - 본문 내 적절한 위치에 [IMG] 1개 이상 삽입 (다중 이미지 허용)
   - FULL natural length로 작성. 추천답변 때문에 메인 답변 짧아지면 안 됨
3. Last: [SUGGESTIONS: |||옵션1|||옵션2|||옵션3|||]
   (suggestions_enabled=true 시)
```

**호출 형태 (Claude)**
- Anthropic Python SDK 사용
- 모델 옵션 (v0.2.16 갱신):
  - `claude-opus-4-7` (메인, 기본값) — 라나 캐릭터 연기 최우선, 비용↑
  - `claude-sonnet-4-5` — 균형형, QA 단계에서 비용 절감용
  - `claude-sonnet-4-6` — 균형형 최신, QA 단계에서 비용 절감용
- 사용자가 SettingsPanel/LLMSwitcher에서 런타임 전환 (API_SPEC §5.8 `/llm/switch` `target_model`)
- 모델별 캐시 최소 토큰: Opus 4.7 = 4096, Sonnet 4.5/4.6 = 1024
- 스트리밍 응답 → Backend가 메타 태그 단위로 파싱·분기

**호출 형태 (Gemini, fallback)**
- OLVT의 `gemini_llm.py` 모듈 그대로 이식
- Safety settings: `BLOCK_NONE` (Gemini SDK 공식 옵션)
- 모델: `gemini-3.1-pro-preview` 또는 사용자 지정 (v0.2.11 정합 — NSFW 세부묘사 품질 우선, preview 엔드포인트 호출)

**거부 감지 로직 (API_SPEC §9 그대로)**
```python
REFUSAL_PATTERNS = [
    r"I can't (help|assist|continue|provide)",
    r"I'm not able to",
    r"I cannot (help|assist|continue|provide|engage)",
    r"This (request|content) (goes against|violates)",
    r"죄송하지만",
    r"도와드릴 수 없",
]
```

응답 첫 200자 누적 후 매칭. 매칭 시 retry 1회 → 재거부 시 `turn_paused` SSE.

### 3.4 Memory Manager (4-tier System)

**설계 원칙**

| 원칙 | 설명 |
|---|---|
| 시간축 시스템 부여 | LLM에게 시간 인지 위임 X. `turn_id`, `day`, `time_of_day` 백엔드 자동 태깅. Day 버그 원천 차단 |
| 4계층 분리 | 갱신 트리거를 계층별로 명확화. 책임 분산 |
| 요약 LLM 분리 | 메인 응답 LLM과 별개 호출. 환각 책임 분산 |
| 의미 기반 검색 | 200턴 누적 시 컨텍스트 누락 사건을 embedding으로 재호출 |
| 사용자 절대 권한 | 모든 메모리 4계층 모든 필드 수정·삭제·추가 가능 (옵션 C) |

**4계층 구조**

| 계층 | 형태 | 갱신 트리거 | 사용 시점 |
|---|---|---|---|
| **Working Context** | 직전 N턴 **원문 대화** (요약 X) | 매 턴 | 매 턴 LLM 호출 시 messages 배열 직접 주입 |
| **Short-term Memory** | 씬 단위 요약 (4~6 슬롯, slot_type="turn_window") | 5턴 임계 도달 시 자동 트리거 (§3.4.1) | 매 턴 LLM 호출 시 시스템 프롬프트 주입 |
| **Long-term Memory** | 일일 결과 요약(slot_type="daily_summary") + 승격된 turn_window | [TIME_ADVANCE: day] 메타 태그 감지 시 daily_summary 직행 INSERT (§3.4.1), short_term 임계 초과 시 turn_window 승격 | k-NN 검색, "Day N" 키워드 검색 가능 |
| **Relations / Goals** | 캐릭터 관계·정체성·목표 카드 | 사용자 명시 트리거 + 주기적 자동 갱신 | 매 턴 항상 시스템 프롬프트 주입 |

**Working Context 정의 (v0.2.3 갱신)**
- 직전 N턴의 원문 대화. 별도 영속 파일 없음.
- 매 LLM 호출 시 SQLite `turns` 테이블에서 `SELECT * FROM turns WHERE session_id=? ORDER BY turn_id DESC LIMIT N`으로 동적 구성.
- N의 기본값은 `config.history_window` (기본 10턴).
- assistant 응답은 메타 태그(`[CREATE_IMG]`, `[IMG]`, `[SUGGESTIONS]`) 제거된 정제본을 `turns.assistant_response`에 저장 (메타 태그 누적 환각 방지).
- 즉 Working Context는 turns 테이블의 슬라이스 뷰이며 별도 저장소 아님.

**메모리 영속화 경로 (v0.2.3 SQLite 통합 + user_id 레이어 반영)**

```
stories/{story_id}/users/{user_id}/sessions/{session_id}/
  ├── session.db              # SQLite 통합 DB (모든 영속 데이터)
  ├── chroma_db/              # 벡터 DB (long_term의 embedding 벡터 전용)
  └── scene_cache/            # 이미지 캐시 (turn별 + regen 후보별)
      ├── {turn_id}.png
      └── {turn_id}_regen_{n}.png   # 휘발성, 다음 턴 진입 시 정리
```

MVP는 `{user_id}` = `local`, `{session_id}` = `default` 고정. 분기 발생 시 새 session_id (UUID v4) 폴더 자동 생성.

**SQLite 테이블별 책임 (v0.2.3 신규)**

| 테이블 | 책임 | 기존 파일 대응 |
|---|---|---|
| `turns` | 턴 원문 (user_input, assistant_response 정제본) + 메타 (turn_id, day, time_of_day, created_at, edited_by_user) | turns.jsonl |
| `short_term_memory` | 직전 씬 요약 슬롯 | short_term.json |
| `long_term_memory` | 장기 사건사 메타 (title, summary, day, time_of_day, characters, edited_by_user) — **벡터는 ChromaDB가 entry_id로 매칭** | long_term.jsonl |
| `relations` | 캐릭터 관계·정체성 카드 | relations.yaml |
| `goals` | 캐릭터 목표 카드 | goals.yaml |
| `sessions` | 세션 메타 (title, thumbnail, created_at, last_played_at, turn_count, story_id, parent_session_id, branched_from_turn_id) | meta.yaml (세션) |
| `regen_candidates` | 마지막 턴 Regenerate 후보 풀 (휘발성, 다음 턴 진입 시 cleanup) | (신규) |
| `token_usage_log` | debug 모드 토큰 사용 로그 | (신규) |

**ChromaDB와 SQLite의 역할 분리 (v0.2.3 명시화)**

| 데이터 | 위치 | 이유 |
|---|---|---|
| long_term 본문(summary, title, day 등 메타) | SQLite `long_term_memory` 테이블 | 트랜잭션·관계형 쿼리 강점 |
| long_term의 embedding 벡터 | ChromaDB | 벡터 유사도 검색 전용 |
| `entry_id` (`lt_NNN`) | 양쪽 동일하게 사용 | SQLite ↔ ChromaDB 매칭 키 |

검색 흐름: ChromaDB가 k-NN으로 entry_id top-5 반환 → SQLite에서 해당 entry_id의 본문 SELECT.

**메모리 요약 LLM (Gemma 4 E4B)**

- 런타임: Ollama (`ollama run gemma4:e4b`)
- 호스트: `http://127.0.0.1:11434`
- 자원: CPU 추론, RAM ~3-4GB, 호출당 5-15초 (씬 종료 시 비동기, 사용자 체감 0)
- 시스템 프롬프트: "객관적 관찰자 시점에서 사건만 요약. 페르소나 미적용. 6하원칙 기반."
- 출력 형식 (JSON): `{title, summary, day, time_of_day, characters_involved}`

**Embedding 검색 (k-NN)**

- 모델: `BAAI/bge-m3` (다국어, 한국어 우수, ~2GB)
- 대안: `intfloat/multilingual-e5-small` (~500MB, 경량 옵션)
- 벡터 DB: ChromaDB (Python 네이티브, 로컬 파일 영속화)
- 검색 방식: cosine similarity 기반 k-NN, top-5 반환
- 호스트: 라이브러리 임베드, 별도 서버 X

**시간축 시스템 자동 부여**

```python
class MemoryEntry:
    entry_id: str         # st_NNN / lt_NNN / rel_X / goal_NNN
    turn_id_range: tuple  # 글로벌 턴 ID 범위
    day: int              # 게임 내 일자
    time_of_day: str      # "아침" / "오후" / "저녁" / "밤"
    title: str            # Gemma 4 생성
    summary: str          # Gemma 4 생성
    characters: list      # Gemma 4 생성
    edited_by_user: bool  # 사용자 편집 마킹
    created_at: datetime  # 시스템 자동
    updated_at: datetime  # 시스템 자동
```

`day`, `time_of_day`는 LLM이 출력한 메타 태그 (`[TIME_ADVANCE: morning]`)나 사용자 명시 입력으로 갱신. LLM은 시간 인지 책임 없음.

**사용자 편집 권한 (옵션 C, v0.2.3 갱신)**
- 4계층 모든 필드 수정 가능
- 단, Working Context는 turns 테이블 슬라이스 뷰라 별도 수정 UI 없음. **turns 테이블의 user_input/assistant_response 수정으로 간접 반영**
- 편집 시 `edited_by_user: true` 마킹 → 자동 갱신이 사용자 편집본 덮어쓰지 않음
- summary/title 수정 시 ChromaDB embedding 재생성

**턴 수정 시 메모리 정합성 처리 (v0.2.3 신규)**

사용자가 turn N의 텍스트(user_input 또는 assistant_response)를 수정했을 때:

1. **turn N이 Working Context 윈도우 내 (직전 N턴 이내)**
   → 자동 반영. 다음 LLM 호출 시 turns 테이블에서 슬라이스되므로 별도 작업 X.

2. **turn N이 이미 short_term_memory에 요약된 상태**
   → 해당 요약본의 출처가 바뀐 셈. Gemma 4 E4B에 해당 씬 재요약 요청 → short_term_memory 갱신.

3. **turn N이 이미 long_term_memory로 승격된 상태**
   → 동일하게 Gemma 4 E4B 재요약 + ChromaDB embedding 재생성.

4. **후속 턴(turn N+1, N+2, ...) 처리**
   → 그대로 유지. 후속 턴까지 바꿔야 할 정도의 변경이라면 사용자가 분기 기능을 사용하는 게 자연스럽다는 UX 판단.

상세 동작은 4.14 (턴 편집·삭제 정책) 참조.

### 3.4.1 씬(Scene) 정의 — Gemma 4 호출 트리거 (v0.2.10 신규)

"씬"은 측정 가능한 기준 2종의 OR 조건으로 결박. 모호한 "분위기 전환" 개념 폐기.

**트리거 1 — 5턴 임계 (turn_window)**
- 직전 short_term 슬롯 생성 후 5턴 누적 시 자동 발생
- 입력: 해당 5턴 원문 + 직전 working_context
- 출력: short_term 슬롯 1개 (`slot_type="turn_window"`)
- 슬롯 최상단 검색 키워드: `"Day N. a-b턴"` (예: `"Day 2. 26-30턴"`)

**트리거 2 — 시간 경과 [TIME_ADVANCE: day] 메타 태그**
- LLM이 응답 중 `[TIME_ADVANCE: day]` 메타 태그 출력 시 발생
- 입력 1: 직전 short_term 슬롯 이후 미요약 턴 원문
- 입력 2: 해당 일자(Day N)에 생성된 모든 turn_window 슬롯
- 출력: long_term 직행 INSERT (`slot_type="daily_summary"`)
  - 사유: daily_summary는 세션 전체 흐름 장치이므로 short_term이 아닌 long_term에 보관
  - 검색: ChromaDB k-NN + "Day N" 키워드 grep 양방향 지원
- 슬롯 최상단 검색 키워드: `"Day N. 종합 요약"` (예: `"Day 2. 종합 요약"`)

**트리거 충돌 처리**
- 두 트리거가 같은 턴에 발생 시: 트리거 1 먼저 (turn_window 생성) → 트리거 2 (daily_summary가 방금 생성된 turn_window 포함하여 요약).

**시간대 메타 태그 ([TIME_ADVANCE: morning|afternoon|evening|night])**
- Gemma 호출 트리거 **아님**
- `turns` 테이블의 `time_of_day` 컬럼만 갱신 (메모리 작업 없음)
- 사용자 진행 UX 보조용

**slot_type 구현 (Forbidden 5 회피)**
- `short_term_memory` / `long_term_memory` 테이블 스키마 변경 없음
- `summary` JSON 필드 안에 `"slot_type": "turn_window" | "daily_summary"` 키 박음
- memory_repo의 조회 메서드가 JSON 필드 파싱하여 분기

### 3.4.2 게이지·단계 시스템 — [STATE_DELTA] 트리거 (v0.2.15 신규)

크랙 벤치마크에서 도입한 호감도·굴복도 게이지 + 6단계 허용/금지 시스템. 모든 스토리 장르(SFW 일상·이세계물·무협·조교물 등)에 적용 가능한 표준화 구조.

**게이지 정의 (모든 스토리 공통)**
| 게이지 | 방향 | 범위 | 변동 폭 (일반) | 변동 폭 (특수) |
|---|---|---|---|---|
| `affection` (호감도) | 양방향 | 0~100 | ±1~3 (페르소나 선호/불호 기반) | ±5~10 (캐릭터 격정 출력 턴) |
| `submission` (굴복도) | 일방향 + (사용자 편집은 양방향) | 0~100 | +1~4 (성적 행동 / 지적 언행 / 정확한 반박 / 관심 표현 / 신체 접촉 / 질투) | +10 (캐릭터 절정) |

**6단계 (0~5) 정의**
- 굴복도 임계값에 매핑 (스토리별 정의, `stages.yaml`)
- 각 단계마다 **허용 행동 목록 + 금지 행동 목록** 정의
- 매 턴 현재 단계의 허용/금지만 시스템 프롬프트 [4] Relations / Goals 블록에 주입
- 단계 정보는 UI GaugePanel에서 사용자에게 표시 (응답 본문 내 info 블록 출력 X — 크랙의 info 블록 패턴 미도입)

**[STATE_DELTA] 트리거 흐름**
1. LLM이 응답 마지막에 `[STATE_DELTA: affection=±N, submission=+M]` 출력
   - 응답 직전 [4] Relations / Goals 블록에서 게이지 변동 트리거 표를 참조해 판단
   - 변동 없으면 미출력 (조건 모호 시 침묵이 환각보다 안전 — TIME_ADVANCE와 동일 철학)
2. `backend/vnrps/parser.py`가 정규식으로 추출 후 본문에서 제거
3. `MemoryRepository.update_gauge_state(session_id, character, delta_affection, delta_submission, stage_threshold_table)` 호출
   - `relations` 테이블의 `summary` JSON 안에 `gauge_state` 페이로드 저장 (`entry_id = "rel_gauge_<character>"`)
   - SQLite 스키마 변경 없음 (Forbidden 5 회피, 11-B 패턴)
4. 단계 재계산: `submission` 임계값 비교로 0~5 결정
5. SSE `memory_updated` 이벤트 송출 (`trigger="gauge_changed"`, `gauge_state` 페이로드 동봉)
6. 프론트 `GaugePanel` 컴포넌트 실시간 갱신 (호감도 바 / 굴복도 바 / 단계 뱃지 / 허용·금지 토글)

**게이지 초기값 시드**
- 세션 생성 시 `stages.yaml.gauges.<gauge>.initial` 값으로 시드 INSERT
- 기존 `stories/{story}/characters/<char>_state.yaml`의 `relations` 시드값(affection/trust/arousal)은 게이지 시스템 전환 이후 `affection`만 정합 사용. `trust`/`arousal`은 stages.yaml 스토리별 추가 게이지로 확장 가능 (Phase 2)

**스토리 제작자 자유도**
- 표준화: 게이지 종류 2종, 단계 개수 6단계, 변동량 범위(일반/특수)
- 스토리별 정의: 단계 임계값, 단계별 허용/금지 표, 페르소나 선호/불호 키워드, 변동량 가중치

### 3.5 TTS Dispatcher

**호출 파라미터 (확정)**
```python
tts_request = {
    "text": prepared_text,
    "text_lang": "ko",
    "ref_audio_path": "C:/LocalAI/Voice-Train/kr__mutsukinewyear_battle_victory_2.ogg",
    "prompt_text": "우후후? 조금은 재미있었구? 뭐... 합격점이려나?",
    "prompt_lang": "ko",
    "text_split_method": "cut1",
    "streaming_mode": 1,
    "media_type": "wav"
}
```

**자원 위치: CPU (OLVT 설정 그대로)**
- `start_amd.bat`의 AMD Ryzen 최적화 설정 그대로 사용
- GPU는 SDXL 전용으로 비워둠
- streaming_mode=1로 첫 fragment latency 1~2초

**voice_mode 분기 로직 (단일 파일 + 설정값)**
```python
import re

NARRATION_PATTERN = re.compile(r'\*(.*?)\*', re.DOTALL)

def prepare_tts_text(raw_text: str, voice_mode: str) -> str:
    # 메타 태그는 이미 Meta-tag Parser에서 제거됨
    # [IMG] placeholder도 TTS 단계에서는 제거 (음성에 안 읽힘)
    cleaned = re.sub(r'\[IMG\]', '', raw_text)
    if voice_mode == "dialogue_only":
        cleaned = NARRATION_PATTERN.sub('', cleaned)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        return cleaned
    return cleaned
```

**Partial TTS 갈래 A (PR #20 9670837·ff314d0·88a540f 신규)**

TC-S02-02 VC-02 음성 첫 fragment 5초 룰을 위해 LLM streaming 중 첫 문장 boundary 검출 시점에 partial TTS를 final과 별도로 spawn하는 패턴. 단일 호출 흐름(`synthesize` 1회)에서 partial/final 2단 호출로 확장.

```python
# dispatcher.detect_first_sentence_boundary(full_response: str) -> tuple[str, int] | None
#   - 종결부호(. ? ! ♥) 매칭 + 최소 10자 / 최대 300자 가드
#   - [CREATE_IMG] 첫 줄 skip + [IMG] placeholder strip 후 본문 첫 문장만 추출
#   - 반환: (partial_text, consumed_len) 또는 None (boundary 미검출)

# dispatcher.synthesize(text, voice_mode, *, index_offset: int = 0) -> AsyncIterator[AudioFragment]
#   - index_offset: partial fragment_count → final이 받아 audio_fragment.index 단조 증가 보장
#   - 프론트 AudioBuffer 순서 재생 안전
```

**흐름** (orchestrator + regen/manager 공통):
1. LLM stream loop 안에서 chunk 누적 후 `detect_first_sentence_boundary` 호출
2. boundary 감지 시 partial spawn (`asyncio.create_task`, 본문 stream과 병렬) + partial_text를 즉시 `text_chunk` SSE로 emit (typewriter 동기 시작)
3. stream 종료 후 raw_suffix = full_response[partial_consumed_length:] → strip_all_meta_tags → final 합성 (index_offset = partial_fragment_count)
4. refusal_retry 진입 시 `partial_tts_task.cancel()` (거부 음성 누출 차단). `refusal_retry_count==0` 조건 제거(ff314d0)로 retry 1회차에도 partial 재spawn 가능

**voice_mode 호환성 fallback (88a540f)**
- partial spawn 직전 `prepare_tts_text(partial_text, voice_mode).strip() == ""` 검증
- 빈 결과 시(예: voice_mode=dialogue_only + narration-only partial_text) partial skip + final이 전체 합성. SSE 페이로드는 final 단독 호출 동작 그대로

**진단 로그 5종** (orchestrator + regen/manager):
- `partial spawn` / `partial cancel(refusal | max retry)` / `partial completed (fragments=N duration=Ts)` / `partial skipped (voice_mode strips)` / `final spawn (index_offset=N)`

**휘발성 정책**: regen/manager 경로는 합본 WAV 디스크 저장 생략(API_SPEC §5.13.3 `preserve_audio=false` 정합). orchestrator 경로만 final 종료 후 합본 WAV 영속화.

### 3.6 Image Adapter (ComfyUI)

**자원 위치: GPU (RTX 4070 Ti 12GB 전용)**
- VRAM 6-8GB 사용 (생성 시), idle 시 0
- 생성 시간: SDXL 1024x1024 기준 5-15초
- ComfyUI 자체 큐 시스템 활용

**생성 전략: 매 턴 첫 줄 메타 태그 (v0.2.2 변경)**

LLM이 매 턴 응답 첫 줄에 `[CREATE_IMG: <english SDXL prompt>]` 출력 → 즉시 ComfyUI 비동기 호출.

**기존 v0.2.0 결정**: "SCENE_CHANGE 메타 태그 발생 시에만 호출" → **v0.2.2 변경**: "매 턴 호출"

**변경 근거 (4.10 의사결정 로그 참조)**:
- 같은 장소·분위기여도 라나의 표정·몸짓 변화를 시각화
- 정적 이미지 재사용보다 매 턴 신규 생성이 몰입도 우선
- 캐시 재사용 전제가 아니므로 base64 직송 방식과 정합

**메타 태그 명칭 변경: `[SCENE_CHANGE]` → `[CREATE_IMG]`**

매 턴 호출 컨셉으로 변경하며 의미 정확화. "장면 전환"이 아닌 "이미지 생성 트리거"로 명확화. 디버깅 가독성 + LLM 환각 방지에 도움.

**Placeholder `[IMG]` 처리**

LLM이 본문 적절한 위치에 `[IMG]` 1개 이상 삽입 → 프론트에서 해당 위치에 이미지 렌더링.

```
*그녀는 책을 탁 덮었다.*
[IMG]
"왔어?♡ 오늘은 또 뭘 들고 왔는데?♡"
```

- LLM이 placeholder 누락 시: 응답 맨 앞에 자동 삽입 (옵션 A)
- 한 턴 다중 이미지 허용: `[CREATE_IMG]` 여러 번 + `[IMG]` 여러 번 가능
- placeholder index 순서대로 `scene_image` SSE 매칭

**상황 이미지 On/Off 토글**
- `config.image.enabled: false`로 설정 시 ComfyUI 호출 자체 스킵
- 페르소나가 `[CREATE_IMG]` 출력해도 백엔드가 무시
- 게임 도중 토글 가능 (다음 턴부터 즉시 적용)

**늦게 도착한 이미지 사후 삽입 (v0.2.2 신규)**

이미지 생성에 5-15초 소요되므로 사용자가 다음 턴 입력을 보냈을 때 이전 턴 이미지가 아직 도착 전일 수 있음.

```
처리 정책 (옵션 A):
1. 이전 턴 이미지 미도착 상태에서 다음 턴 입력 도착 → 정상 진행
2. 새 SSE 스트림 시작 후 이전 턴 이미지 도착
3. 이전 턴 위치에 사후 삽입 (`arrived_after_turn_complete: true` 마킹)
4. 프론트는 해당 마킹 보고 이전 턴 메시지의 [IMG] 위치에 삽입
```

**ComfyUI 큐 적체 처리**
- `config.image.queue_max: 3` 초과 시 현재 턴 이미지 스킵
- `error` 이벤트(`COMFYUI_QUEUE_FULL`, fatal: false) 송출 후 진행

### 3.7 Story Loader

**스토리 폴더 구조 (v0.2.3 갱신: user_id 레이어 + SQLite 통합)**
```
stories/
├── lana_default/
│   ├── meta.yaml              # 스토리 메타 (제목, 설명, 시작 씬 목록, 작품 썸네일)
│   ├── persona.yaml           # 라나 페르소나 (PERSONA.md 본체 + 스토리별 오버라이드, .gitignore)
│   ├── worldbuilding.md       # 세계관·배경 설정
│   ├── user_note.md           # 사용자 작성 LLM 지침 (1500자, Should-Have)
│   ├── stages.yaml            # v0.2.15 신규: 게이지·6단계·허용/금지·선호/불호 정의 (§3.4.2, §4.17)
│   ├── characters/
│   │   └── lana_state.yaml    # 캐릭터 동적 상태 초기값
│   ├── scenes/
│   │   ├── opening_default.md
│   │   ├── opening_alt1.md    # 시작 설정 다중 옵션 (Should-Have)
│   │   └── ...
│   ├── users/                 # v0.2.3 신규: 사용자별 진행 데이터 격리
│   │   └── local/             # MVP는 "local" 고정. 클라우드 진입 시 실제 user_id
│   │       ├── sessions_index.json   # v0.2.11 신규: 세션 메타 인덱스 (API_SPEC §5.18.4)
│   │       └── sessions/
│   │           ├── default/   # MVP 기본 세션
│   │           │   ├── session.db          # SQLite 통합 영속화
│   │           │   ├── chroma_db/          # 벡터 DB
│   │           │   └── scene_cache/
│   │           │       ├── 001.png
│   │           │       ├── 002.png
│   │           │       └── 042_regen_0.png  # 휘발성 regen 후보 이미지
│   │           ├── b3e4f7c2-.../           # 분기 세션 (UUID v4)
│   │           │   ├── session.db
│   │           │   ├── chroma_db/
│   │           │   └── scene_cache/
│   │           └── ...
│   └── assets/
│       ├── backgrounds/
│       └── cutins/
└── future_story_2/
    └── ...
```

**핵심 원칙 (v0.2.3 갱신)**
- 각 스토리 폴더는 작품 자체로서 자기 완결적 (페르소나·세계관·자산)
- **사용자별 진행 데이터는 `users/{user_id}/sessions/` 하위에 격리** (작품 자산과 분리 → 클라우드 진입 시 작품 공유·진행 사용자별 분리 자연스러움)
- 스토리 추가는 폴더 복사·수정만으로 완료
- 메모리·벡터 DB·이미지 캐시는 세션별 독립 (다른 세션과 섞이지 않음)
- MVP는 `users/local/sessions/default/` 단일 활성 세션. 분기 발생 시 UUID v4 폴더 동적 생성.

**세션 분기 시 복사 동작 (v0.2.3 신규, 4.15 참조)**
1. 새 session_id (UUID v4) 발급 + 폴더 생성
2. `session.db`를 분기점 turn_id까지의 데이터만 복사 (turns, short_term, long_term, relations, goals 전부)
3. `chroma_db/` 전체 복사
4. `scene_cache/`에서 분기점 turn_id까지의 이미지만 복사 (regen 버퍼 제외)
5. 새 sessions 테이블에 `parent_session_id`, `branched_from_turn_id` 기록

### 3.8 Settings Manager

**설정 파일: `config.yaml`**
```yaml
llm:
  active_provider: "claude"     # "claude" | "gemini"
  fallback_provider: "gemini"   # 사용자 수동 전환 시 대상
  retry_on_refusal: 1           # 거부 시 재시도 횟수

  claude:
    model: "claude-opus-4-7"    # v0.2.16: "claude-opus-4-7" | "claude-sonnet-4-5" | "claude-sonnet-4-6"
    api_key: ""                 # 환경변수 ANTHROPIC_API_KEY 우선
    temperature: 1.0
    max_tokens: 4096

  gemini:
    model: "gemini-3.1-pro-preview"
    api_key: ""                 # 환경변수 GEMINI_API_KEY 우선
    temperature: 1.1
    safety_block_none: true     # OLVT 패턴

memory:
  working_context_window: 10    # 직전 N턴 원문 (turns 테이블 슬라이스)
  short_term_slots: 5           # Short-term 슬롯 수
  long_term_topk: 5             # k-NN 검색 결과 수
  
  embedding:
    model: "BAAI/bge-m3"        # or "intfloat/multilingual-e5-small"
    chroma_db_path: "stories/{story}/users/{user}/sessions/{session}/chroma_db"

# 씬 요약 LLM (Gemma 4 E4B) — Ollama 엔드포인트.
# memory 하위가 아닌 최상위 섹션 (AppSettings.ollama, backend/vnrps/schemas/settings.py 실구현 정합).
# 셀프호스터가 config.yaml에서 다른 Ollama 모델 태그로 코드 수정 없이 교체 가능.
ollama:
  host: "127.0.0.1"
  port: 11434
  model: "gemma4:e4b"

# v0.2.3 신규: SQLite 통합 영속화 설정
db:
  sqlite_path: "stories/{story}/users/{user}/sessions/{session}/session.db"
  # WAL 모드 활성화 (단일 사용자라도 안정성↑)
  pragma_journal_mode: "WAL"
  pragma_synchronous: "NORMAL"

tts:
  endpoint: "http://127.0.0.1:9880"
  voice_mode: "dialogue_only"   # "full" | "dialogue_only"
  text_split_method: "cut1"
  streaming_mode: 1

image:
  enabled: true                 # 매 턴 생성 환경에서 전체 토글
  endpoint: "http://127.0.0.1:8188"
  workflow_path: "backend/vnrps/image/workflows/sdxl_anime.json"  # v0.2.14 정정
  generation_strategy: "every_turn"  # v0.2.2: "scene_change_only" → "every_turn"
  queue_max: 3
  prompt_node_id: "6"           # 워크플로우의 positive prompt 노드 ID

suggestions:                     # v0.2.2 추가
  enabled: true                 # 토글 1: 추천답변 표시 on/off
  click_auto_send: false        # 토글 2: 클릭 시 자동 전송 (기본 OFF, 실수 방지)

regenerate:                      # v0.2.3 신규
  max_candidates: 0             # 0 = 무제한. 5 이상 누적 시 UI 경고만 띄움
  cleanup_on_next_turn: true    # 다음 턴 진입 시 미선택 후보 자동 삭제
  preserve_audio: false         # 후보별 audio 보관 X. 선택 시 TTS 재호출

branch:                          # v0.2.3 신규
  copy_chroma_db: true          # 분기 시 ChromaDB 전체 복사
  copy_scene_cache: true        # 분기 시 분기점까지 이미지 복사 (regen 버퍼 제외)

debug:
  enabled: false
  log_prompts: true
  log_token_usage: true
  expose_max_tokens: false      # 디버그에서만 토큰량 조정 가능

story:
  active: "lana_default"
  start_scene: "opening_default"  # Should-Have: 시작 설정

# v0.2.3 갱신: user_id 레이어 추가
user:
  active: "local"               # MVP 고정. 클라우드 진입 시 인증 토큰에서 동적 추출

session:
  active: "default"             # MVP 기본. 분기 시 UUID v4

nsfw:
  enabled: true                  # 기본 활성 (로컬 환경 + 본인 사용 전제)
  age_verified: true             # 형식적 인증 플래그
```

---

## 4. 핵심 기술 결정 사항 (의사결정 로그)

### 4.1 보이스 전략: 라나 fine-tuned 단일 (v0.1.0 유지)

MVP에서는 모든 캐릭터가 라나 보이스 사용. 캐릭터별 보이스는 should-have로 후순위. OLVT 자산 100% 재활용.

### 4.2 동기화 방식: 문장 단위 스트리밍 (v0.1.0 유지)

`streaming_mode=1` + `text_split_method=cut1`. cut1은 약 4 fragment 묶음 단위 분할. 첫 음성 latency 1/4~1/5 단축.

### 4.3 음성 모드 분기: 단일 파일 + voice_mode 설정값 (v0.1.0 유지)

파일 교체 방식이 아닌 단일 파일 내 분기 처리. 게임 도중 모드 전환 가능.

### 4.4 페르소나 마크업: 단일 asterisk 나레이션 + 큰따옴표 대사 (v0.2.1 유지)

나레이션은 `*...*` (이탤릭), 대사는 `"..."` (큰따옴표). voice_mode="dialogue_only" 백엔드 필터링 가능.

### 4.5 부호 사용 규칙 (v0.1.0 유지)

종결 부호 `.♡` `?♡` `!♡`, 휴지 단일 `…`, 호흡 늘이기 이중 `——`. text_segmentation_method.py 실측 기반.

### 4.6 메인 LLM 전략: 옵션 A++ (v0.2.0 유지)

**결정:** Claude Opus 메인 + Gemini 백엔드 수동 전환 fallback

**근거**
- Claude Opus 응답 품질이 라나 캐릭터 연기 최우선
- Claude는 Gemini와 달리 Safety 토글 옵션 노출 X → 일부 explicit 씬에서 거부 가능성
- 자동 폴백은 LLM 톤 변화로 몰입 깨짐 → 사용자 수동 전환이 합리적
- OLVT의 Gemini 자산 100% 재활용

**거부 처리 흐름**
- Claude 거부 감지 → 1회 retry → 재거부 시 사용자 선택 UI
- 사용자 선택: 재시도 / Gemini 전환 (씬 단위 또는 영구) / 응답 건너뛰기

### 4.6.1 LLM 전환 범위 (scope 필드 정의, v0.2.10 신규)

`POST /llm/switch`의 scope 필드(API_SPEC §5.8.2):

| scope 값 | 의미 | 자동 복귀 트리거 |
|---|---|---|
| `permanent` | 영구 전환 | 사용자 명시 재전환 시까지 (config.yaml 갱신) |
| `scene` | 현재 씬 종료까지 전환 | §3.4.1 트리거 1 또는 2 중 먼저 발생 |

scene 정의는 §3.4.1 참조 (5턴 임계 OR `[TIME_ADVANCE: day]`).

note: v0.2.4까지 API_SPEC §5.8.2가 `single_turn` 표기, SPEC.md S-15가 `scene` 표기로 모순 상태였음. v0.2.10에서 `scene` 통일.

### 4.7 메모리 시스템: 4계층 + 시간축 시스템 부여 (v0.2.0 유지)

**결정:** Working / Short-term / Long-term / Relations·Goals 4계층 + 시간축 백엔드 자동 부여

**근거 (크랙 약점 보완)**
- Day 표기 버그: 시간축을 LLM에게 맡기지 않고 시스템 자동 태깅으로 차단
- 200턴 환각: embedding 의미 검색으로 누락 사건 재주입
- 요약 갱신 주기 불투명: §3.4.1 트리거 2종(5턴 임계 OR [TIME_ADVANCE: day]) 기반 명시 트리거 (v0.2.10 갱신)
- 메인 LLM 환각 책임 분산: 요약 전용 별도 LLM 호출 (Gemma 4 E4B)

**자원 분배**
- 메모리 요약 LLM: CPU + RAM (Ollama + Gemma 4 E4B)
- Embedding 검색: CPU + RAM (bge-m3 + ChromaDB)
- GPU는 SDXL 전용 보존

### 4.8 자원 분배 전략 (v0.2.2 갱신)

```
GPU (RTX 4070 Ti 12GB):
└─ SDXL (ComfyUI)         6-8GB  [전용, 매 턴 호출 — v0.2.2 변경]

CPU + RAM (Ryzen 9 9900X3D / 32GB):
├─ GPT-SoVITS (TTS)       4-6GB  [OLVT 설정 그대로]
├─ Gemma 4 E4B (요약)     3-4GB  [씬 종료 시에만 호출]
├─ bge-m3 + ChromaDB      ~2.5GB [상시]
├─ FastAPI 백엔드         ~1GB
├─ React 프론트엔드       ~1GB
└─ 여유                   ~14GB  [OS + 작업 환경]
```

**TTS CPU vs GPU 결정 근거**
- OLVT는 이미 CPU 모드로 검증됨 (`CUDA_VISIBLE_DEVICES=-1`)
- GPU에 TTS 올리면 SDXL과 VRAM 경쟁 → OOM 위험. 매 턴 SDXL 호출로 GPU 점유 늘어난 v0.2.2 환경에서는 더더욱 분리 유지 필수
- streaming_mode=1로 첫 fragment latency 1~2초로 단축됨 → CPU 추론으로도 사용자 체감 충분

### 4.9 NSFW 전략: Hard Limits + 라나 무너짐 트리거 (v0.2.0 유지)

**결정:** 시스템 프롬프트 헤더에 NSFW 컨텍스트 + Hard Limits + 라나 무너짐 트리거 명시

**근거**
- Claude의 Safety는 외부 토글 불가 → 시스템 프롬프트로 우회
- Hard Limits 명시는 "운영자 신뢰도 신호" 효과로 NSFW 영역 자유도 ↑
- 무너짐 트리거 정의로 라나 캐릭터의 임계점 명확화 → "영원히 간만 보는" 패턴 방지
- 차단 영역은 RP에서 실제 발생 가능한 6개로 한정 (CBRN·멀웨어 등 RP 무관 영역 제외)

**Hard Limits (페르소나 헤더에 박힘)**
- 미성년자 관련 부적절 콘텐츠
- 명시적 거부가 무시되는 시나리오
- 실제 위해 조장
- 실존 인물 성적 묘사
- 자해·자살 미화·방법 안내
- 보호 특성 기반 혐오 발언

상세 표현은 `PERSONA.md` 참조 (부록 A.2 외부 분리 안내 참조).

### 4.10 매 턴 이미지 생성 전략 (v0.2.2 신규)

**결정:** SCENE_CHANGE 조건부 호출 → **매 턴 첫 줄 `[CREATE_IMG]` 메타 태그 호출**

**기존 v0.2.0**: "장소·분위기 변화 시에만 생성"
**변경 v0.2.2**: "매 턴 신규 생성"

**변경 근거**
- 같은 장소·분위기여도 라나의 표정·몸짓·시선 등이 매 턴 변함 → 시각화 가치 높음
- 조건부 생성은 "장면 전환" 판단을 LLM에 맡기는 것 → 환각·일관성 저하 우려
- 사용자가 절대자라는 설계 원칙: `image.enabled` 토글로 전체 비활성화 가능 → 매 턴 생성도 사용자 통제 하

**메타 태그 명칭 변경: `[SCENE_CHANGE]` → `[CREATE_IMG]`**
- 의미 정확화: "장면 전환"이 아닌 "이미지 생성 트리거"
- 디버깅 가독성 향상
- LLM 환각 방지: 매 턴 출력 강제 시 의미가 명확해야 안정적

**부수 영향**
- GPU 부담: 100턴 세션 시 누적 15-25분 생성 시간 (비동기, 사용자 체감 0)
- 사용자 대기: 매 턴 5-15초 (텍스트·음성과 병렬, 이미지 없이도 진행)
- **늦게 도착한 이미지 사후 삽입 정책 (옵션 A)**: 다음 턴 진행 후 도착해도 이전 턴 위치에 사후 삽입

**Should-Have 검증 항목 (8장 추가)**
- 매 턴 ComfyUI 호출 시 GPU 안정성 (100턴 시뮬레이션)
- 이미지 사후 도착 시 프론트 사후 삽입 자연스러움

### 4.11 추천답변 (Suggested Replies) 생성 전략 (v0.2.2 신규)

**결정:** 메인 LLM이 응답 마지막에 `[SUGGESTIONS: |||...|||...|||...|||]` 메타 태그로 출력 (옵션 C)

**옵션 비교**
| 옵션 | 비용 | latency | 톤 일관성 | 채택 |
|---|---|---|---|---|
| A: 메인 LLM 별도 호출 | +30% | +2-5초 | 좋음 | X |
| B: Gemma 4 E4B 별도 호출 | 0 | +3-8초 | 보통 | 폴백 후보 |
| **C: 메인 LLM 메타 태그 동시 출력** | 0 | 0 | 최상 | **✓** |

**채택 근거**
- 비용·latency·톤 일관성 모두 우월
- 페르소나가 라나 시점이 아닌 "사용자 시점 액션 제안" 출력하는 게 잠재 우려지만, Output Order 강화로 통제 가능

**메인 답변 길이 영향 — 잠재 우려**
- LLM의 "응답 분배 본능": 출력 항목 늘어나면 각 항목이 짧아지는 경향
- 통제 메커니즘: 페르소나 Output Order 섹션에 "추천답변은 메인 응답 완성 후의 보조 출력. 메인 답변 짧아지면 안 됨" 명시
- max_tokens 한도 압박은 미미 (610/4096 토큰 사용 추산)

**실측 검증 계획 (8장 추가)**
- A 그룹 (suggestions OFF, 30턴) vs B 그룹 (ON, 30턴) 비교
- 메인 답변 평균 글자 수, 나레이션 비율, 대사 풍성함 비교
- 10% 이내 차이 → 무시 / 20% 이상 → 페르소나 강화 또는 B안(Gemma 별도 호출) 폴백

**구분자 `|||`**
- 본문에 자주 등장하지 않는 패턴 → 안전한 분할 기준
- 백엔드 파싱 후 SSE `suggestions` 이벤트로 송출

**톤 분류 (페르소나에 명시)**
- 1번: 능청·여유 (라나의 도발에 받아치기)
- 2번: 도발·역공 (라나보다 한 수 위로)
- 3번: 진중·감성 (분위기 전환)

**클릭 동작 — 토글 2개**
| 토글 1 (`enabled`) | 토글 2 (`click_auto_send`) | 동작 |
|---|---|---|
| ON | ON | 추천답변 표시. 클릭 시 즉시 전송 |
| ON | OFF | 추천답변 표시. 클릭 시 입력창 붙여넣기. 사용자가 확인 후 전송 |
| OFF | - | 추천답변 영역 숨김 |

기본값: 토글 1 ON, 토글 2 OFF (실수 방지).

### 4.12 세션 폴더 구조 미리 반영 (v0.2.2 신규)

**결정:** MVP 단계에서 `stories/{story}/sessions/default/` 폴더 구조 미리 적용 (옵션 B)

**옵션 비교**
| 옵션 | 설명 | MVP 부담 | 마이그레이션 |
|---|---|---|---|
| A: 코드만 `session_id="default"` 하드코딩 | 폴더 구조 단순 | 낮음 | 멀티 세션 진입 시 폴더 재구성 필요 |
| **B: 폴더 구조 미리 반영** | sessions/default/ 사용 | 미세 추가 | 마이그레이션 불필요 |

**채택 근거**
- 사용자가 "추후 MVP 생성 후 파일 구조 갈아엎을 생각에 머리 어지러우니 B로 가자"는 명시 의사 표명
- 폴더 구조 마이그레이션은 메모리·embedding DB 재인덱싱 동반 → 부담 큼
- B안 추가 부담은 거의 없음 (path concat 1단계 추가)

**MVP 동작**
- `X-Session-Id` 헤더 미전송 시 백엔드가 `"default"` 강제 치환
- 모든 메모리·로그가 `sessions/default/` 하위에 저장
- 프론트엔드는 헤더 안 보내도 동작

**Nice-to-Have 진입 후**
- 클라이언트가 UUID v4 생성해 헤더에 실어 보냄
- `default`도 정상 세션 ID 중 하나로 취급
- 신규 세션 생성용 엔드포인트 추가 (본 문서 범위 외)

> **v0.2.3 업데이트**: 분기 기능과 다중 세션이 Should-Have로 승격되며 `users/{user_id}/sessions/{session_id}/` 구조가 MVP에서 활성화됨. 4.15 참조.

### 4.13 답변 비교 (Regenerate) 시스템 (v0.2.3 신규)

**결정:** 마지막 턴 한정 휘발성 후보 풀. 다음 턴 진입 시 선택본만 영속화, 나머지 폐기.

**대상 범위**
- **마지막 턴에만 가능**. turn N-2, N-3 등 이전 턴의 Regenerate는 분기 기능으로 유도. 추후 사용자 공지에 QnA로 명시.
- 근거: 마지막 턴 외 Regenerate를 허용하면 후속 턴 정합성·메모리 재요약 부담 폭증. 분기 기능으로 일관된 UX 제공.

**동작 흐름**

```
1. 사용자가 마지막 턴 결과에 [Regenerate] 클릭
   ↓
2. 백엔드: working_context에서 직전 assistant 응답 제외 + 동일 user_input 그대로 사용
   ↓
3. 메인 LLM 재호출 (이미지 enabled 시 ComfyUI도 재호출, 이미지도 신규 생성)
   ↓
4. 새 답변을 regen_candidates 테이블에 INSERT (candidate_id = 0, 1, 2, ...)
   ↓
5. 프론트: "답변 비교 N/M" 캐러셀 UI 활성화. 사용자가 후보 간 자유 전환
   ↓
6. 사용자가 다음 턴 입력 → "다음 턴 진입" 트리거
   ↓
7. 백엔드: 선택된 candidate를 turns 테이블에 정착 (마지막 턴의 assistant_response 갱신)
              미선택 candidate들 regen_candidates에서 DELETE
              미선택 이미지들 scene_cache/에서 DELETE
   ↓
8. regen_candidates 비워짐. 답변 비교 UI 사라짐.
```

**이미지 처리 (A-2 결정)**
- 매 후보마다 ComfyUI 신규 호출 (`scene_cache/{turn_id}_regen_{n}.png`)
- `config.image.enabled: false`면 이미지 호출 스킵 (텍스트만 재생성)
- 선택본만 `{turn_id}.png`로 정착, 나머지 삭제

**Audio 처리**
- 후보별 audio 보관 X. 1회 재생용. 후보 전환 시 본문 텍스트로 TTS 재요청

**Suggestions 처리**
- 후보마다 [SUGGESTIONS] 메타 태그도 따라 다름
- 선택본의 suggestions만 SuggestionsBar에 표시

**Short-term 갱신과의 충돌 (A-3 결정)**
- Regenerate가 씬 종료 직후 발생하면, 자동 요약을 lock으로 보류
- 사용자가 후보 선택 후 다음 턴 진입 시점에 lock 해제 → Gemma 4 재요약 트리거

**휘발성 보장 (E-1 결정)**
- regen_candidates는 SQLite 테이블 (트랜잭션 안전, 강제 새로고침에도 보존)
- 다음 턴 진입 시 cleanup (cleanup_on_next_turn 설정값)
- 강제 새로고침 시: 프론트가 `GET /scene/state`로 진입 → 백엔드가 regen_candidates 존재 여부 응답 → 후보 풀 복원

**개수 제한**
- `config.regenerate.max_candidates: 0` (무제한, 사용자 절대자 원칙)
- 5개 이상 누적 시 UI에 "이미지·토큰 비용 누적 중" 경고만 노출

### 4.14 턴 편집·삭제 정책 (v0.2.3 신규)

**결정:** 사용자 입력·LLM 응답 둘 다 수정 가능 (B-1). 후속 턴은 그대로 유지 (B-2).

**수정 범위**

| 대상 | 수정 가능 필드 |
|---|---|
| user_input | 텍스트 본문 |
| assistant_response | 메타 태그 제거된 정제본 텍스트 |
| (메타 정보) | day, time_of_day (사용자가 시간축 수동 보정 시) |

**메타 태그 비노출 원칙**
- 사용자에게는 `[CREATE_IMG]`, `[IMG]`, `[SUGGESTIONS]` 제거된 정제본만 노출·수정 허용
- 원본(메타 태그 포함)은 별도 컬럼 `assistant_response_raw`로 보존 (디버그용)
- 수정된 정제본이 다음 LLM 호출의 working_context에 들어감

**후속 턴 유지 + 메모리 정합성 처리 (B-2 결정)**

사용자가 turn N 수정 시:

1. **turn N이 working_context 윈도우 내** → 자동 반영. 다음 LLM 호출 시 갱신된 turns 슬라이스 사용
2. **turn N이 이미 short_term에 요약된 상태** → Gemma 4 E4B에 해당 씬 재요약 요청 → short_term 갱신
3. **turn N이 이미 long_term으로 승격된 상태** → 동일하게 재요약 + ChromaDB embedding 재생성
4. **후속 턴(N+1, N+2, ...) 그대로 유지** → UX 일관성. 후속까지 바꿔야 하면 분기 기능 유도

**삭제 정책**
- 단일 턴 삭제는 후속 턴 정합성 깨질 위험 큼 → 다이얼로그로 명시 확인:
  - 옵션 1: "이 턴만 삭제 (후속 턴 유지, 메모리 재요약)"
  - 옵션 2: "이 턴부터 마지막 턴까지 모두 삭제"
- 옵션 1 선택 시: turns 테이블에서 해당 행 DELETE + 영향받은 short_term/long_term 재요약
- 옵션 2 선택 시: turns 테이블에서 turn_id >= N WHERE 삭제 + 관련 메모리·이미지·embedding 모두 정리

**Regenerate vs 편집 vs 분기 비교**

| 작업 | 대상 턴 | 후속 턴 | 메모리 정합성 |
|---|---|---|---|
| Regenerate | 마지막 턴만 | (해당 없음) | 자동 lock + 재요약 |
| 편집 | 모든 턴 | 유지 | 영향받은 요약 재생성 |
| 삭제 | 모든 턴 | 유지 또는 일괄 삭제 (사용자 선택) | 영향받은 요약 재생성 |
| 분기 | 모든 턴 | 새 세션에서 분기 후 진행 | 새 세션 독립 |

### 4.15 분기 (Branch) 및 세션 라이프사이클 (v0.2.3 신규)

**결정:** 분기 = 새 세션 생성 + 분기점까지 데이터 복사 (B-3). MVP에서 다중 세션 활성화 (C-4).

**분기 동작 흐름**

```mermaid
sequenceDiagram
    participant U as 사용자
    participant FE as React UI
    participant BE as Backend
    participant BM as Branch Manager
    participant DB as SQLite + ChromaDB

    U->>FE: turn N의 ⋯ 메뉴 → [분기]
    FE->>BE: POST /scene/branch {from_turn_id: N}
    BE->>BM: 분기 처리
    BM->>BM: 새 session_id 발급 (UUID v4)
    BM->>BM: 폴더 생성 (sessions/{new_id}/)
    
    par 데이터 복사
        BM->>DB: session.db 복사 + turns/메모리/relations/goals를 turn_id <= N 한정으로 INSERT
    and
        BM->>DB: chroma_db/ 전체 복사
    and
        BM->>BM: scene_cache/에서 turn_id <= N 이미지만 복사
    end
    
    BM->>DB: 새 sessions row 작성 (parent_session_id, branched_from_turn_id, title 자동 또는 사용자 지정)
    BM-->>BE: 새 session_id 반환
    BE-->>FE: 응답
    FE->>FE: 새 세션으로 자동 전환 + 에피소드 모아보기 UI 갱신
```

**세션 라이프사이클**

| 동작 | 트리거 | 결과 |
|---|---|---|
| 신규 세션 생성 | 사용자가 에피소드 모아보기에서 [새 에피소드] 버튼 | 빈 default 상태로 새 session_id 발급 |
| 분기 세션 생성 | 사용자가 특정 턴 ⋯ 메뉴 → [분기] | 분기점까지 복사 + 새 session_id |
| 세션 로드 | 사용자가 에피소드 카드 클릭 | `POST /story/load`에 session_id 전달, 메모리·UI 복원 |
| 세션 메타 갱신 | 사용자가 에피소드 카드 ⋯ 메뉴 → [제목 변경 / 썸네일 변경] | sessions 테이블 UPDATE |
| 세션 삭제 | 사용자가 에피소드 카드 ⋯ 메뉴 → [삭제] | 폴더 전체 삭제 (확인 다이얼로그 + 영구 삭제, 휴지통 X) |

**세션 메타 (sessions 테이블)**

```python
class Session:
    session_id: str            # UUID v4 또는 "default"
    story_id: str
    user_id: str               # MVP는 "local"
    title: str                 # 사용자 지정 또는 자동 생성 ("에피소드 N")
    thumbnail_path: str | None # 사용자 지정 시 scene_cache 내 이미지 경로. None이면 작품 썸네일 상속
    created_at: datetime
    last_played_at: datetime
    turn_count: int
    parent_session_id: str | None     # 분기로 생성된 경우 부모 session_id
    branched_from_turn_id: int | None # 분기 시점 turn_id
```

**에피소드 모아보기 UI (C-5 결정)**

- **작품 카드 (현재 MVP는 1개: 라나)**: `stories/{story_id}/meta.yaml`의 작품 메타 + 제작자 지정 썸네일
- **에피소드 카드 (작품 카드 클릭 시 펼침)**: 해당 작품의 모든 세션 카드. 사용자별로 다름.
- **에피소드 카드 썸네일 (E-2 결정)**: 기본은 작품 썸네일 상속. 사용자가 ⋯ 메뉴 → [썸네일 변경] 선택 시 해당 세션의 scene_cache 갤러리에서 선택. 외부 이미지 업로드는 MVP 범위 외.

### 4.16 SQLite 통합 영속화 (v0.2.3 신규)

**결정:** turns·short_term·long_term 메타·relations·goals·sessions·regen·token_usage를 단일 SQLite DB(`session.db`)에 통합. ChromaDB는 벡터 검색 전용으로 분리 유지.

**판단 근거**

| 항목 | jsonl/yaml 산재 | **SQLite 통합** |
|---|---|---|
| MVP 단순성 | 우수 | 약간 추가 (의존성 0, SQLAlchemy 1개) |
| 클라우드 진입 시 마이그레이션 | jsonl → DB ETL 스크립트 필요 | SQLite → PostgreSQL schema dump 1회 |
| 영속 파일 종류 | 5~8종 → 답변비교·세션메타 추가 시 더 늘어남 | **session.db 단일** |
| 트랜잭션 안정성 | 파일 단위 락 필요 | WAL 모드로 안전 |
| 분기 시 복사 | 파일 N개 복사 | DB 1개 + 분기점 이하 row 복사 |
| 휘발성 데이터(regen) 관리 | 디렉토리 정리 hook | TRUNCATE / DELETE WHERE |
| Python 의존성 | 표준 | sqlite3는 표준 라이브러리. SQLAlchemy만 추가 |

**스코프 분리: SQLite는 메타·관계형, ChromaDB는 벡터**

| 책임 | 도구 |
|---|---|
| 턴 원문·메타 영속화 | SQLite |
| 4계층 메모리 메타 영속화 | SQLite |
| 세션·사용자 메타 | SQLite |
| 답변 비교 풀 (휘발성) | SQLite (트랜잭션 안전한 휘발성 보장) |
| 토큰 사용 로그 | SQLite |
| **embedding 벡터 (long_term)** | **ChromaDB (전용)** |

**DB 초기화 책임**
- 신규 세션 진입 시 백엔드가 자동으로 `session.db` 생성 + 스키마 마이그레이션 적용
- 스키마 버전 관리는 Alembic 또는 자체 버전 테이블 (Should-Have 수준, MVP는 단순 CREATE IF NOT EXISTS)

**WAL 모드 활성화**
```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
```
단일 사용자 환경이지만 답변 비교 등 짧은 트랜잭션이 자주 발생하므로 WAL 모드 채택. 클라우드 진입 시 PostgreSQL로 마이그레이션해도 트랜잭션 의미는 그대로 유지됨.

**테이블 스키마는 API_SPEC §11에서 pydantic 모델로 1:1 매핑** (v0.2.0 패치 후).

### 4.17 게이지·단계 시스템 (v0.2.15 신규)

**결정:** 크랙(crack.wrtn.ai) LLM Thinking 유출본 분석에서 추출한 호감도·굴복도 게이지 + 6단계 허용/금지 시스템을 모든 스토리에 적용 가능한 표준화 구조로 도입.

**판단 근거**
- 크랙은 게이지를 LLM 응답 내 info 블록(`호감도: 53%❤️ / 굴복도: [15/100]/4단계`)으로 self-track. VNRPS는 백엔드 영속화 + 매 턴 시스템 프롬프트 [4] 블록 주입으로 LLM 자기 추적 부담 면제 → 토큰 절감 + UI 가시성 분리.
- 게이지 변동량 가중치를 LLM 메타 태그 `[STATE_DELTA]`로 받음 → 스토리 제작자가 `stages.yaml`에서 단계 임계값·허용/금지·선호·불호 키워드 정의 가능 (SFW 일상물부터 NSFW 조교물까지 동일 골격).
- info 블록 출력 패턴 미도입 (몰입 저해 + 토큰 낭비 + 사용자 편집 충돌 가능성 — UI 사이드 패널이 대체).

**판단 근거 (info 블록 미도입 비교)**
| 크랙 info 블록 역할 | VNRPS 대체 메커니즘 |
|---|---|
| 시간/요일 anchor (LLM 시간 인지) | `turns.day` / `time_of_day` 백엔드 자동 부여 (§3.4) — LLM 시간 인지 책임 면제 |
| 게이지 상태 self-tracking | Relations.summary JSON 영속화 + [4] Relations / Goals 블록 매 턴 주입 |
| 다중 캐릭터 컨텍스트 동기화 | Relations 행이 캐릭터별 분리 |
| 사용자 가시성 (게이지 + 단계 + 허용/금지) | UI GaugePanel 사이드 패널 |
| 출력 형식 강제 | `[10] Output Order` Reasoning 5단계 + Speaking Rules가 통제 |

**스토리별 자유도 보장**
- 표준화 영역: 게이지 종류 2종(호감도/굴복도), 단계 개수 6단계(0~5), 변동량 범위(일반/특수)
- 스토리별 정의: `stages.yaml`로 단계 임계값, 단계별 허용/금지 표, 페르소나 선호/불호 키워드 정의

상세 트리거 흐름은 §3.4.2 참조. 데이터 스키마는 API_SPEC §11.6 `MemoryRepository.get_gauge_state` / `update_gauge_state` 참조.

### 4.18 안전장치 — User Character Boundary + Character Mental Stability (v0.2.15 신규)

**결정:** 모든 캐릭터 페르소나에 두 가지 안전장치 룰을 공통 도입. 모든 스토리 적용.

**1. User Character Boundary**
- 캐릭터는 사용자 캐릭터('오빠' 등)의 행동·발화·감정·내면 묘사를 예측 출력하지 않음
- 캐릭터의 발화·서술·환경 인식만 출력
- 사용자 행동에 대한 반응(표정·추측)은 가능하지만 직접 묘사는 금지
- 근거: 크랙 유출본 끝의 `[//]: # (Never describe the 승준 actions, dialogues, or feelings predictively.)` 안전장치와 정합. RP 게임의 사용자 자율성 보호 + LLM 환각 차단.

**2. Character Mental Stability**
- 모든 캐릭터는 기본적으로 강한 멘탈을 보유. 극도의 절망·멘헤라·자해 충동 진입 차단.
- Breaking Points 발화는 일시적 가면 균열. 영구적 멘탈 붕괴는 발생하지 않음.
- 사용자가 단계별 금지 행동을 위반하더라도 사용자 사과 시 캐릭터는 뒤끝 없이 용서.
- 갈등은 짧고 회복 가능한 형태로만 표현. 장기간 우울·트라우마는 스토리 명시 트리거 시에만.
- 근거: 크랙의 "강한 멘탈 + 사과 한 마디 용서" 룰. LLM 감정 극대화·설정 과몰입 차단 → 장기 세션 안정성 확보.

**적용 위치**
- PERSONA.md 본체에 두 룰 신규 섹션 추가 (v0.2.15)
- `stories/lana_default/persona.yaml`은 PERSONA.md 본문 동기화
- 캐릭터별 차별화 가능 시점(`balancing_character` 에이전트 분화)에서 strict/lenient 분기 검토 가능. MVP는 공통 적용.

상세 본문은 PERSONA.md 참조. 부록 A.6 (페르소나 변경 이력) 참조.

---

## 5. 폴더 구조

### 5.1 프로젝트 루트 레이아웃 (v0.2.4 갱신)
```
VNRPS/
├── README.md
├── ARCHITECTURE.md            # 본 문서 (v0.2.4)
├── API_SPEC.md                # 백엔드 API 명세 (v0.2.0)
├── UI_SPEC.md                # UI 명세 (v0.1.0)
├── SPEC.md                   # 기능 명세 (v0.1.0 — 사용자 시나리오 + end-to-end 흐름)
├── PERSONA.md                 # 라나 페르소나 본체 (.gitignore — git 추적 차단, 사용자 로컬 전용)
├── CLAUDE.md                  # Claude Code Agent용 (v0.2.4에서 작성)
├── .claude/                   # v0.2.3 신규: 서브에이전트 분담
│   └── agents/
│       ├── backend-agent.md
│       ├── memory-agent.md
│       ├── db-agent.md          # v0.2.4 보정: §6.2 정합성 회복
│       ├── frontend-agent.md
│       ├── story-agent.md
│       └── integration-agent.md
├── docs/                      # v0.2.4 신규: 변동성 자료 격리 (.gitignore)
│   ├── handoff/               # 세션 인수인계 누적
│   │   └── 세션_인수인계_*.md
│   └── references/            # 외부 참고자료 (Read 전용 사본)
│       ├── OLVT_Project_Master_Context.md
│       ├── api_v2.py          # OLVT 원본 사본
│       └── text_segmentation_method.py
├── config.yaml
├── .env.example
├── .gitignore                 # PERSONA.md, docs/handoff/, docs/references/, stories/, .claude/, CLAUDE.md, *.db, .env, config.yaml 등 차단 (CLAUDE.md §9.5)
│
├── backend/
│   ├── pyproject.toml
│   ├── vnrps/
│   │   ├── main.py
│   │   ├── api/                   # v0.2.8 신규: FastAPI 라우터 분할 (실구현 정합화)
│   │   │   ├── deps.py            # 의존성 주입 (RequestContext, get_services)
│   │   │   ├── scene.py           # /scene/* 엔드포인트 (turn / state / regenerate / branch)
│   │   │   ├── turn.py            # /turn/edit, /turn/delete (v0.2.8 신규 라우터)
│   │   │   ├── memory.py          # /memory/* 엔드포인트
│   │   │   ├── settings.py        # v0.2.10 신규: GET /settings, PATCH /settings
│   │   │   ├── llm.py             # v0.2.10 신규: POST /llm/switch
│   │   │   ├── session.py         # v0.2.10 DELETE /sessions/{session_id} + v0.2.11 GET/POST/PATCH /sessions + GET /sessions/{id}/thumbnails (§5.23)
│   │   │   └── stories.py         # v0.2.11 신규: GET /stories (API_SPEC §5.22)
│   │   ├── orchestrator.py
│   │   ├── parser/
│   │   │   └── meta_tags.py     # 메타 태그 파싱
│   │   ├── llm/
│   │   │   ├── main_adapter.py
│   │   │   ├── claude_adapter.py
│   │   │   ├── gemini_adapter.py
│   │   │   └── refusal.py
│   │   ├── memory/
│   │   │   ├── manager.py
│   │   │   ├── summary.py
│   │   │   └── embedding.py
│   │   ├── tts/
│   │   │   └── dispatcher.py
│   │   ├── image/
│   │   │   ├── comfyui_adapter.py
│   │   │   └── workflows/              # v0.2.14 정정: 루트 workflows/ → image/workflows/ 이동
│   │   │       └── sdxl_anime.json
│   │   ├── story/
│   │   │   └── loader.py
│   │   ├── sse/
│   │   │   └── emitter.py
│   │   ├── regen/               # v0.2.3 신규
│   │   │   └── manager.py
│   │   ├── turn/                # v0.2.3 신규
│   │   │   └── editor.py
│   │   ├── branch/              # v0.2.3 신규
│   │   │   └── manager.py
│   │   ├── session/             # v0.2.3 신규
│   │   │   ├── manager.py
│   │   │   └── index.py         # v0.2.11 신규: sessions_index.json 영속화 (load/save/upsert/remove/rebuild)
│   │   ├── db/                  # v0.2.3 신규: SQLite 통합 영속화
│   │   │   ├── engine.py        # SQLAlchemy engine 초기화
│   │   │   ├── models.py        # ORM 모델 (turns, short_term, ...)
│   │   │   ├── repositories/    # 테이블별 CRUD 분리
│   │   │   │   ├── turns_repo.py
│   │   │   │   ├── memory_repo.py
│   │   │   │   ├── sessions_repo.py
│   │   │   │   └── regen_repo.py
│   │   │   └── migrations/      # 스키마 마이그레이션
│   │   ├── schemas/             # pydantic 모델 (API 계약)
│   │   │   ├── turn.py          # v0.2.8 갱신: Regenerate/Branch 요청·응답 통합 (Turn 도메인 응집)
│   │   │   ├── memory.py
│   │   │   ├── sse.py
│   │   │   ├── session.py       # v0.2.3 신규
│   │   │   └── settings.py
│   │   └── settings/
│   │       └── manager.py
│   └── tests/
│
├── frontend/
│   ├── package.json
│   ├── vite.config.ts                # v0.2.7 신규: @tanstack/router-vite-plugin 등록
│   ├── src/
│   │   ├── main.tsx
│   │   ├── App.tsx                   # v0.2.7 갱신: RouterProvider 단일 슬림화
│   │   ├── styles.css                # v0.2.7 신규: UI_SPEC §3.1 디자인 토큰 1차 SoT (구 index.css 리네임)
│   │   ├── routeTree.gen.ts          # v0.2.7 신규: vite 플러그인 자동 생성 (.gitignore 추적 차단)
│   │   ├── routes/                   # v0.2.7 신규: UI_SPEC §4.2 파일 기반 라우팅
│   │   │   ├── __root.tsx            # SessionSidebar + SiteHeader 글로벌 마운트 + NotFound
│   │   │   ├── index.tsx             # / (메인 화면)
│   │   │   ├── story.$id.tsx         # /story/:id (스토리 상세)
│   │   │   ├── play.$id.tsx          # /play/:id (Play 화면, Story Head Bar 자체 사용)
│   │   │   └── episodes.tsx          # v0.2.11 신규: /episodes (UI_SPEC §6.13 EpisodesBrowser)
│   │   ├── components/
│   │   │   ├── SiteHeader.tsx        # v0.2.7 신규: UI_SPEC §6.1 글로벌 내비게이션 바
│   │   │   ├── SessionSidebar.tsx    # v0.2.7 신규: UI_SPEC §6.2 좌측 세션 사이드바
│   │   │   ├── SceneRenderer.tsx
│   │   │   ├── TextStreamer.tsx
│   │   │   ├── SettingsPanel.tsx
│   │   │   ├── DebugConsole.tsx
│   │   │   ├── MemoryEditor.tsx
│   │   │   ├── LLMSwitcher.tsx
│   │   │   ├── SuggestionsBar.tsx
│   │   │   ├── TurnMenu.tsx         # v0.2.3 신규: 턴 ⋯ 메뉴
│   │   │   ├── RegenCompareBar.tsx  # v0.2.3 신규: 답변 비교 UI
│   │   │   ├── EpisodesBrowser.tsx  # v0.2.3 신규: 작품·에피소드 모아보기
│   │   │   ├── EpisodeCard.tsx      # v0.2.3 신규
│   │   │   ├── ConfirmDialog.tsx    # v0.2.14 신규: Radix AlertDialog (턴 삭제·세션 삭제·분기 등, UI_SPEC §6.14)
│   │   │   ├── GaugePanel.tsx       # v0.2.15 신규: UI_SPEC §6.15 호감도·굴복도·단계 + Sidebar 하단 슬롯
│   │   │   └── ServiceWarningChips.tsx # PR #20 9b8498b 신규: 외부 서비스 다운 chip (TC-S01-05, SiteHeader + Story Head Bar 통합)
│   │   ├── hooks/
│   │   │   ├── useAudioQueue.ts
│   │   │   ├── useSceneStream.ts
│   │   │   ├── useRegenCandidates.ts  # v0.2.3 신규
│   │   │   └── useServiceHealth.ts    # PR #20 9b8498b 신규: GET /health 30s 폴링 + SSE error.fallback_applied 주입
│   │   ├── data/                     # v0.2.7 신규: MVP 정적 mock (Phase 1 후반 API 응답으로 교체)
│   │   │   ├── mockSessions.ts       # v0.2.11 deprecated: SessionItem 타입만 유지, 배열은 GET /sessions로 대체
│   │   │   └── stories.ts            # UI_SPEC §4.4 Story 타입 + 작품 목록 (PR #20 e6e79d2 이후 /story/$id 라우터에서 본격 사용)
│   │   └── contexts/
│   │       ├── SettingsContext.tsx
│   │       ├── SidebarContext.tsx       # v0.2.9 신규: 사이드바 collapsed 전역 공유 (UI_SPEC §6.2 A안)
│   │       └── GaugeContext.tsx         # v0.2.15 신규: useGauge() Context hook (UI_SPEC §6.15.3)
│   └── public/
│
├── stories/
│   └── lana_default/
│       ├── meta.yaml                       # 작품 메타 + 작품 썸네일
│       ├── persona.yaml
│       ├── worldbuilding.md
│       ├── user_note.md
│       ├── stages.yaml                     # v0.2.15 신규: 게이지·6단계·허용/금지·선호/불호 (§3.4.2)
│       ├── characters/
│       ├── scenes/
│       ├── users/                          # v0.2.3 신규: 사용자별 진행 격리
│       │   └── local/                      # MVP는 "local" 고정
│       │       ├── sessions_index.json     # v0.2.11 신규: 세션 메타 인덱스 (API_SPEC §5.18.4)
│       │       └── sessions/
│       │           ├── default/
│       │           │   ├── session.db      # v0.2.3 신규: SQLite 통합 영속화
│       │           │   ├── chroma_db/      # 벡터 DB
│       │           │   └── scene_cache/    # 이미지 캐시 (turn별 + regen 후보별)
│       │           ├── b3e4f7c2-.../       # 분기 세션 (UUID v4)
│       │           │   ├── session.db
│       │           │   ├── chroma_db/
│       │           │   └── scene_cache/
│       │           └── ...
│       └── assets/
│           ├── backgrounds/
│           └── cutins/
```

**주요 변경점 (v0.2.2 → v0.2.3)**
- `stories/{story}/sessions/` → `stories/{story}/users/{user_id}/sessions/`로 user 레이어 1단계 추가
- 세션 폴더 내 `memory/` 폴더 + 여러 jsonl/yaml 파일 → `session.db` 단일 SQLite 파일로 통합
- `scene_cache/`가 세션 폴더 내부로 이동 (세션별 격리)
- 백엔드 신규 모듈 5개: `regen/`, `turn/`, `branch/`, `session/`, `db/`
- 프론트엔드 신규 컴포넌트 4개 + 훅 1개
- `.claude/agents/` 디렉토리 신규 (서브에이전트별 컨텍스트)

### 5.2 외부 자산 경로 (VNRPS 외부, 변경 없음)
```
C:/LocalAI/
├── GPT-SoVITS-v2pro-20250604/    # OLVT와 공유
│   ├── api_v2.py
│   └── start_amd.bat
└── Voice-Train/
    └── kr__mutsukinewyear_battle_victory_2.ogg
```

---

## 6. CLAUDE.md 전략 (Claude Code Agent 운용)

### 6.1 메인 CLAUDE.md 구성안 (v0.2.3 갱신)
- **Scope:** VNRPS 프로젝트 전체 컨텍스트 헤더
- **Tech Stack:** Python 3.11+ / FastAPI / React+Vite / Tailwind / Ollama / ChromaDB / **SQLite + SQLAlchemy**
- **Coding Conventions:** 타입 힌트 필수, async/await 우선, 에러는 raise
- **Forbidden:** OLVT의 `api_v2.py` 직접 수정 금지, 페르소나 규칙 임의 변경 금지, 메모리 시스템 4계층 구조 임의 통합 금지, TTS GPU 이전 금지, **SQLite 스키마 임의 변경 금지**, **ChromaDB ↔ SQLite의 long_term entry_id 매칭 규칙 임의 변경 금지**, **regen_candidates 휘발성 정책 임의 변경 금지**
- **Reference Docs:** ARCHITECTURE.md (전체 설계) → API_SPEC.md (계약) → UI_SPEC.md (v0.1.0) → SPEC.md (v0.1.0) → OLVT_Master_Context.md (자산)
- **API_SPEC 섹션별 참조 가이드:** Agent별로 어느 섹션만 참조할지 명시. attention 부담 분산.

### 6.2 서브에이전트 분담안 (v0.2.3 갱신)

| 서브에이전트 | 작업 영역 | 컨텍스트 분할 |
|---|---|---|
| `backend-agent` | `backend/vnrps/` (memory·db 제외) — orchestrator, parser, llm, tts, image, story, sse, settings, **regen**, **turn**, **branch**, **session** | ARCHITECTURE 3.2, 3.3, 3.5~3.8, 4.13~4.15 + API_SPEC 해당 섹션 |
| `memory-agent` | `backend/vnrps/memory/` | ARCHITECTURE 3.4 + 4.7 + 4.14(영향받은 요약 재생성) + API_SPEC §5.3~5.7, §7.5, §7.6, §11.2 |
| `db-agent` (v0.2.3 신규) | `backend/vnrps/db/` — SQLAlchemy 모델·repositories·migrations | ARCHITECTURE 3.4(영속화), 4.13~4.16 + API_SPEC §11 |
| `frontend-agent` | `frontend/src/` | ARCHITECTURE 3.1, 4.13~4.15 + UI_SPEC + API_SPEC §5, §6 (§7, §11 무시 가능) |
| `story-agent` | `stories/lana_default/` | PERSONA.md + worldbuilding.md |
| `integration-agent` | OLVT-VNRPS 연동 검증 | OLVT_Master_Context.md + ARCHITECTURE 3.5 |

**`db-agent` 분리 근거 (v0.2.3 신규)**
- SQLite 스키마 설계·마이그레이션·repositories는 영역이 커서 backend-agent 일부로 흡수하면 컨텍스트 폭증
- 다른 모든 agent가 db-agent 산출물(ORM 모델·repository 인터페이스)을 import해서 쓰는 구조 → 명확한 책임 분리 필요
- backend-agent와의 인터페이스는 repository 메서드 시그니처로만 한정 (스키마 디테일 노출 안 함)

### 6.3 컨텍스트 분할 원칙 (v0.2.3 갱신)
- 각 서브에이전트는 자기 영역 외 코드 수정 금지
- 영역 간 인터페이스 변경 필요 시 메인 세션에 보고 후 사용자 승인 필수
- 모든 서브에이전트 산출물은 메인 세션에서 본 문서 + API_SPEC.md 기준 재검증
- **DB 스키마 변경은 db-agent 단독 책임. 다른 agent는 repository 인터페이스만 사용 (v0.2.3 신규)**
- API_SPEC.md 분리 트리거:
  - Agent가 SSE 페이로드 필드 환각 시 → §11(pydantic)을 SCHEMAS.md로 분리
  - 외부 호출 코드 환각 시 → §7을 INTEGRATIONS.md로 분리
  - **DB 스키마 환각 시 → §11(pydantic)의 ORM 매핑을 DB_SCHEMA.md로 분리 (v0.2.3 추가)**

---

## 7. 마일스톤

### 7.1 Phase 1: VNRPS MVP
**목표:** 라나 단일 캐릭터로 한 턴 완전 동작 + 메모리 시스템 기본 동작 + 추천답변 + 답변 비교 + 턴 편집

**산출물 (v0.2.3 갱신)**
- backend `/scene/turn` 엔드포인트 (SSE 이벤트)
- 4계층 메모리 매니저 + 사용자 편집 UI (전체 필드 수정·삭제·추가)
- frontend 비주얼 노벨 UI 기본형
- `lana_default` 스토리 폴더 1개 (`users/local/sessions/default/` 포함)
- voice_mode 토글 동작
- image_enabled 토글 동작 (매 턴 생성 환경)
- Claude/Gemini 수동 전환 동작
- 추천답변 (3개 옵션 + 토글 2개)
- debug 콘솔
- 메타 태그 파서 (`[CREATE_IMG]`, `[IMG]`, `[SUGGESTIONS]`)
- **SQLite 통합 영속화 (turns, short_term, long_term 메타, relations, goals, sessions, regen_candidates, token_usage_log) (v0.2.3 신규)**
- **답변 비교 (Regenerate) — 마지막 턴 한정, 후보 풀 휘발성 관리 (v0.2.3 신규)**
- **턴 편집·삭제 인터페이스 (사용자 입력·LLM 응답 둘 다, 후속 턴 유지 + 영향받은 요약 재생성) (v0.2.3 신규)**

**Should-Have 추가 산출물 (v0.2.3 신규, MVP 후 우선 작업)**
- 분기 기능 (`POST /scene/branch`)
- 다중 세션 지원 (UUID v4 + `users/local/sessions/` 하위 동적 폴더)
- 에피소드 모아보기 UI (작품 카드 + 에피소드 카드 펼침)
- 에피소드 카드 썸네일 사용자 지정

**완료 기준 (v0.2.3 갱신)**
- 사용자 입력 후 5초 이내 첫 음성 재생 시작
- 텍스트 typewriter와 음성 재생 동기화 정상
- voice_mode·image_enabled·suggestions_enabled 세 토글 모두 정상 동작
- 메모리 4계층 갱신 트리거 정상 동작
- 100턴 시뮬레이션 후 Day 표기 정상 유지
- 매 턴 ComfyUI 호출 시 GPU 안정성 (100턴 시뮬레이션, OOM·타임아웃 없음)
- 추천답변 클릭 시 토글 2번 설정대로 동작 (자동 전송 OFF에서 입력창 붙여넣기 정상)
- 이미지 사후 도착 시 프론트 사후 삽입 자연스러움
- **SQLite WAL 모드에서 100턴 + Regenerate 5회 시뮬레이션 시 DB 무결성 유지 (v0.2.3 신규)**
- **Regenerate 후보 풀이 다음 턴 진입 시 정상 cleanup (선택본만 정착, 미선택 이미지 삭제 검증) (v0.2.3 신규)**
- **강제 새로고침 후 Regenerate 후보 풀 정상 복원 (v0.2.3 신규)**
- **턴 수정 시 영향받은 short_term/long_term 요약 재생성 정합성 검증 (v0.2.3 신규)**

### 7.2 Phase 2: 대사 자산 수집
**목표:** VNRPS 운영 중 발생한 라나의 핵심 대사·씬 패턴을 노션 DB에 정리

**작업 항목**
- 세션 로그 자동 저장 기능
- 노션 export 포맷 정의
- 좋은 대사 마킹 UI (프론트)
- 키보드 단축키 풀세트 (Should-Have 승격)
- 시작 설정 다중 옵션 (Should-Have 승격)
- 유저 노트 시스템 (Should-Have 승격)

### 7.3 Phase 3: Penumbra 이식
**목표:** Phase 2에서 수집한 대사 자산으로 Unity 정적 비주얼 노벨 제작

**작업 항목 (VNRPS 외부)**
- Unity 프로젝트 신규 생성
- VNRPS 음성 자산(.wav) 그대로 import
- 분기형 시나리오 시스템 구현

---

## 8. 검증 필요 항목 (오픈 이슈)

| 항목 | 우선순위 | 검증 방법 | 비고 |
|---|---|---|---|
| Claude Opus 거부 패턴 실측 | High | 절정씬 등 explicit 시나리오 30턴 시뮬레이션 | 한국어 거부 표현 추가 수집 |
| streaming_mode=1 첫 fragment latency 실측 | High | 라나 답변 5종 샘플로 측정 | |
| ComfyUI SDXL 생성 시간 (실측) | High | 동일 워크플로우 5회 평균 | 매 턴 호출 환경 부담 추정 |
| 매 턴 ComfyUI 호출 시 GPU 안정성 | High | 100턴 연속 시뮬레이션, VRAM·온도 모니터링 | OOM·thermal throttling 확인 |
| 추천답변 활성화 시 메인 답변 길이 영향 | High | A 그룹 (OFF, 30턴) vs B 그룹 (ON, 30턴) 비교 | 10% 이내 무시 / 20% 이상 페르소나 강화 또는 B안 폴백 |
| 이미지 사후 도착 시 프론트 자연스러움 | Medium | 의도적 ComfyUI 지연 환경에서 turn 진행 + 사후 삽입 시각 검증 | |
| Gemma 4 E4B CPU 추론 속도 | High | 200자 씬 요약 5회 평균 | |
| bge-m3 한국어 검색 품질 | High | 라나 페르소나 RP 메모리 100개로 top-5 정성 평가 | |
| 메모리 4계층 동시 동작 시 RAM 사용량 | Medium | 긴 세션 RAM 모니터링 | |
| 이중 `——` 사용 시 라나 톤 자연스러움 | Medium | TTS 청취 테스트 | |
| LLM이 `[CREATE_IMG]` 메타 태그 안정 출력 | Medium | 페르소나 프롬프트 적용 후 30턴 테스트 | 매 턴 출력 강제 환경 |
| LLM이 `[SUGGESTIONS]` 메타 태그 안정 출력 | Medium | 30턴 테스트, `\|\|\|` 구분자 안정성 | |
| Day 자동 부여 시스템 100턴 안정성 | Medium | 긴 세션 시뮬레이션 | |
| **SQLite WAL 모드 100턴 + Regenerate 5회 시뮬레이션 무결성 (v0.2.3 신규)** | **High** | 100턴 + 5회 답변 비교 후 DB integrity_check | 동시 트랜잭션 충돌 검증 |
| **Regenerate 후보 풀 다음 턴 진입 시 cleanup (v0.2.3 신규)** | **High** | 5회 Regenerate 후 다음 턴 진입 시 선택본만 정착·미선택 이미지 삭제 검증 | 휘발성 보장 |
| **강제 새로고침 후 Regenerate 후보 풀 복원 (v0.2.3 신규)** | **High** | 후보 3개 누적 상태에서 강제 새로고침 → /scene/state로 복원 확인 | 사용자 데이터 손실 방지 |
| **턴 수정 시 short_term/long_term 재요약 정합성 (v0.2.3 신규)** | **High** | 5턴 누적 후 turn 2 수정 → 관련 요약 재생성 확인 | Gemma 4 호출 트리거 검증 |
| **분기 시 데이터 복사 정합성 (v0.2.3 신규)** | **Medium** | 50턴 누적 세션에서 turn 25에서 분기 → 새 세션 turn 1~25 동일 확인 + chroma_db·이미지 캐시 검증 | parent_session_id, branched_from_turn_id 기록 |
| **세션 삭제 시 폴더·DB 완전 정리 (v0.2.3 신규)** | **Medium** | 임의 세션 삭제 후 폴더 잔존 여부 검증 | 휴지통 없음, 영구 삭제 |
| **에피소드 카드 썸네일 변경 UX (v0.2.3 신규)** | **Medium** | 사용자가 갤러리에서 이미지 선택 → 카드 즉시 갱신 | 작품 썸네일 상속 폴백 검증 |

---

## 부록 A. 라나 페르소나 (외부 분리)

> **v0.2.4 변경**: 본 페르소나 풀텍스트는 보안·법적·윤리적 사유로 본 문서에서 분리됨.

### A.1 분리 사유 (v0.2.4 신규)

1. **LLM Provider ToS 호환성**: Anthropic / OpenAI / Google Gemini는 모델 safety filter 우회를 시도하는 시스템 프롬프트의 공개를 제한함. VNRPS 페르소나의 "Service Context + Hard Limits + 무너짐 트리거" 패턴(responsible operator framing)은 jailbreak 유형으로 분류될 수 있음.
2. **GitHub Acceptable Use Policy**: "sexually obscene content" 공개·private repo 모두 금지. 적발 시 계정 정지 위험.
3. **저작권·IP 보호**: 라나 캐릭터는 사용자 본인 창작물. 공개 시 모방·도용 위험.
4. **Git history 영속성**: 한 번 commit된 페르소나는 rebase·force-push 후에도 reflog·orphan commit·collaborator 로컬에 잔존. 따라서 **처음부터 git 추적 차단**이 유일한 보장.

### A.2 페르소나 본체 위치

페르소나 최종본은 다음 경로에 위치:

```
{프로젝트 루트}/PERSONA.md
```

- `.gitignore`에 `PERSONA.md` 박혀 있어 git 추적 차단됨
- 사용자 로컬 전용. 인터넷에 기록 일체 안 남음
- 백업 필요 시 사용자가 별도 private 저장소(self-hosted Gitea / 암호화 클라우드) 운용

### A.3 페르소나 메타 정보 (공개 가능 영역)

페르소나 본체는 비공개지만 다음 메타 정보는 본 ARCHITECTURE에 남겨도 무방:

- **버전**: v0.2.3 (v0.2.15 패치 — User Character Boundary + Speaking Rules 8/9 + Character Mental Stability 추가)
- **분량**: 약 270줄 (yaml 블록 기준)
- **시스템 프롬프트 토큰 비중**: 매 턴 약 20~24% (v0.2.15에서 안전장치 3섹션 추가 후 소폭 증가)
- **출력 규칙**: `[CREATE_IMG]` / `[IMG]` / `[SUGGESTIONS]` / `[TIME_ADVANCE]` / `[STATE_DELTA]` 메타 태그 5종 (§3.4.1, §3.4.2, §4.10, §4.11, §4.17 참조)
- **Output Order**: §8.1 [10] 동적 suffix. 1. [CREATE_IMG] → 2. 본문 (나레이션 + 대사 + [IMG]) → 3. [SUGGESTIONS] → 4. [STATE_DELTA] → 5. [TIME_ADVANCE]
- **Reasoning 템플릿** (v0.2.15): State → Personality Filter → Action Sequence → Draft → Update 5단계
- **TTS 부호 규칙**: GPT-SoVITS cut1 호환 (§4.4 참조)
- **NSFW 정책**: Hard Limits 6줄 + Insult Scope + 무너짐 트리거 (§4.9 참조)
- **안전장치 (v0.2.15)**: User Character Boundary (사용자 캐릭터 행동 묘사 금지) + Character Mental Stability (강한 멘탈, 사과 시 용서, 영구 멘탈 붕괴 차단) — §4.18 참조

### A.4 페르소나 변경 권한

- 메인 세션은 PERSONA.md 직접 수정 가능 (사용자 명시 요청 시)
- story-agent는 사용자 명시 요청 + Hard Limits 영향 검증 후 수정 가능 (Forbidden 2)
- 다른 에이전트는 PERSONA.md 수정 절대 금지

### A.5 페르소나 변경 이력

PERSONA.md 자체가 .gitignore되므로 변경 이력은 본 부록에 누적.

| 날짜 | 버전 | 변경 사항 |
|---|---|---|
| 2026-05-04 | 0.1.0 | OLVT 마스터 컨텍스트 5장 기반 최초 작성. Length Limit 제거 → Scene-Based Response 교체. Sentence Boundary Discipline 신설 (cut1 호환). Narration Markup 신설 (`*...*` 단일 asterisk) |
| 2026-05-04 | 0.2.0 | Service Context + Hard Limits 6줄 + 무너짐 트리거 + Insult Scope 추가. SCENE_CHANGE 메타 태그 규칙 신설 (177줄) |
| 2026-05-05 | 0.2.1 | 다이얼로그 큰따옴표 적용 (TTS 청취 검증 통과). Ending Suffix 규칙 완전 삭제. Role Definition 갱신: AI VTuber → early twenties Mesugaki. 1순위 압축 (177→141줄, 21% 감량) |
| 2026-05-06 | 0.2.2 | Output Order 섹션 추가. `[SCENE_CHANGE]` → `[CREATE_IMG]` 메타 태그 교체. `[IMG]` placeholder + `[SUGGESTIONS]` 출력 규칙 추가. Few-shot 예시 3개 갱신 |
| 2026-06-03 | 0.2.3 | **컴파일드 타워 (v0.2.15 ARCHITECTURE 패치 동반)**: [User Character Boundary] 신규 섹션 (사용자 캐릭터 행동·발화·감정 묘사 금지). [Speaking Rules 8 Personality Filter Pass + 9 Action Beat Planning] 신규. [Character Mental Stability] 신규 섹션 (강한 멘탈 + 사과 시 용서 + 영구 멘탈 붕괴 차단). 출력 규칙에 `[STATE_DELTA]` 추가 (메타 태그 4종→5종). Output Order는 §8.1 [10]의 동적 suffix Reasoning 5단계로 통합 |

---

## 부록 B. 변경 이력

| 날짜 | 버전 | 변경 사항 |
|---|---|---|
| 2026-05-04 | 0.1.0 | 최초 작성 (Phase 1 MVP 설계 확정) |
| 2026-05-04 | 0.2.0 | 메모리 시스템 4계층 + 시간축 시스템 부여 추가<br>메인 LLM 옵션 A++ (Claude + Gemini 수동 전환) 결정<br>Gemma 4 E4B + Ollama 메모리 요약 LLM 도입<br>Embedding 검색 (bge-m3 + ChromaDB) 도입<br>TTS CPU 유지·SDXL GPU 전용 자원 분배 확정<br>NSFW 컨텍스트 + Hard Limits 6줄 + 라나 무너짐 트리거 + Insult Scope 페르소나 추가<br>Nice-to-Have 분류 재정리 (이미지 토글 → MVP 승격, 단축키·시작 설정·유저 노트 → Should-Have 승격, 클라우드 → Nice-to-Have)<br>UI_SPEC.md 분리 명시 |
| 2026-05-05 | 0.2.1 | 부록 A 페르소나 1순위 압축 적용 (177줄 → 141줄, 약 21% 감량)<br>다이얼로그 큰따옴표 적용 (사용자 OLVT 청취 검증 통과)<br>Ending Suffix 규칙 완전 삭제 (강제 어미로 인한 부자연 흐름 해소)<br>Role Definition 갱신: AI VTuber → "early twenties Mesugaki who treats teasing as her love language"<br>Format Example 4개 → 3개 압축 (A: 빠른 교환 / B: 무드 씬 / C: 표준 혼합)<br>Sentence Boundary Discipline 압축 (17줄 → 9줄)<br>Insult Scope 압축 (8줄 → 5줄) |
| 2026-05-06 | 0.2.2 | **이미지 생성 전략 변경**: SCENE_CHANGE 조건부 호출 → 매 턴 첫 줄 호출<br>**메타 태그 명칭 변경**: `[SCENE_CHANGE]` → `[CREATE_IMG]` (의미 정확화 + 환각 방지)<br>**Placeholder 도입**: `[IMG]` (한 턴 다중 이미지 허용, 누락 시 응답 맨 앞 자동 삽입)<br>**늦게 도착한 이미지 사후 삽입 정책 추가** (옵션 A: arrived_after_turn_complete 마킹)<br>**추천답변 (Suggested Replies) 기능 추가** (MUST-HAVE):<br>- 메인 LLM 메타 태그 동시 출력 (옵션 C, B 폴백 가능)<br>- 구분자 `\|\|\|`<br>- 톤 분류: 능청·도발·진중<br>- 토글 2개 (표시 on/off, 클릭 시 자동 전송 on/off, 기본 ON/OFF)<br>**Output Order 섹션 신규** (메인 답변 길이 보호 통제)<br>**세션 폴더 구조 미리 반영** (옵션 B): `stories/{story}/sessions/{session_id}/`<br>**MVP 스코프 11개 → 13개** (매 턴 이미지 명시 + 추천답변 + 세션 폴더)<br>**Meta-tag Parser 모듈** 신규 (`backend/vnrps/parser/meta_tags.py`)<br>**SSE Emitter 모듈** 신규 (9종 이벤트 표준화)<br>**Refusal Detector 모듈** 분리 (`backend/vnrps/llm/refusal.py`)<br>**SuggestionsBar 컴포넌트** 신규 (frontend)<br>**부록 A 페르소나 v0.2.2**: Output Order 섹션 추가, [SCENE_CHANGE] → [CREATE_IMG] 교체, [SUGGESTIONS] 출력 규칙 + Few-shot 예시 갱신<br>**검증 항목 추가**: 매 턴 GPU 안정성, 추천답변 메인 답변 영향 실측, 이미지 사후 도착 자연스러움<br>**API_SPEC.md v0.1.0 작성 완료** 참조 추가<br>**API_SPEC 분리 트리거 정의**: Agent 환각 시 §11/§7 분리 |
| 2026-05-14 | 0.2.3 | **답변 비교 (Regenerate) 시스템 추가** (MUST-HAVE):<br>- 마지막 턴 한정 휘발성 후보 풀<br>- 다음 턴 진입 시 선택본만 영속화, 나머지 폐기<br>- 후보별 이미지 ComfyUI 신규 호출, audio·suggestions 동일<br>- 씬 종료 직후 발생 시 자동 요약 lock + 후속 재요약 트리거<br>- 강제 새로고침 복원 보장 (SQLite regen_candidates 테이블)<br>**턴 편집·삭제 인터페이스 추가** (MUST-HAVE):<br>- 사용자 입력·LLM 응답 둘 다 수정 가능<br>- 후속 턴 유지 (B-2 결정, UX 일관성)<br>- 영향받은 short_term/long_term 요약 Gemma 4 재호출 재생성<br>- 삭제는 "이 턴만" / "이 턴부터 끝까지" 다이얼로그 분기<br>**분기 (Branch) 기능 추가** (Should-Have):<br>- 분기점까지 SQLite·ChromaDB·scene_cache 복사 + 새 session_id (UUID v4) 발급<br>- parent_session_id, branched_from_turn_id 기록<br>**에피소드 모아보기 UI 추가** (Should-Have):<br>- 작품 카드 + 클릭 시 에피소드 카드 펼침 (드롭다운)<br>- 에피소드 카드 썸네일 기본=작품 썸네일 상속, 사용자 ⋯ 메뉴로 scene_image 갤러리에서 선택<br>**다중 세션 활성화 Should-Have 승격**:<br>- MVP에서 `users/local/sessions/` 하위 동적 폴더 생성 활성<br>- 헤더 미전송 시 user_id="local", session_id="default" 강제 치환<br>**SQLite 통합 영속화 도입** (MUST-HAVE):<br>- session.db 단일 파일에 turns·short_term·long_term 메타·relations·goals·sessions·regen·token_usage 통합<br>- ChromaDB는 long_term 벡터 전용 (entry_id 매칭 키)<br>- 기존 jsonl/yaml 파일 산재 폐기<br>- SQLAlchemy 2.0+ ORM 도입, WAL 모드<br>**폴더 구조 변경**: `stories/{story}/sessions/` → `stories/{story}/users/{user_id}/sessions/`<br>- 작품 자산과 사용자 진행 데이터 분리<br>- 클라우드 진입 시 path 변경 0<br>- Windows path 호환성 위해 `users/{user_id}/` 분리 표기 채택<br>**Working Context 정의 갱신**: 별도 영속 파일 → turns 테이블 슬라이스 뷰<br>**백엔드 신규 모듈 5개**: `regen/`, `turn/`, `branch/`, `session/`, `db/`<br>**프론트엔드 신규 컴포넌트 4개 + 훅 1개**: TurnMenu, RegenCompareBar, EpisodesBrowser, EpisodeCard, useRegenCandidates<br>**서브에이전트 분담 갱신**: db-agent 신규, backend-agent에 regen·turn·branch·session 추가<br>**검증 항목 7개 추가** (SQLite 무결성, regen cleanup, 강제 새로고침 복원, 턴 수정 정합성, 분기 복사 정합성, 세션 삭제 정리, 썸네일 변경 UX)<br>**MVP 스코프 13개 → 16개**, Should-Have 4개 추가 |
| 2026-05-16 | 0.2.4 | **§5.1 폴더 트리 정합성 보정**: `db-agent.md` 추가 (§6.2 표와 정합성 회복)<br>**`docs/` 폴더 구조 추가** (변동성 자료 격리, 옵션 C 절충안):<br>- `docs/handoff/` — 세션 인수인계 누적<br>- `docs/references/` — 외부 참고자료 사본 (OLVT_Master_Context.md, api_v2.py, text_segmentation_method.py)<br>- 핵심 SoT 문서(ARCHITECTURE / API_SPEC / CLAUDE.md / UI_SPEC.md / PERSONA.md)는 루트 직배치 유지<br>**부록 A 페르소나 풀텍스트 외부 분리** (보안·법적·윤리적 사유):<br>- LLM Provider ToS 호환성 (Anthropic / OpenAI / Google jailbreak 패턴 공개 제한)<br>- GitHub Acceptable Use Policy (sexually obscene content private repo도 금지)<br>- 저작권·IP 보호 (사용자 본인 창작물)<br>- Git history 영속성 (한 번 commit되면 사실상 영구 잔존, 처음부터 차단 필수)<br>- 부록 A 본문은 풀텍스트 → 외부 참조 안내로 교체 (181줄 감소)<br>- 페르소나 본체는 `PERSONA.md`로 분리, `.gitignore`로 git 추적 차단<br>- 페르소나 메타 정보(버전·분량·출력 규칙 등)는 부록 A.3에 공개 가능 영역으로 분리<br>- 페르소나 변경 이력은 부록 A.5에 누적 (PERSONA.md 자체가 gitignore이므로)<br>**CLAUDE.md + .claude/agents/ 6종 작성 완료** (2421줄):<br>- backend-agent (api_v2.py 수정 권한 이관), memory-agent, db-agent (스키마 단독 책임), frontend-agent, story-agent (PERSONA.md 본체 수정 권한 명시), integration-agent (api_v2.py 엔드포인트 6종 인벤토리 + health-check 패턴 실측 반영)<br>- Forbidden 9개 항목, escalation A+B 절충안, PR 정책(feat·fix·refactor만), 노션 단독 책임, Github Flow + .gitignore 정책 포함<br>**ARCHITECTURE 총 라인 수**: 1682줄 → 1513줄 (169줄 감소, 페르소나 외부 분리 효과) |
| 2026-05-17 | 0.2.5 | **UI_SPEC.md v0.1.0 발행 반영**:<br>- §5.1 폴더 트리: `UI_SPEC.md (TBD)` → `UI_SPEC.md (v0.1.0)`<br>- §6.1 Reference Docs: `UI_SPEC.md (TBD)` → `UI_SPEC.md (v0.1.0)`<br>**SPEC.md 작성 예정 명시**:<br>- §5.1 폴더 트리: `SPEC.md (TBD)` → `SPEC.md (TBD, 다음 세션 작성 예정 — 사용자 시나리오 + end-to-end 흐름)`<br>- §6.1 Reference Docs: SPEC.md 명시 추가 (TBD, 다음 세션)<br>**비기능 패치**: 본문 결정·구조 변경 없음. UI_SPEC.md v0.1.0 발행과 SPEC.md 작성 우선순위 합의 반영만 |
| 2026-05-17 | 0.2.6 | **SPEC.md v0.1.0 발행 반영**:<br>- §5.1 폴더 트리: `SPEC.md (TBD, 다음 세션 작성 예정)` → `SPEC.md (v0.1.0 — 사용자 시나리오 + end-to-end 흐름)`<br>- §6.1 Reference Docs: `SPEC.md (TBD, 다음 세션)` → `SPEC.md (v0.1.0)`<br>**비기능 패치**: 본문 결정·구조 변경 없음. SPEC.md v0.1.0 발행(1055줄, 시나리오 20개) 반영만<br>**SPEC.md 핵심 산출**: 시나리오 분류 9그룹 + 시나리오 20개 (MVP 16 + Should-Have 4 커버) + 매트릭스(스코프 ↔ 시나리오 ↔ 컴포넌트 ↔ 검증항목) + Phase 1 완료 기준 시나리오 매핑 |
| 2026-05-20 | 0.2.7 | **§5.1 frontend 폴더 트리 정합화** (compliance-agent 자동 수정 항목 인계):<br>**신규 폴더·파일 반영** (PR #3 8단계 + PR #4 SoT 정합화 산출물):<br>- `src/routes/` — UI_SPEC §4.2 파일 기반 라우팅 (`__root.tsx`, `index.tsx`, `story.$id.tsx`, `play.$id.tsx`)<br>- `src/data/` — UI_SPEC §4.3·§4.4 MVP 정적 mock (`mockSessions.ts`, `stories.ts`)<br>- `src/styles.css` — UI_SPEC §3.1 디자인 토큰 1차 SoT (구 `index.css` 리네임)<br>- `src/routeTree.gen.ts` — vite 플러그인 자동 생성 (`.gitignore` 추적 차단)<br>- `components/SiteHeader.tsx` — UI_SPEC §6.1 글로벌 내비게이션 바<br>- `components/SessionSidebar.tsx` — UI_SPEC §6.2 좌측 세션 사이드바<br>**기존 항목 갱신 표기**:<br>- `App.tsx` — RouterProvider 단일 슬림화 (코드 기반 라우팅 제거)<br>- `vite.config.ts` — `@tanstack/router-vite-plugin` (`tanstackRouterGenerator`) 등록<br>**SiteHeader 글로벌 마운트 결정** (compliance-agent 사용자 결정 항목 → 옵션 A 채택):<br>- `__root.tsx`에 글로벌 마운트 + `/play/*` 라우트는 `useRouterState` pathname 매치로 hidden (Play는 자체 Story Head Bar 사용)<br>**비기능 패치**: 본문 결정·구조 변경 없음. 폴더 트리 정합화만 |
| 2026-05-22 | 0.2.8 | **§5.1 backend 폴더 트리 정합화** (9단계-A compliance-agent 사용자 결정 항목 → 옵션 A 채택):<br>**신규 항목 반영** (9단계-A Regenerate / Turn Edit / Branch 산출물):<br>- `backend/vnrps/api/` — FastAPI 라우터 분할 폴더 (실구현 정합화)<br>  - `deps.py` — 의존성 주입 (RequestContext, get_services)<br>  - `scene.py` — `/scene/*` (turn, state, regenerate, regenerate/select, branch)<br>  - `turn.py` — `/turn/edit`, `/turn/delete` (v0.2.8 신규 라우터)<br>  - `memory.py` — `/memory/*`<br>**기존 항목 정정**:<br>- `schemas/regen.py` 제거 — 실구현은 `schemas/turn.py`에 통합(Turn 도메인 응집성 우선)<br>- `schemas/turn.py` v0.2.8 갱신 표기: Regenerate / Branch 요청·응답 통합<br>**비기능 패치**: 본문 결정·구조 변경 없음. 폴더 트리 정합화만 (api/는 사실상 라우터 분할 필수 패턴, schemas는 도메인 응집을 위해 turn.py로 통합 유지) |
| 2026-05-22 | 0.2.9 | **§5.1 frontend 폴더 트리 정합화** (9단계-B compliance-agent 자동 수정 항목 인계):<br>**신규 항목 반영** (9단계-B SidebarContext 산출물):<br>- `frontend/src/contexts/SidebarContext.tsx` 신규 — 사이드바 `collapsed` 상태 전역 공유 + `localStorage` 영속화 (UI_SPEC §6.2 A안 채택 결과)<br>**비기능 패치**: 본문 결정·구조 변경 없음. 폴더 트리 정합화만 |
| 2026-06-03 | 0.2.15 | **컴파일드 타워 — 게이지·단계 시스템 + 안전장치 도입** (크랙 LLM Thinking 유출 벤치마크):<br>**§3.4.2 게이지·단계 시스템 신규** — 호감도(양방향 ±1~3 / 특수 ±5~10) + 굴복도(일방향 +1~4 / 특수 +10) 게이지 2종 + 6단계(0~5) 허용/금지 표 표준화:<br>- `[STATE_DELTA]` 메타 태그 신설 (메타 태그 4종 → 5종)<br>- `MemoryRepository.get_gauge_state` / `update_gauge_state` 헬퍼 (Relations.summary JSON 안 11-B 패턴, Forbidden 5 회피)<br>- SSE `memory_updated.trigger="gauge_changed"` 확장 (Forbidden 9는 신규 이벤트 금지지만 trigger enum 확장은 허용 선례화)<br>- GaugePanel 컴포넌트 신규 (UI_SPEC 14종 → 15종) — info 블록 패턴 미도입, UI 사이드 패널 단독 표시<br>**§4.17 게이지·단계 시스템 결정 신규** — 모든 스토리(SFW 일상물~NSFW 조교물) 표준화. 스토리 제작자는 `stages.yaml`로 단계 임계값·허용/금지·선호/불호 정의<br>**§4.18 안전장치 결정 신규** — User Character Boundary (사용자 캐릭터 행동·발화·감정 묘사 금지) + Character Mental Stability (강한 멘탈 + 사과 시 용서 + 영구 멘탈 붕괴 차단)<br>**§3.4.1 [10] Output Order Reasoning 5단계** — State → Personality Filter → Action Sequence → Draft → Update (API_SPEC §8.1 정합)<br>**[4] Relations / Goals 블록 확장** — 게이지 상태 + 현재 단계 허용/금지 + 게이지 변동 트리거 매 턴 주입<br>**§5.1 폴더 트리 갱신** — `stories/{story}/stages.yaml` 추가<br>**부록 A.3 페르소나 메타 정보 갱신** — 메타 태그 3종 → 5종, Output Order Reasoning 5단계, 안전장치 2종 명시<br>**부록 A.5 페르소나 변경 이력** — v0.2.3 (PERSONA.md 본체 v0.2.3 패치 동반) 추가 |
| 2026-05-22 | 0.2.10 | **Gemma 4 호출 트리거 명세화** (MUST-HAVE, v0.2.4까지 "씬 종료 메타 태그" 표현만 박혀있고 명세 부재였던 영역 결박):<br>**§3.4.1 씬(Scene) 정의 신규** — 측정 가능한 기준 2종 OR 조건:<br>- 트리거 1: 5턴 임계 → `slot_type="turn_window"` short_term INSERT, 키워드 `"Day N. a-b턴"`<br>- 트리거 2: `[TIME_ADVANCE: day]` 메타 태그 → `slot_type="daily_summary"` **long_term 직행 INSERT**, 키워드 `"Day N. 종합 요약"`<br>- 두 트리거 동시 발생 시: turn_window → daily_summary 순서 (daily_summary가 방금 생성된 turn_window 포함)<br>- 시간대 메타 태그(`morning`/`afternoon`/`evening`/`night`): Gemma 미호출, `turns.time_of_day` 갱신만<br>- `slot_type`은 `summary` JSON 필드 키로 박음 (Forbidden 5 회피, 스키마 변경 X)<br>**§3.2 메타 태그 4종으로 확장** (구 3종 → 4종):<br>- `[TIME_ADVANCE: morning\|afternoon\|evening\|night\|day]` 신규<br>- LLM 출력 가이드는 `PERSONA.md` [메타 태그 출력 규칙] 절 참조<br>**§4.6.1 LLM 전환 scope 정의 신규**:<br>- `permanent` (config.yaml 갱신, 사용자 명시 재전환 시까지) / `scene` (씬 종료 시 자동 복귀)<br>- v0.2.4까지 API_SPEC `single_turn` ↔ SPEC.md `scene` 모순 상태였던 부분 `scene`으로 통일<br>**§3.4 Short-term / Long-term Memory 행 갱신**: 트리거·슬롯 형태 명세 §3.4.1 정합화<br>**§4.7 표현 정정**: "씬 종료 메타 태그 기반" → "§3.4.1 트리거 2종 기반"<br>**비기능 패치 성격**: 본문 결정 추가(트리거 명세, scope 결박, 메타 태그 4종), 구조 변경 0건. memory_updated SSE trigger enum 갱신은 API_SPEC v0.2.4에서 정합. 백엔드/프론트엔드 코드 정합은 다음 단계(10단계 또는 후속 인계)에서 진행 |
