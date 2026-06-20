# VNRPS UI Specification

> **Project:** VNRPS (Visual Novel Role Playing Service)
> **Version:** 0.1.6 (debug_capture SSE 이벤트 매핑 — SSE 17종 → 18종, DebugConsole Prompts/Responses 전달 채널 정정)
> **Last Updated:** 2026-06-20
> **참조 문서:** `ARCHITECTURE.md` (§3.1, §3.4.2, §4.13~4.15, §4.17), `API_SPEC.md` (§5, §6, §8.1), `DESIGN.md` (Portal Style Reference)
> **베이스 자산:** `vnrps-template.zip` (사멜 직접 정리본, Lovable 생성)

---

## 0. 문서 목적

본 문서는 VNRPS 프론트엔드의 UI 레이아웃·디자인 토큰·컴포넌트 명세·인터랙션 패턴을 정의함. `ARCHITECTURE.md` §3.1 Frontend 컴포넌트 책임을 시각·동작 수준에서 1:1로 구체화하며, `API_SPEC.md` §5 엔드포인트와 §6 SSE 이벤트를 UI 동작에 매핑함.

본 문서는 단일 진실 공급원(Single Source of Truth) 역할을 함. `frontend-agent`가 React 컴포넌트 구현 시 본 문서를 1순위로 참조하고, 메인 세션 합의 없이 임의 변경 금지.

---

## 1. 목차

0. 문서 목적
1. 목차
2. 사전 결정 사항
3. 글로벌 디자인 토큰
4. 글로벌 레이아웃·내비게이션
5. 페이지별 명세
   - 5.1 메인 화면 (`/`)
   - 5.2 스토리 상세 (`/story/:id`)
   - 5.3 스토리 진행 (`/play/:id`)
6. 공통 컴포넌트 명세
   - 6.1 SiteHeader
   - 6.2 SessionSidebar
   - 6.3 SceneRenderer
   - 6.4 TextStreamer
   - 6.5 AudioQueue
   - 6.6 SuggestionsBar
   - 6.7 TurnMenu (v0.2.3)
   - 6.8 RegenCompareBar (v0.2.3)
   - 6.9 MemoryEditor
   - 6.10 SettingsPanel
   - 6.11 DebugConsole
   - 6.12 LLMSwitcher
   - 6.13 EpisodesBrowser / EpisodeCard (Should-Have)
   - 6.14 ConfirmDialog / Toast
   - 6.15 GaugePanel (v0.1.5 신규)
7. SSE 이벤트 ↔ 컴포넌트 매핑
8. 인터랙션 패턴
9. 접근성·키보드 단축키
10. 반응형 정책
11. 변경 이력 (부록)

---

## 2. 사전 결정 사항

### 2.1 디자인 베이스
- `vnrps-template.zip` (사멜 Lovable 정리본) 프레임 채택
- 추가 컴포넌트 8종(7.9~7.14)은 본 문서에서 신규 명세

### 2.2 디자인 토큰 출처
- `DESIGN.md` (Portal Style Reference) + `src/styles.css` 통합
- 두 출처 충돌 시 `styles.css`의 실측값 우선 (실제 렌더 결과 기준)

### 2.3 컬러 모드
- **light 단일** (MVP)
- 다크 모드는 Nice-to-Have. `dark` class 변형 토큰은 styles.css에 자리만 잡혀 있음 (활성화 X)

### 2.4 반응형 정책
- **desktop-first** (MVP 최소 폭 1280px 전제, md 브레이크포인트 768px 이상 정상 렌더)
- 모바일(<768px)에서는 일부 컴포넌트만 동작(Hero·Featured 그리드 등). Play 화면 모바일 대응은 Nice-to-Have

### 2.5 RegenCompareBar UX
- 크랙 답변 비교 캐러셀 패턴 그대로 ("답변 비교 N/M" + ◀ ▶ + 선택 버튼)
- 자세한 명세는 §6.8

### 2.6 사이드바 변형 (사멜 직접 작업 반영)
- 사이드바 상단의 서비스 로고/이름 + 헤더 토글 버튼 제거
- 접기 버튼은 사이드바 우측 가장자리 세로 중앙에 떠 있는 동그란 floating 버튼으로 고정 (`SessionSidebar` 컴포넌트의 center-edge collapse toggle)
- 좌상단의 [+ 새 세션] 버튼이 사실상 사이드바의 첫 시각 요소

### 2.7 단일 사용자 환경 반영
- 메인 화면 우상단의 알림·검색·프로필 아이콘은 MVP 기준 단순 placeholder. 클릭 시 동작 없음 또는 SettingsPanel 진입 매핑(§6.10 참조)
- 로그인·회원가입·결제 화면은 비스코프

---

## 3. 글로벌 디자인 토큰

### 3.1 컬러 팔레트

styles.css의 `@theme inline` 정의가 1차 SoT. Portal Blue가 유일한 강조색이며, 다른 색상은 모두 무채색 또는 미세 채도 변형.

| 토큰 | HEX | 용도 |
|---|---|---|
| `--color-sky-canvas` | `#f7f7f7` | 전체 페이지 배경 |
| `--color-white-frost` | `#ffffff` | 카드 표면 (불투명) |
| `--color-ink` | `#000000` | 주요 텍스트, 액션 칩 활성 배경 |
| `--color-charcoal` | `#3e3e3e` | 보조 본문 텍스트 |
| `--color-ash` | `#636363` | 캡션·헬퍼 텍스트 |
| `--color-portal-blue` | `#007aff` | 1차 액션 배경, 활성 강조, 링크 |
| `--color-blue-aura` | `#8cc2ff` | 보조 강조 (Portal Blue 그림자 inset 등) |

**rgba 변형 (carded surface)**
- frost-card: `rgba(255,255,255,0.6)` + `backdrop-filter: blur(24px) saturate(140%)`
- bubble-card: `rgba(255,255,255,0.85)` + `backdrop-filter: blur(20px) saturate(140%)`
- 유저 발화 버블 배경: `rgba(0,122,255,0.08)` (Portal Blue 8% 틴트)

**금지**
- Portal Blue 외 다른 채도색 도입 금지 (DESIGN.md Do's and Don'ts)
- 다크 배경 섹션 금지 (단, 캐릭터 아바타 fallback의 ink 배경은 예외)

### 3.2 타이포그래피

| 토큰 | 폰트 패밀리 | 용도 |
|---|---|---|
| `--font-display` | Instrument Serif, ui-serif, Georgia, serif | 페이지 헤딩·랜딩 디스플레이 |
| `--font-sans` | Inter, ui-sans-serif, system-ui, -apple-system, sans-serif | 본문·UI·내비 텍스트 |

**Google Fonts 로드** (`__root.tsx`의 head links)
```
https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Instrument+Serif:ital@0;1&display=swap
```

**Type Scale**

| 역할 | 크기 | line-height | letter-spacing | 사용처 |
|---|---|---|---|---|
| display-xl | 64~88px | 0.95 | tight | Hero 메인 카피 ("당신이 쓴 세계가, 살아 움직입니다.") |
| display | 48~56px | 0.95 | -0.02em | 스토리 상세 제목, 섹션 헤딩 |
| heading | 36~44px | 1.0 | -0.02em | 섹션 타이틀 ("에디터의 선택", "당신을 위한 추천") |
| heading-sm | 24px | 1.0 | -0.02em | 카드 내 헤딩 ("프롤로그 미리보기") |
| body | 15px | 1.6~1.8 | normal | 본문 텍스트, 캐릭터 대사, 나레이션 |
| body-sm | 14px | 1.35 | -0.0200em | UI 라벨, 입력 placeholder |
| caption | 11~12px | 1.2 | normal | 메타 정보 ("Ep. 3 · 방금 전", "AI가 상황과 대사를 이어 씁니다 · Shift+Enter 줄바꿈") |

**가독성 규칙**
- 본문 letter-spacing: `-0.0200em` (Inter 기본 추적)
- 나레이션 텍스트는 italic + charcoal 색상 (대사와 시각 분리)
- 캐릭터 대사는 regular + ink 색상

### 3.3 간격·레이아웃

| 토큰 | 값 |
|---|---|
| `--section-gap` | 40px (페이지 내 섹션 간) |
| `--card-padding` | 16px (카드 내부 기본) |
| `--element-gap` | 10px (요소 간 기본) |
| 글로벌 콘텐츠 max-width | `max-w-7xl` (1280px) 메인·랭킹 그리드, `max-w-6xl` (1152px) 스토리 상세, `max-w-4xl` (896px) Play 헤더, `max-w-3xl` (768px) Play 트랜스크립트 |
| 메인 좌우 padding | `px-6` (24px) |

**Spacing scale 일부 발췌** (Tailwind 표준에 정렬)
- `--spacing-4` 4px → `--spacing-100` 100px
- 카드 내부 padding은 `--spacing-16` ~ `--spacing-24`
- 컴포넌트 간 수직 여백은 `--spacing-40` ~ `--spacing-80`

### 3.4 border-radius

| 컴포넌트 | radius |
|---|---|
| pill button | 9999px (`--radius-pill`) |
| nav bar / frost card | 22px (`--radius-nav`) |
| bubble card | 32px (Play 화면 버블 카드는 22px 변형 적용) |
| card 일반 | 16px (`--radius-card`) |
| 이미지 | 22px (`--radius-image`) |
| 작은 칩 | 9999px (chip 클래스) |

### 3.5 shadow·blur

| 토큰 | 사용처 |
|---|---|
| `--shadow-bubble` | bubble-card의 부유감. `rgba(0,0,0,0.03) 0px 0.6px 2.3px -0.4px, rgba(0,0,0,0.04) 0px 2.3px 8.7px -0.8px, rgba(0,0,0,0.08) 0px 10px 38px -1.25px` |
| `--shadow-frost-inset` | frost-card 내부 광택. `rgba(255,255,255,0.6) 0px 0.5px 0px 0.5px inset, ...` |
| `--shadow-action` | pill-primary 버튼 클릭 시 inset. `rgb(140,194,255) 0px 1px 0px 1px inset` |

**backdrop-filter**
- frost-card: `blur(24px) saturate(140%)`
- bubble-card: `blur(20px) saturate(140%)`
- 칩(`chip` 클래스): `blur(8px)`
- 메인 화면 등 hero 배경 위에 떠 있을 때 backdrop-filter가 핵심 차별 요소

### 3.6 dawn-bg (그라데이션 새벽 배경)

```css
.dawn-bg {
  background:
    radial-gradient(ellipse 80% 60% at 50% 0%, rgba(255, 220, 200, 0.6), transparent 60%),
    radial-gradient(ellipse 70% 50% at 80% 20%, rgba(140, 194, 255, 0.35), transparent 60%),
    radial-gradient(ellipse 60% 40% at 10% 30%, rgba(255, 200, 220, 0.4), transparent 60%),
    #f7f7f7;
}
```

**적용 영역**
- 메인 화면 Hero 영역 상단 720px
- 스토리 상세 화면 상단 520px
- Play 화면 상단 420px (트랜스크립트 시작 전까지)

페이지 진입 시 부드러운 새벽 분위기 형성. 무겁지 않게 위쪽 60% 정도까지만 채도가 살아 있고, 아래로 갈수록 sky-canvas와 자연 그라데이션.

### 3.7 iconography

- `lucide-react` 단일 라이브러리 사용 (DESIGN.md Imagery: "Icons are simple, outlined or filled, and primarily monochrome")
- 기본 색상: `text-ink` 또는 `text-ash`
- Portal Blue 사용 케이스: Sparkles (AI 강조), Play 버튼 fill, 오디오 파형, 활성 아이콘
- 사이즈: `h-3 w-3` (caption 내), `h-4 w-4` (UI 기본), `h-5 w-5` (강조 액션)

---

## 4. 글로벌 레이아웃·내비게이션

### 4.1 페이지 구조

모든 페이지는 좌측 SessionSidebar + 우측 컨텐츠 영역으로 분할되는 2-column 레이아웃을 따름. SessionSidebar는 `__root.tsx`에 글로벌 마운트되어 모든 라우트에서 공유됨.

```
┌──────────────────────────────────────────────────────────────┐
│ ┌─────────┐ ┌──────────────────────────────────────────────┐ │
│ │         │ │  SiteHeader (sticky, frost-card)            │ │
│ │ Session │ ├──────────────────────────────────────────────┤ │
│ │ Sidebar │ │                                              │ │
│ │ (fixed) │ │  Page Content                                │ │
│ │         │ │  (Home / Story Detail / Play)                │ │
│ │         │ │                                              │ │
│ └─────────┘ └──────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────┘
```

**z-index 계층**
- SessionSidebar: `z-40`
- SiteHeader: `z-50` (sticky)
- Modal·Dialog: `z-60` (Radix UI Dialog 기본)
- Toast: `z-70` (Sonner 기본)

### 4.2 라우트 매핑

`@tanstack/react-router` 파일 기반 라우팅. `routeTree.gen.ts` 자동 생성.

| 라우트 | 파일 | API 매핑 |
|---|---|---|
| `/` | `src/routes/index.tsx` | `GET /stories` (작품 목록 → "당신을 위한 추천" 그리드) |
| `/story/:id` | `src/routes/story.$id.tsx` | `GET /stories` + 클라이언트 측 stories 필터 (MVP는 lana_default만) |
| `/play/:id` | `src/routes/play.$id.tsx` | `POST /scene/turn` (SSE), `GET /scene/state`, `POST /llm/switch`, 외 9종 |
| (Should-Have) `/episodes` | TBD | `GET /sessions` 사용한 모아보기 |
| (Should-Have) `/settings` | TBD | `GET /settings`, `PATCH /settings` |
| `*` (404) | `__root.tsx` NotFoundComponent | — |

### 4.3 SessionSidebar 통합 정책

- `__root.tsx`의 `RootComponent`에서 `<SessionSidebar sessions={mockSessions} />` 마운트
- MVP는 `mockSessions` 정적 데이터 → Phase 1 후반에 `GET /sessions` 응답으로 교체
- 모바일(<768px)에서는 사이드바 hidden (`hidden md:flex`), 콘텐츠가 풀 폭 차지

### 4.4 데이터 흐름 개요 (페이지 → API)

| 페이지 | 초기 로드 | 인터랙션 호출 |
|---|---|---|
| `/` | (정적) stories.ts mock | FEATURED 카드 클릭 → `/story/:id` 네비게이션 (SPEC §3.1 step 1~2) |
| `/story/:id` | (정적) stories.ts mock + `useServiceHealth` 마운트 (§6.1) | [새로 시작] → `POST /sessions` → `setSession()` → `/play/:id` (PR #20 e6e79d2), [이어하기] → `GET /sessions?story_id=&sort=last_played` 복원 (없으면 POST 폴백) |
| `/play/:id` | `GET /scene/state` + `GET /scene/turns` (히스토리 복원) | `POST /scene/turn` (SSE), 외 |

Phase 1 후반 통합 시 `stories.ts` mock은 `GET /stories` 응답으로 교체. MVP는 라나 1작품만 활성이라 클라이언트 mock으로 충분.

---

## 5. 페이지별 명세

### 5.1 메인 화면 (`/`)

#### 5.1.1 목적
- 작품 카탈로그 진입점. 사용자가 가장 먼저 보는 화면
- 라나 작품 1개를 FEATURED 카드로 강조 + 향후 추가될 작품을 추천 그리드로 노출
- "지금 플레이" CTA로 바로 플레이 화면 진입 가능

#### 5.1.2 영역 구성 (위에서 아래로)

```
┌──────────────────────────────────────────────────────────────┐
│ SiteHeader                                                   │
├──────────────────────────────────────────────────────────────┤
│                                                              │
│  [Hero 영역, dawn-bg, 높이 720px]                            │
│   - chip "✨ 생성형 AI 롤플레잉 플랫폼"                       │
│   - display-xl 메인 카피 (Instrument Serif)                  │
│   - 본문 설명 (Inter)                                        │
│   - pill-btn × 2 (지금 플레이 / 내 스토리 업로드)            │
│   - feature pill row (LLM·음성·이미지 3개)                   │
│                                                              │
├──────────────────────────────────────────────────────────────┤
│  [에디터의 선택 — FEATURED]                                  │
│   bubble-card 1개 (이미지 + 메타 + CTA)                      │
├──────────────────────────────────────────────────────────────┤
│  [당신을 위한 추천]                                          │
│   추천/신규/로맨스/판타지/SF chip filter                     │
│   4열 그리드 (rest stories, 카드별 cover + frost overlay)    │
├──────────────────────────────────────────────────────────────┤
│  Footer (© VNRPS · made with frosted dawn)                   │
└──────────────────────────────────────────────────────────────┘
```

#### 5.1.3 Hero 영역 상세

- 배경: `hero-sky.jpg` + `dawn-bg` 그라데이션 오버레이 + 하단 `sky-canvas/40` 페이드
- 위치: `px-6 pt-24 pb-32`, 중앙 정렬 `max-w-5xl`
- chip 폼: `chip` 클래스 + `mb-6`
- 메인 카피 폼: `font-display text-[64px] md:text-[88px] leading-[0.95] tracking-tight text-ink`
  - 2줄 구성: `당신이 쓴 세계가,\n살아 움직입니다.` (둘째 줄은 `<em>`으로 italic + Portal Blue)
- 본문 설명 폼: `text-charcoal text-[17px] max-w-xl mx-auto leading-relaxed`
- CTA 행: 중앙 정렬, `gap-3 flex-wrap`
  - 1차 pill-primary: "지금 플레이" + `Play h-4 w-4 fill-current`
  - 2차 pill-ghost: "내 스토리 업로드" + `Upload h-4 w-4`
- feature pill row: `frost-card flex items-center justify-around p-2` + `borderRadius: 9999`
  - 3개 항목 사이 `h-6 w-px bg-black/10` 구분선
  - 각 항목: `FeaturePill` (icon Portal Blue + label ink)

#### 5.1.4 FEATURED 섹션 상세

- 위치: `px-6 pb-24` + `max-w-7xl`
- 헤더: 좌측 "오늘의 스토리" + display-44 "에디터의 선택", 우측 pill-ghost "전체 보기 ↗"
- 본체: `bubble-card overflow-hidden p-3 group` (Link 래핑 → `/story/:id`)
  - 2열 그리드 `grid md:grid-cols-[1.1fr_1fr] gap-6`
  - 좌: 이미지 `rounded-[22px] aspect-[4/3]`, hover 시 `scale-[1.02]`, 상단 좌측 chip "FEATURED"
  - 우: 메타 영역 (태그 chip 행 + 제목 display-40 + summary + 푸터 행)
  - 푸터: 좌 작가·plays, 우 pill-primary "이어하기"

#### 5.1.5 추천 그리드 상세

- 위치: `px-6 pb-32` + `max-w-7xl`
- 헤더: 좌측 display-36 "당신을 위한 추천", 우측 chip filter (추천 활성 = `bg:#000 color:#fff`)
- 본체: `grid grid-cols-2 md:grid-cols-4 gap-5`
- 카드: 각 stories 항목 → Link `/story/:id`
  - 컨테이너: `aspect-[3/4] rounded-[22px] bg-white`
  - 이미지: `w-full h-full object-cover group-hover:scale-[1.04]`
  - 하단 오버레이: `frost-card p-3` + `borderRadius: 18`
    - 카테고리 (`text-[11px] text-ash`) + 제목 (`font-medium text-sm`)
  - 카드 아래 라인: `mt-3 px-1 flex justify-between text-xs text-ash`
    - 좌 작가, 우 `{plays} · ♥ {likes}`

#### 5.1.6 인터랙션
- FEATURED 카드 클릭: `/story/{featured.id}` 이동
- 추천 카드 클릭: `/story/{s.id}` 이동
- "지금 플레이" pill: `/play/{featured.id}` 이동 (활성 세션 자동 복원)
- "내 스토리 업로드": MVP 비활성 (현재 단일 사용자 + 라나 1작품 전제. Phase 3 클라우드 진입 시 활성화)

#### 5.1.7 API 호출
- 진입 시: (Phase 1 후반) `GET /stories` 호출 → `stories` 배열 받아 첫 항목을 `featured`로, 나머지를 `rest`로 분리

---

### 5.2 스토리 상세 (`/story/:id`)

#### 5.2.1 목적
- 작품 카드 클릭 후 작품의 메타·프롤로그·AI 설정·시작 옵션 미리보기
- "새로 시작" / "이어하기" / "팔로우" 분기 액션 제공

#### 5.2.2 영역 구성

```
┌──────────────────────────────────────────────────────────────┐
│ SiteHeader                                                   │
├──────────────────────────────────────────────────────────────┤
│ ← 홈으로 (text link)                                         │
│                                                              │
│ [Hero Card — bubble-card]                                    │
│  ┌──────────┬───────────────────────────────────────────┐    │
│  │ Cover    │  작가 · 부제                              │    │
│  │ 280x373  │  display-48 제목                          │    │
│  │ (3:4)    │  chip 행 (이미지 N장 · 제작자 커스텀 · 태그) │    │
│  │          │  본문 설명                                │    │
│  │          │  메타 (plays · likes · 댓글)              │    │
│  │          │  pill 행 (새로 시작 / 이어하기 / 팔로우)  │    │
│  └──────────┴───────────────────────────────────────────┘    │
│                                                              │
│ [본문 그리드 — 2/3 + 1/3 분할]                               │
│  ┌─────────────────────────┬──────────────────────────┐      │
│  │ 프롤로그 미리보기        │ 대화 프로필              │      │
│  │ (frost-card, 큰 영역)   │ 시작 설정                │      │
│  │                         │ 업데이트 정보            │      │
│  │                         │ ✨ AI 설정               │      │
│  └─────────────────────────┴──────────────────────────┘      │
└──────────────────────────────────────────────────────────────┘
```

#### 5.2.3 Hero Card 상세

- 컨테이너: `bubble-card p-4 md:p-6`
- 2열 그리드: `grid md:grid-cols-[280px_1fr] gap-6 md:gap-8`
- 좌: 커버 이미지 `rounded-[22px] aspect-[3/4] shrink-0`
- 우: 메타 영역
  - 상단 행: 좌 메타·제목·chip 행 / 우 ⋯ 버튼 (`h-10 w-10 rounded-full bg-white/70`)
  - 본문 설명: `text-charcoal leading-relaxed mb-6`
  - 메타 정보: `flex gap-5 text-sm text-ash`
    - `<span class="text-ink font-medium">{plays}</span> plays`
    - `<span class="text-ink font-medium">{likes}</span> likes`
    - `<MessageCircle> 71` (댓글 수, MVP는 placeholder)
  - pill 행: `mt-auto flex gap-3`
    - pill-primary "새로 시작" + Play
    - pill-ghost "이어하기"
    - pill-ghost "♥ 팔로우" (Heart icon)

**[새로 시작] vs [이어하기] 분기 (PR #20 e6e79d2 본격 구현)**
- 새로 시작: `POST /sessions {story_id}` → 신규 session_id 발급 → `setSession(storyId, sessionId)` → `router.navigate("/play/$id")`. SessionSidebar `handleNewSession`과 동일 패턴 (신규 세션 `sessions_index` 등록 + opening_assets fire-and-forget 트리거 보장).
- 이어하기: `GET /sessions?story_id=&sort=last_played` 응답의 첫 세션으로 복원. 응답이 비어 있으면 `POST /sessions` 폴백 ("없으면 새 시작과 동일").
- 두 버튼 모두 진행 중 `isStarting` / `isResuming` 로컬 state로 disabled + 라벨 변경("시작 중…" / "불러오는 중…"). 중복 클릭 방지.

**팔로우 버튼**
- MVP는 시각적 placeholder. 클릭 시 toast "팔로우 기능은 곧 추가될 예정입니다" 또는 비활성. Phase 3 클라우드 진입 시 활성화

#### 5.2.4 본문 그리드 좌측 — 프롤로그 미리보기

- 컨테이너: `md:col-span-2 frost-card p-7`
- 헤딩: `font-display text-2xl mb-4` "프롤로그 미리보기"
- 턴 라벨: `text-sm text-ash mb-3` "[턴 1]"
- 본문: `text-charcoal leading-[1.7]` 단락 여러 개
- 데이터 출처: 작품 폴더의 `scenes/opening_default.md` 첫 N단락. MVP는 stories.ts mock 사용

#### 5.2.5 본문 그리드 우측 — 4개 frost-card

각 카드: `frost-card p-6`, `space-y-5`로 수직 분리.

**1. 대화 프로필 카드**
- 헤딩: `text-sm font-semibold mb-3` "대화 프로필"
- 본체: bubble-card 내부 행 ("승준 (남주)" + ChevronRight)
- 클릭 시: 대화 프로필 선택 모달 (Nice-to-Have, MVP는 비활성)

**2. 시작 설정 카드**
- 헤딩: "시작 설정"
- 본체: "기본 설정" + ChevronRight
- 클릭 시: 시작 시점 선택 모달 (Should-Have, scenes 폴더의 시나리오 분기 노출)

**3. 업데이트 정보 카드**
- 헤딩: "업데이트 정보"
- 본문: 버전 (`V13 · 2026.05.13`) + 변경 요약 (`분기 추가, TTS 음성 톤 조정`)
- 데이터 출처: 작품 `meta.yaml`의 `version` + `changelog[0]`

**4. AI 설정 카드**
- 헤딩: `flex items-center gap-2` "✨ AI 설정" (Sparkles Portal Blue)
- 본체: 3개 항목 정의 리스트
  - `LLM` ↔ `Portal-1 (기본)` (실제 표기는 "Claude Opus 4.7" 또는 사용자 활성 LLM)
  - `TTS` ↔ `자동 음색`
  - `장면 이미지` ↔ `켜짐` / `꺼짐`
- 클릭 가능 영역으로 만들어 SettingsPanel 진입 매핑 가능

#### 5.2.6 인터랙션
- 메뉴 ⋯ 버튼: 작품 메뉴 (공유·신고 등 — MVP placeholder)
- "← 홈으로": `<Link to="/">`로 메인 화면 복귀
- 카드 클릭 시 진입할 모달들은 Phase 1 후반 또는 Should-Have

#### 5.2.7 API 호출
- 진입 시: stories.ts mock으로 작품 메타 표시 + `useServiceHealth` 마운트(§6.1, GET /health 30s 폴링 시작). Phase 1 후반 `GET /stories` API 교체 예정
- [새로 시작] 클릭: `POST /sessions {story_id}` → 신규 session_id 발급 + `sessions_index` 동기 갱신 + opening_assets fire-and-forget
- [이어하기] 클릭: `GET /sessions?story_id=&sort=last_played` 응답의 첫 항목 복원. 비어 있으면 POST 폴백

---

### 5.3 스토리 진행 (`/play/:id`)

#### 5.3.1 목적
- 실제 비주얼 노벨 플레이 화면. VNRPS의 가장 핵심 화면
- 트랜스크립트(나레이션 + 캐릭터 대사 + 유저 입력)를 위에서 아래로 누적 + 입력창에서 새 턴 전송
- TTS 재생, 장면 이미지 인라인 삽입, 추천답변 표시
- 턴 메뉴(⋯)에서 Regenerate / 수정 / 삭제 / 분기 제공
- 답변 비교 캐러셀 활성 시 마지막 턴 자리에 RegenCompareBar 표시

#### 5.3.2 영역 구성

```
┌──────────────────────────────────────────────────────────────┐
│ SiteHeader                                                   │
├──────────────────────────────────────────────────────────────┤
│ [상단 dawn-bg 페이드, 420px]                                 │
│                                                              │
│ [Story Head Bar — frost-card, max-w-4xl, sticky]            │
│  ← (back) [cover thumb] 작품제목 · 턴 N · 작가                │
│                          chip "🔊 TTS 켜짐"·chip "🖼 장면 ON"·⋯│
│                                                              │
│ [Transcript — max-w-3xl, flex-1]                             │
│   - Narration block (image? + italic charcoal text)          │
│   - Character block (avatar + name + 듣기 + 대사)            │
│   - User block (right-aligned bubble, 8% Portal Blue tint)   │
│   - ... 반복                                                 │
│                                                              │
│ [Composer — sticky bottom, gradient fade overlay]            │
│   [SuggestionsBar row — chip 형태로 3개 옵션]                │
│   ┌───────────────────────────────────────────────────────┐  │
│   │ textarea (1줄~5줄 auto-grow) │ 🔄 │ ➤              │  │
│   └───────────────────────────────────────────────────────┘  │
│   caption "AI가 상황과 대사를 이어 씁니다 · Shift+Enter 줄바꿈" │
└──────────────────────────────────────────────────────────────┘
```

#### 5.3.3 Story Head Bar 상세

- 컨테이너: `frost-card flex items-center justify-between p-3 pl-5` + `borderRadius: 22` + `max-w-4xl mx-auto`
- 좌측: Link to `/story/:id` (← 화살표 + cover 8×8 + 작품제목·턴 N·작가)
  - 작품 제목: `text-[13px] font-medium leading-tight`
  - 캡션: `text-[11px] text-ash leading-tight` → `턴 108 · 오후세시`
- 우측: 액션 행
  - chip "🔊 TTS 켜짐" / "🔊 TTS 꺼짐" 토글
  - chip "🖼 장면 ON" / "🖼 장면 OFF" 토글
  - ⋯ 버튼 → 추가 메뉴 (LLMSwitcher / MemoryEditor / SettingsPanel / DebugConsole 등 진입)

**⋯ 메뉴 항목 (DropdownMenu)**
1. LLM 전환 → LLMSwitcher 모달
2. 메모리 편집 → MemoryEditor 모달
3. 설정 → SettingsPanel 모달
4. 디버그 콘솔 → DebugConsole 모달 (debug_mode 활성 시만 표시)
5. 분기·세션 모아보기 → (Should-Have) EpisodesBrowser
6. 이 세션 삭제 → ConfirmDialog

#### 5.3.4 Transcript 영역 상세

- 컨테이너: `flex-1 px-6 py-10` + `mx-auto max-w-3xl space-y-6`
- 끝에 `<div ref={endRef} />` 두고 신규 턴 도착 시 `scrollIntoView({behavior: "smooth"})`

**TurnBlock 종류별 명세**

| role | 컨테이너 | 내용 |
|---|---|---|
| narration | `space-y-3` | (옵션) frost-card 이미지 카드 + italic charcoal 본문 |
| character | `flex gap-3 items-start` | 아바타 + 카드(이름 + 듣기 + 대사 + waveform) |
| user | `flex justify-end` | 우측 정렬 버블 카드 (Portal Blue 8% 배경) |

**Narration block 폼**
```tsx
{turn.image && (
  <div className="rounded-[22px] overflow-hidden frost-card p-2">
    <img src={turn.image} className="w-full rounded-[16px] object-cover aspect-[16/9]" />
  </div>
)}
<p className="text-[15px] leading-[1.8] text-charcoal italic px-2">{turn.text}</p>
```

이미지가 한 턴 안에 여러 장일 수 있음 (ARCHITECTURE §4.10). `images: string[]` 배열로 받아 각 placeholder 위치에 인라인 삽입. 늦게 도착한 이미지는 fade-in 0.3s.

**Character block 폼**
```tsx
<div className="h-10 w-10 rounded-full bg-ink text-white grid place-items-center font-display text-sm shrink-0">
  {turn.name[0]}
</div>
<div className="frost-card max-w-[82%] px-5 py-4">
  <div className="flex items-center justify-between gap-3 mb-1.5">
    <span className="font-medium text-sm text-ink">{turn.name}</span>
    <button onClick={onToggleSpeak}>{speaking ? Pause : Volume2}</button>
  </div>
  <p className="text-[15px] leading-relaxed text-ink">{turn.text}</p>
  {speaking && <WaveformBars />}
</div>
```

**User block 폼**
```tsx
<div className="bubble-card max-w-[78%] px-5 py-3"
     style={{ borderRadius: 22, background: "rgba(0,122,255,0.08)" }}>
  <p className="text-[15px] leading-relaxed text-ink whitespace-pre-wrap">
    {formatNarration(turn.text)}
  </p>
</div>
```

- `whitespace-pre-wrap` (PR #20 1df6e3a): Composer Ctrl+Enter 줄바꿈 손실 회귀 차단. LLM character/narration 본문은 기존 `whitespace-pre-line` 유지.
- `formatNarration(turn.text)` (PR #20 79cc619): user 버블도 `*손을 흔들며*` 같은 상황 묘사를 narration·character와 동일하게 회색·이탤릭(`text-[#636363]` + `italic`)으로 렌더. 자세한 명세는 §6.4 TextStreamer.

**나레이션·다이얼로그 시각 구분 규칙 (페르소나 마크업 매핑)**
- `*나레이션*` → narration TurnBlock으로 분리, italic charcoal
- `"대사"` → character TurnBlock의 본문, 따옴표는 그대로 노출 (또는 제거 옵션은 설정에서)
- 한 턴 안에 나레이션과 대사가 혼재할 수 있음 → 백엔드 `text_chunk` 페이로드가 ChunkType 구분해서 보내거나(권장) 프론트가 정규식으로 분리

**TurnMenu 부착 위치**
- 각 TurnBlock의 우측 상단에 ⋯ 버튼 (hover 시 노출)
- 마지막 LLM 응답 턴: [🔄 Regenerate / ✏ 수정 / 🗑 삭제 / 🌿 분기]
- 이전 턴 (LLM·user 모두): [✏ 수정 / 🗑 삭제 / 🌿 분기]
- 자세한 명세는 §6.7

**RegenCompareBar 부착**
- 마지막 LLM 응답 턴 자리에 Regenerate 후보 풀이 1개 이상 있을 때 TurnBlock 대신 RegenCompareBar 렌더
- 자세한 명세는 §6.8

#### 5.3.5 Composer 영역 상세

- 컨테이너: `sticky bottom-0 px-6 pb-6 pt-2 bg-gradient-to-t from-sky-canvas via-sky-canvas/90 to-transparent`
- 내부: `mx-auto max-w-3xl`

**SuggestionsBar (입력창 위 행)**
```tsx
<div className="flex gap-2 mb-3 overflow-x-auto pb-1">
  <button className="chip"><Sparkles ... /> 추천 답변</button>
  {suggestions.map(s => <button className="chip">"{s.text}"</button>)}
</div>
```

- 첫 chip은 라벨 ("✨ 추천 답변"), 나머지는 LLM이 출력한 옵션 3개
- 토글 1 (표시 ON/OFF): SettingsPanel에서 관리. OFF면 SuggestionsBar 전체 hidden
- 토글 2 (클릭 시 자동 전송 ON/OFF):
  - OFF (기본): chip 클릭 시 textarea에 텍스트 prefill
  - ON: chip 클릭 시 즉시 `POST /scene/turn`
- 자세한 명세는 §6.6

**Input box**
```tsx
<div className="bubble-card flex items-end gap-2 p-2 pl-5">
  <textarea
    rows={1}
    placeholder="상황 설명이나 대사를 입력하세요…"
    className="flex-1 resize-none bg-transparent outline-none text-[15px] py-3 placeholder:text-ash max-h-40"
  />
  <button aria-label="다시 생성" className="h-11 w-11 rounded-full bg-white/70">
    <RefreshCw className="h-4 w-4" />
  </button>
  <button aria-label="보내기" className="h-11 w-11 rounded-full bg-portal-blue text-white">
    <Send className="h-4 w-4" />
  </button>
</div>
```

- textarea auto-grow: `max-h-40` (160px), 그 이상은 내부 스크롤
- **단축키 (PR #20 1df6e3a)**:
  - `Enter` 단독: 전송 트리거
  - `Shift+Enter`: 브라우저 기본 줄바꿈
  - `Ctrl+Enter` / `Cmd+Enter`: 명시적 `\n` 삽입 후 `requestAnimationFrame` + `selectionStart/End`로 커서 위치 복원. 사용자가 줄바꿈 의도로 입력한 `\n`이 전송 트리거되어 DB에 누락되는 회귀(직전 fix 이전 증상) 차단.
- "다시 생성" 버튼 (🔄): 마지막 LLM 응답 turn에 대해 `POST /scene/turn/regenerate` 호출 → RegenCompareBar 활성화
- "보내기" 버튼 (➤): `POST /scene/turn` 호출 → SSE 스트림 처리

**Caption row**
- `text-center text-[11px] text-ash mt-3` "AI가 상황과 대사를 이어 씁니다 · Shift+Enter / Ctrl+Enter 줄바꿈"

#### 5.3.6 이미지 인라인 삽입 정책 (`[IMG]` placeholder)

- 백엔드는 LLM 응답에서 `[IMG]` placeholder를 식별하고 SSE `scene_image` 이벤트로 별도 송출
- 프론트는 `placeholder_index`에 따라 본문 내 해당 위치에 이미지를 삽입
- 한 턴 다중 이미지 허용: `placeholder_index: 0, 1, 2, ...`
- 늦게 도착한 이미지(`arrived_after_turn_complete: true`): 다음 턴 진행 후 도착해도 이전 턴의 [IMG] 위치에 fade-in으로 사후 삽입
- placeholder가 누락된 경우 (API_SPEC §5.1.6 옵션 A): 본문 맨 앞 자동 삽입

#### 5.3.7 TTS 재생 동기화

- AudioQueue가 `audio_fragment` 이벤트를 순차 재생
- TextStreamer는 fragment 재생 시간 기반으로 typewriter 속도 조절 → 시각 텍스트와 음성이 동기 진행
- 사용자가 character block의 "듣기" 버튼 클릭 시 해당 턴 처음부터 재재생 (이미 재생된 fragment는 캐시)
- voice_mode = "dialogue_only": 나레이션 부분은 TTS 호출 X, 텍스트만 표시

#### 5.3.8 API 호출 (요약)

| 시점 | 엔드포인트 |
|---|---|
| 진입 시 | `GET /scene/state` (활성 세션 복원, regen_state 포함) |
| 사용자 입력 전송 | `POST /scene/turn` (SSE) |
| 다시 생성 클릭 | `POST /scene/turn/regenerate` (SSE) |
| Regen 후보 선택 | `POST /scene/turn/regenerate/select` |
| 턴 수정 | `POST /turn/edit` |
| 턴 삭제 | `POST /turn/delete` |
| 분기 | `POST /scene/branch` (SSE) |
| LLM 전환 | `POST /llm/switch` |
| 설정 변경 | `PATCH /settings` |

상세 페이로드는 `API_SPEC.md` §5 참조.

---

## 6. 공통 컴포넌트 명세

본 섹션은 ARCHITECTURE §3.1에 정의된 Frontend 핵심 모듈을 시각·동작 수준으로 1:1 명세함. 각 컴포넌트의 props·state·연관 API·키보드 동작을 정의.

### 6.1 SiteHeader

**역할**: 모든 페이지 상단에 고정되는 글로벌 내비게이션 바

**시각**
- 컨테이너: `sticky top-0 z-50 px-6 pt-4`
- 본체: `frost-card max-w-7xl flex items-center justify-between gap-4 px-5 py-3` + `borderRadius: 22`

**구조 (좌·중·우 3분할)**
- 좌: 브랜드 (`<Link to="/">`)
  - 로고: `h-8 w-8 rounded-full bg-portal-blue grid place-items-center text-white font-display text-lg` → 텍스트 `V`
  - 브랜드명: `font-display text-xl tracking-tight` → `VNRPS`
- 중: nav (md 이상에서만 노출, `hidden md:flex items-center gap-1`)
  - 4개 chip: 홈 / 탐색 / 랭킹 / 내 작품
  - 활성 chip: `activeProps={{ style: { background: "#000", color: "#fff" } }}`
- 우: 액션 (`flex items-center gap-2`)
  - 검색 버튼 (Search icon, `h-9 w-9 rounded-full bg-white/70`)
  - 알림 버튼 (Bell icon)
  - 프로필 버튼 (User icon, `bg-ink text-white`)

**props**: 없음 (글로벌 상태에서 활성 라우트만 참조)

**MVP 동작**
- "홈" chip 클릭: `/` 이동
- "탐색"·"랭킹"·"내 작품" chip: MVP placeholder. Phase 1 후반 또는 Should-Have에서 구현
- 검색·알림·프로필 버튼: MVP placeholder

**Should-Have 진입 시 매핑**
- 탐색: 작품 카탈로그 그리드 + 필터
- 랭킹: 작품·세션 랭킹 (Phase 2 자산 수집 기능과 연동)
- 내 작품: `/episodes` 라우트 (EpisodesBrowser)
- 프로필: SettingsPanel 진입 또는 사용자 메뉴 드롭다운

**ServiceWarningChips 통합 (PR #20 9b8498b 신규)**
- 외부 서비스(TTS/ComfyUI/Ollama) 다운 시 황색 배경(`rgba(254, 240, 138, 0.55)` 추정) + `AlertTriangle` 아이콘 chip을 본 헤더 우측 액션 영역 옆에 노출
- 데이터 소스: `useServiceHealth` 훅 (`frontend/src/hooks/useServiceHealth.ts`) — `GET /health` 30초 폴링 + SSE `error.fallback_applied` (`text_only` / `no_image`) 이벤트 주입 + 30초 후 자동 해제
- 통합 위치: SiteHeader + Story Head Bar(`routes/play.$id.tsx`) 양쪽 — 모든 페이지에서 외부 서비스 상태 가시
- 설정값 chip과 시각 구분: 설정 chip은 기본 배경, 경고 chip은 황색 배경 + 아이콘
- 잔여 안건: UI_SPEC §3 디자인 토큰에 경고 색상 토큰 미정의 상태. ServiceWarningChips는 추정값 사용 — 토큰 확정 후 재조정 필요

---

### 6.2 SessionSidebar

**역할**: 사용자의 진행 중인 RP 세션 목록. 좌측 고정, 접이식

**시각**
- 컨테이너: `fixed left-0 top-0 z-40 h-screen p-3 hidden md:flex flex-col`
  - 펼침 width: 288px
  - 접힘 width: 0 (사이드바 본체 완전 hidden, 화면 공간 회수)  ← v0.1.2 갱신 (구 64px)
  - 전환: `transition-[width] duration-300 ease-out` + 본체 opacity·display 동기 전환
- 접힘 시 floating 토글 버튼만 잔존: `fixed top-1/2 left-0 -translate-y-1/2 z-50 hidden md:flex` (lucide `PanelLeftOpen` 아이콘, aria-label="사이드바 펼치기")
- 컨텐츠 영역(`__root.tsx`) 좌측 패딩: 펼침 `md:pl-[288px]` ↔ 접힘 `md:pl-0` 동기 전환 (`SidebarContext` `collapsed` 상태 공유 + `transition-[padding] duration-300 ease-out`)
- 본체: `frost-card relative flex h-full flex-col` + `borderRadius: 22`

**구조 (위에서 아래로)**

```
┌──────────────────┐
│ [+ 새 세션]      │  pill-primary, 전체 폭 또는 아이콘만
├──────────────────┤
│ 🕐 최근 세션     │  uppercase tracking-wider text-ash
│                  │  (접힘 시 hidden)
├──────────────────┤
│ ┌──────────────┐ │
│ │ [thumb] 제목 │ │  Link to /play/:storyId
│ │        Ep·시간│ │  hover bg-white/70
│ ├──────────────┤ │
│ │ ... 반복     │ │
│ └──────────────┘ │
│                  │
├──────────────────┤
│ 📊 게이지 (v0.1.5)│  /play/:id 라우트에서만 렌더. §6.15 GaugePanel
│  ┌──────────────┐│  - 호감도/굴복도 바 + 단계 뱃지
│  │ GaugePanel   ││  - 접힘 모드: 아이콘 + popover
│  └──────────────┘│  - 그 외 라우트(/, /story/:id 등)는 미렌더
├──────────────────┤
│ ✨ 새 스토리 탐색│  Footer, Link to /
└──────────────────┘
       ◀  ← center-edge collapse toggle (우측 -3px floating)
```

**Center-edge collapse toggle (사멜 변형 사항)**
- 위치 (펼침): `absolute top-1/2 -right-3 -translate-y-1/2 z-10` (frost-card 본체 기준)
- 위치 (접힘 — v0.1.2 A안): `fixed top-1/2 left-0 -translate-y-1/2 z-50 hidden md:flex` (본체 미렌더 시 floating 잔존)
- 모양: `h-8 w-8 rounded-full bg-white shadow-md border border-black/5`
- 아이콘: 접힘 시 `PanelLeftOpen`, 펼침 시 `PanelLeftClose`
- 클릭 시: `collapsed` 토글 + `localStorage[storageKey]`에 영속화

**SessionItem 데이터 타입**
```typescript
export type SessionItem = {
  id: string;           // session_id (UUID v4 또는 "default")
  storyId: string;      // 작품 id
  title: string;        // 작품 제목
  subtitle?: string;    // "Ep. 3" 등
  cover?: string;       // 썸네일 URL
  updatedAt: string;    // "방금 전", "2시간 전" 표시용 (서버에서 포맷팅)
  unread?: boolean;     // 미확인 알림 (placeholder, MVP 미사용)
};
```

**SessionSidebar Props**
```typescript
export interface SessionSidebarProps {
  sessions: SessionItem[];
  defaultCollapsed?: boolean;
  storageKey?: string;          // 기본 "vnrps.sidebar.collapsed"
  onNewSession?: () => void;
}
```

**API 매핑**
- 진입 시: `GET /sessions?sort=last_played` → SessionItem[] 변환 (의존성: `settings.userId`만, 세션 전환 시 불필요한 refetch 방지)
- "+ 새 세션" 클릭: `POST /sessions` → 신규 session_id 발급 → `setSession(storyId, sessionId)` → 100ms 마진 후 `fetchSessions()` (PR #19 9e24c16 race 회피 — sessions_index atomic write 완료 보장) → `router.navigate("/play/$id")`
- 세션 아이템 클릭: `<Link to="/play/$id" params={{ id: storyId }}>` + `handleSessionClick(s)`로 `setSession(s.storyId, s.id)` 호출 (`X-Session-Id` 헤더는 SettingsContext에서 자동 부착)
- 활성 세션 DELETE 시 (`EpisodeCard.tsx` / Play 헤드 메뉴): DELETE 200 응답 후 `clearSession()` 호출 → `localStorage[vnrps.active_session]` 제거 + 기본값(default) reset → `router.navigate("/")` (PR #20 69e0b02 — 죽은 세션 ID polling 종료 + 404 반복 차단)

**접힘 시 동작 (A안 — v0.1.2)**
- 사이드바 본체(`fixed left-0 top-0 z-40 ...`) 전체 미렌더. 컴포넌트가 floating 토글 하나만 반환
- floating 토글: `fixed top-1/2 left-0 -translate-y-1/2 z-50 hidden md:flex h-8 w-8 rounded-full bg-white shadow-md border border-black/5` (lucide `PanelLeftOpen`, aria-label="사이드바 펼치기")
- 컨텐츠 영역(`__root.tsx`) 좌측 패딩은 `md:pl-0`으로 동기 전환 (화면 공간 100% 회수)
- 모바일(<768px): floating 토글까지 함께 hidden (`hidden md:flex`)

**Empty state**
- sessions가 비어 있고 펼쳐진 상태일 때: `"아직 진행 중인 세션이 없어요. 스토리를 골라 첫 모험을 시작해보세요."` 표시

**Mobile 정책**
- 768px 미만: `hidden md:flex`로 완전 숨김. 모바일은 햄버거 드로어 형태 (Nice-to-Have)

---

### 6.3 SceneRenderer

**역할**: Play 화면의 배경 이미지 + 텍스트 박스 + 캐릭터 컷인 합성

**범위 (MVP)**: 현재 명세는 트랜스크립트 누적형 UI로 운영되므로, 별도 SceneRenderer 컴포넌트는 narration block 내부의 이미지 카드 렌더만 담당. 풀스크린 배경 + 텍스트 박스 오버레이형 비주얼 노벨 UI는 Nice-to-Have.

**현재 책임**
- narration TurnBlock 내 이미지 카드 렌더
- 이미지 fade-in 애니메이션 (0.3s ease-out)
- 늦게 도착한 이미지 사후 삽입 (`arrived_after_turn_complete: true` 케이스)

**props**
```typescript
type SceneRendererProps = {
  images: { url: string; placeholderIndex: number }[];
  fallbackBackground?: string;  // 작품 기본 배경 (MVP는 hero-sky.jpg)
};
```

**styles**
- 카드: `rounded-[22px] overflow-hidden frost-card p-2`
- 이미지: `w-full rounded-[16px] object-cover aspect-[16/9]`
- 다중 이미지: 세로로 누적 (`space-y-3`)

---

### 6.4 TextStreamer

**역할**: 텍스트 청크를 typewriter 효과로 표시하고 음성 재생 시간과 동기화

**책임**
- `text_chunk` SSE 이벤트 수신 → 현재 턴의 character/narration 본문에 청크 누적
- 청크별 타이핑 속도 조절: 기본 30 chars/sec
- 음성 재생 시 fragment duration 기반으로 typewriter 속도 보정 (`text_duration / chunk_chars`)
- voice_mode = "dialogue_only" 시 narration은 즉시 표시 (typewriter 스킵 옵션)
- **`*...*` 나레이션 회색·이탤릭 렌더링** (PR #20 0503a6b·79cc619):
  - 완결 패턴 `*content*` → `<span className="italic text-[#636363]">content</span>`
  - 미완성 패턴 `*content` (스트리밍 중 닫는 `*` 미도착) → 즉시 italic + 회색 적용 (`NARRATION_OPEN_RE = /\*([^*]+)$/`). typewriter 진행 중에도 나레이션 스타일이 한 박자 늦지 않게 즉시 반영
  - `formatNarration` 함수 export → user 버블에도 동일 패턴 적용(§5.3.4). 사용자 입력 `*손을 흔들며*` 같은 상황 묘사가 narration·character와 동일 스타일로 표시

**props**
```typescript
type TextStreamerProps = {
  text: string;
  speaking: boolean;          // 현재 음성 재생 중인지
  audioDuration?: number;     // 음성 총 시간(ms), 동기화용
  onComplete?: () => void;
};
```

**state**
- `displayedChars: number` — 현재까지 표시된 글자 수
- `isTyping: boolean` — typewriter 진행 중 여부

**키보드 단축키**
- 스페이스바: 현재 typewriter 즉시 완료 (스킵)
- ESC: 현재 음성 재생 중지 + typewriter 즉시 완료

---

### 6.5 AudioQueue

**역할**: SSE `audio_fragment` 이벤트로 받은 base64 wav를 순차 재생

**책임**
- fragment 수신 → 디코딩 → Web Audio API의 AudioContext에 push
- 순차 재생 (이전 fragment 종료 시 다음 fragment 시작)
- 사용자가 character block의 "듣기" 버튼 클릭 시 해당 턴의 fragment 캐시 재생
- 재생 중 다른 턴의 듣기 클릭: 현재 재생 중지 후 새 턴 재생

**state (전역 또는 Context)**
- `currentTurnId: string | null`
- `playing: boolean`
- `queue: AudioBuffer[]`
- `cache: Map<turnId, AudioBuffer[]>`

**시각 표현 (character block 내부)**
- 재생 인디케이터: pulsing 7-bar waveform (Portal Blue, animation delay 80ms staggered) — 재생 중일 때만 노출
- 듣기/중지 토글 버튼 (TurnBlock 우상단):
  - 재생 중: `Square` 아이콘 + "중지" 라벨. 클릭 시 `audioQueue.stop()` 호출 (큐 비우기 + 현재 sourceNode stop)
  - 미재생: `Volume2` 아이콘 + "듣기" 라벨. 클릭 시 `audioQueue.replayTurn(turn_id)` 호출 (캐시된 buffer 재생)
  - 일시정지 상태는 없음(stop만 존재). `audioQueue.stop()` 후 동일 턴 듣기 재클릭 시 `replayTurn`이 캐시에서 처음부터 재생

**Voice mode 정책**
- `full`: 나레이션 + 대사 모두 TTS 호출
- `dialogue_only`: 대사만 TTS 호출. 나레이션은 audio_fragment 미수신 → typewriter 즉시 진행

---

### 6.6 SuggestionsBar

**역할**: LLM이 출력한 추천답변 3개 + 토글 2개 + 사용자 prefill 또는 즉시 전송

**시각**
- 컨테이너: `flex gap-2 mb-3 overflow-x-auto pb-1` (가로 스크롤 가능, 텍스트 길면 horizontal scroll)
- 첫 chip: 라벨 "✨ 추천 답변" (Sparkles Portal Blue + 텍스트)
- 옵션 chip: `chip whitespace-nowrap` × 3
  - 능청·여유: 라벨 prefix 없음, 자연체
  - 도발·역공: `"..."` 형태로 직접 인용
  - 진중·감성: 액션 동작 형태 (`살짝 미소 짓는다`)

**API 매핑**
- SSE `suggestions` 이벤트 수신 시 옵션 3개 갱신
- 토글 1 (`suggestions.enabled`): SettingsPanel에서 관리. OFF → 컴포넌트 전체 hidden
- 토글 2 (`suggestions.click_auto_send`): SettingsPanel에서 관리
  - OFF (기본): chip 클릭 시 textarea에 텍스트 prefill (textarea.focus())
  - ON: chip 클릭 시 즉시 `POST /scene/turn` 호출

**props**
```typescript
type SuggestionsBarProps = {
  suggestions: string[];        // 3개 (또는 0개)
  autoSend: boolean;
  onSelect: (text: string) => void;
};
```

**키보드 단축키**
- `1`, `2`, `3`: 옵션 1·2·3 선택 (autoSend 정책 적용)
- `,`: 토글 1 (표시 ON/OFF) 빠르게 토글 (Should-Have)

**메타 태그 파싱**
- 백엔드 `[SUGGESTIONS: a|||b|||c]` 출력 → 메타 태그 파서가 제거 후 SSE `suggestions` 이벤트로 변환
- 프론트는 추출된 3개만 받음. 본문에는 노출되지 않음

---

### 6.7 TurnMenu (v0.2.3)

**역할**: 각 TurnBlock의 ⋯ 메뉴. Regenerate / 수정 / 삭제 / 분기 액션

**시각**
- 트리거: TurnBlock 우측 상단 `h-8 w-8 rounded-full bg-white/70` (hover 시 노출, 항상 노출 옵션도 SettingsPanel에서 가능)
- 본체: Radix DropdownMenu

**메뉴 항목 (턴 종류별 분기)**

마지막 LLM 응답 턴:
- 🔄 답변 재생성 (Regenerate)
- ✏ 수정
- 🗑 삭제
- 🌿 분기 (Branch)

마지막 user 입력 턴:
- ✏ 수정
- 🗑 삭제
- 🌿 분기

이전 모든 턴 (LLM·user 동일):
- ✏ 수정
- 🗑 삭제
- 🌿 분기

**액션 흐름**

**🔄 답변 재생성**
1. 클릭 시 `POST /scene/turn/regenerate` 호출 (SSE)
2. 마지막 LLM 응답 TurnBlock이 RegenCompareBar로 교체
3. 자세한 명세는 §6.8

**✏ 수정**
1. 클릭 시 TurnBlock 본문이 inline textarea로 교체
2. 메타 태그 (`[CREATE_IMG]` 등)는 제거된 상태로 노출 (사용자가 메타 태그 직접 편집 X)
3. 저장 / 취소 버튼 노출
4. 저장 시 `POST /turn/edit` 호출 → 영향받은 short_term/long_term 요약 재생성 (Gemma 4 호출, 비동기)
5. 후속 턴은 유지. 후속까지 바꾸려면 "분기" 유도 toast 띄움

**🗑 삭제**
1. 클릭 시 ConfirmDialog 노출 ("이 턴을 삭제할까요? 이후 턴은 유지됩니다.")
2. 확인 시 `POST /turn/delete` 호출 (모드: `single`)
3. 후속 턴 일괄 삭제 옵션 체크박스 (`mode: "cascade"`)

**🌿 분기**
1. 클릭 시 ConfirmDialog 노출 ("이 턴 시점에서 새 에피소드를 만들까요? 분기 시점 이전 데이터는 그대로 복사됩니다.")
2. 확인 시 `POST /scene/branch` 호출 (SSE)
3. 진행률 토스트 표시 (chroma_db / scene_cache / SQLite 복사 단계)
4. `branch_completed` 수신 시 자동으로 새 세션으로 전환 + SessionSidebar 갱신

**props**
```typescript
type TurnMenuProps = {
  turnId: number;
  role: "narration" | "character" | "user";
  isLastTurn: boolean;
  isLastLlmTurn: boolean;
  onRegenerate?: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onBranch: () => void;
};
```

---

### 6.8 RegenCompareBar (v0.2.3)

**역할**: 마지막 LLM 응답 턴의 Regenerate 후보 풀 UI. 캐러셀 + 후보 선택

**시각**

```
┌──────────────────────────────────────────────────────┐
│ frost-card                                           │
│ ┌─────────────────────────────────────────────────┐  │
│ │ 답변 비교 1 / 3                            ✕   │  │
│ │ ◀  [후보 N의 본문 + 이미지]                  ▶ │  │
│ │                                                 │  │
│ │                                                 │  │
│ │             [✓ 이 답변 선택]                    │  │
│ └─────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────┘
```

**상태 (frontend 측 hook: `useRegenCandidates`)**
```typescript
type RegenState = {
  candidates: RegenCandidate[];   // 후보 풀
  activeIndex: number;            // 현재 표시 중 후보 (0~N-1)
  isGenerating: boolean;          // 새 후보 생성 중인지
};

type RegenCandidate = {
  candidateId: number;
  text: string;                   // 메타 태그 제거된 본문
  images: SceneImage[];
  suggestions: string[];
  createdAt: string;
};
```

**구조**
- 헤더 행: 좌측 "답변 비교 N / M" + 우측 ✕ 닫기 버튼
- 본문 영역: 캐러셀 형태. ◀ ▶ 화살표로 후보 간 전환 (또는 swipe)
- 본문 자체는 TurnBlock과 동일한 character/narration 스타일
- 푸터 행: 중앙 정렬 pill-primary "✓ 이 답변 선택"

**키보드 단축키**
- `←` / `→`: 후보 간 전환
- `Enter`: 현재 활성 후보 선택
- `ESC`: 닫기 (선택 보류 → 다음 턴 진입 시 처음 후보 자동 선택? 또는 무엇도 선택 안 됨? → API_SPEC §5.14 참조)

**액션**
- ◀ ▶ 클릭 / 키보드 전환: 로컬 state만 갱신 (API 호출 X). 새 후보 추가하려면 입력창의 🔄 버튼 사용
- "✓ 이 답변 선택" 클릭: `POST /scene/turn/regenerate/select` → 응답 받으면 RegenCompareBar 사라지고 일반 TurnBlock으로 복원

**닫기 (✕) 동작**
- 첫 후보를 강제 선택 처리 (API_SPEC §5.14의 옵션 명세 참조)
- 또는 보류 상태 유지 → 다음 턴 진입 시 자동 cleanup

**ConfirmDialog (5개 이상 누적 시)**
- `regenerate.max_candidates = 0` (무제한)이지만 5개 이상 누적 시 UI 경고 toast "이미 N개 후보가 있어요. 정말 추가로 생성할까요?" (config 옵션)

**휘발성 정책**
- RegenCompareBar 활성 중에 다음 턴 입력하면 → 자동으로 첫 후보 또는 활성 후보를 선택 처리 후 다음 턴 진행
- 새로고침 시: `GET /scene/state` 응답의 `regen_state` 필드로 복원 (마지막 턴 후보 풀)

**Props**
```typescript
type RegenCompareBarProps = {
  candidates: RegenCandidate[];
  activeIndex: number;
  isGenerating: boolean;          // 새 후보 생성 중 표시 플래그
  onChangeIndex: (i: number) => void;
  onSelect: (candidateId: number) => void;
  onClose: () => void;
};
```

---

### 6.9 MemoryEditor

**역할**: 4계층 메모리 조회·편집·삭제·추가 모달

**진입 경로**: Story Head Bar의 ⋯ 메뉴 → "메모리 편집"

**시각**: 풀스크린 모달 (Radix Dialog) 또는 화면 우측 80% 슬라이드 패널

```
┌──────────────────────────────────────────────────────┐
│ 메모리 편집                                     ✕    │
├──────────────────────────────────────────────────────┤
│ [Tabs]                                               │
│  ◉ Working Context  ○ Short-term  ○ Long-term       │
│  ○ Relations  ○ Goals                                │
├──────────────────────────────────────────────────────┤
│ [편집 모드 토글] ✏ 편집                              │
│ ─── 또는 다중 선택 활성 시 ───                       │
│ [N개 선택] [취소] [🗑 삭제]                          │
├──────────────────────────────────────────────────────┤
│ ┌──────────────────────────────────────────────────┐ │
│ │ ☐ [Slot 1]  turn_id: 87, day: 3                  │ │
│ │   요약문: "교실에서 라나가..."                    │ │
│ │   metadata: time_of_day: 점심, tags: [...]       │ │
│ │   created_at: 2026-05-14T...               ⋯    │ │
│ ├──────────────────────────────────────────────────┤ │
│ │ ☐ [Slot 2]  ...                                   │ │
│ └──────────────────────────────────────────────────┘ │
├──────────────────────────────────────────────────────┤
│ [+ 새 슬롯 추가]                                     │
└──────────────────────────────────────────────────────┘
```

**Tabs (5개)**
- Working Context: turns 테이블 슬라이스 뷰. 4계층 중 시스템 관리. **MVP는 읽기 전용 노출** (사용자 절대 권한 결정 옵션 C에 따라 Phase 1 후반 편집 활성 가능)
- Short-term: 씬 종료 시마다 추가되는 요약 슬롯 (5~6개)
- Long-term: embedding으로 검색되는 누적 메모리 (수십~수백 개)
- Relations: 캐릭터 간 관계 카드 (정체성·방향성)
- Goals: 단기·장기 목표

**다중 선택 모드 (크랙 패턴 벤치마킹)**
- "✏ 편집" 클릭 시 각 슬롯 좌측에 체크박스 노출
- 1개 이상 체크 시 헤더가 `[선택 N개] [취소] [🗑 삭제]`로 변환
- "취소": 다중 선택 해제, 편집 모드 종료
- "🗑 삭제": ConfirmDialog 후 `POST /memory/delete` 다중 호출

**개별 슬롯 ⋯ 메뉴**
- ✏ 수정 → inline textarea로 슬롯 편집
- 🗑 삭제 → ConfirmDialog
- ⬆ 이 메모리 위에 추가 → 빈 슬롯 삽입 + 편집 모드 진입
- ⬇ 이 메모리 아래에 추가 → 빈 슬롯 삽입 + 편집 모드 진입

**필드별 편집 가능성 (옵션 C — 사용자 절대 권한)**
- Working Context: 시스템 직접 관리. UI 노출 X 또는 읽기 전용
- Short-term/Long-term/Relations/Goals: 모든 필드 수정 가능
  - summary, metadata, tags, created_at, turn_id, day, time_of_day 등 전체
- 단, embedding 벡터는 자동 재생성 (사용자 수정 X)

**API 매핑**
- 진입 시: `POST /memory/list` (tier별)
- 슬롯 상세 보기: `GET /memory/detail/{entry_id}`
- 수정: `POST /memory/edit`
- 추가: `POST /memory/add`
- 삭제 (단일/다중): `POST /memory/delete`

**props**
```typescript
type MemoryEditorProps = {
  isOpen: boolean;
  onClose: () => void;
  initialTier?: "working" | "short" | "long" | "relations" | "goals";
};
```

---

### 6.10 SettingsPanel

**역할**: 사용자 설정 패널 (voice_mode, image_enabled, suggestions, debug, font_size 등)

**진입 경로**: Story Head Bar의 ⋯ 메뉴 → "설정", 또는 SiteHeader 프로필 버튼 클릭

**시각**: 우측에서 슬라이드 인 (Radix Sheet) 또는 풀스크린 모달

**구조 (섹션 묶음)**

**1. 음성 (TTS)**
- `voice_mode` 선택 (Radio: `full` / `dialogue_only`)
- `voice_speed` 슬라이더 (0.8x ~ 1.5x, 기본 1.0x) — Nice-to-Have

**2. 장면 이미지**
- `image.enabled` 토글 (스위치, 기본 ON)
- 매 턴 생성 정책 안내 (캡션)

**3. 추천답변**
- 토글 1 `suggestions.enabled` (표시 ON/OFF, 기본 ON)
- 토글 2 `suggestions.click_auto_send` (자동 전송 ON/OFF, 기본 OFF, 토글 1 OFF 시 비활성)

**4. AI 모델**
- 현재 LLM 표기 (provider + 모델명 병기, v0.1.6 갱신): `"Claude · Opus 4.7"` / `"Claude · Sonnet 4.5"` / `"Claude · Sonnet 4.6"` / `"Gemini · 3.1 Pro"`
- "전환" 버튼 → LLMSwitcher 진입
- API 사용량 (debug_mode 시만): 누적 토큰 / 비용 추정

**5. 디버그**
- `debug.enabled` 토글 (기본 OFF)
- 토글 ON 시: `log_prompts`, `log_token_usage`, `expose_max_tokens` 세부 토글 노출
- "디버그 콘솔 열기" 버튼 → DebugConsole 진입

**6. UI**
- 글꼴 크기 (Nice-to-Have): small / medium / large
- 글꼴 패밀리 변경 (Nice-to-Have)
- 사이드바 기본 상태 (펼침/접힘) — `localStorage` 키 관리

**7. 세션·데이터**
- "이 세션 삭제" 버튼 (위험, 빨간색) → ConfirmDialog
- "모든 데이터 내보내기" 버튼 (Should-Have) → SQLite 백업 다운로드
- "데이터 초기화" 버튼 (위험)

**API 매핑**
- 진입 시: `GET /settings`
- 변경 시: `PATCH /settings` (debounce 500ms, 또는 명시적 저장 버튼)

**props**
```typescript
type SettingsPanelProps = {
  isOpen: boolean;
  onClose: () => void;
};
```

**SettingsContext (전역 상태)**

ARCHITECTURE §3.1의 `SettingsContext` 모듈은 SettingsPanel UI와 1쌍을 이루는 React Context. 모든 페이지·컴포넌트가 설정값을 읽고, SettingsPanel만이 갱신 권한을 가짐.

```typescript
type SettingsContextValue = {
  // TTS
  voice_mode: "full" | "dialogue_only";
  // Image
  image_enabled: boolean;
  // Suggestions
  suggestions_enabled: boolean;
  suggestions_click_auto_send: boolean;
  // Debug
  debug_enabled: boolean;
  log_prompts: boolean;
  log_token_usage: boolean;
  // 상태 업데이트
  patch: (delta: Partial<SettingsContextValue>) => Promise<void>;
};
```

- `patch` 호출 시 내부적으로 `PATCH /settings` 디바운스 호출 + 낙관적 갱신
- 컴포넌트는 `useSettings()` 훅으로 값 구독
- 페이지 진입 시 `GET /settings` 1회 호출로 초기값 hydration (App 루트에서)

---

### 6.11 DebugConsole

**역할**: 프롬프트·응답·토큰 사용량 가시화 (debug_mode 활성 시만)

**진입 경로**: SettingsPanel → "디버그 콘솔 열기", 또는 단축키 `Cmd/Ctrl + Shift + D`

**시각**: 화면 하단에 드로어 형태 (높이 40~70vh, 사용자 resize 가능)

**구조 (Tabs)**

**1. Prompts 탭**
- 현재 활성 LLM에 전송된 프롬프트 (System + User) 전체
- 9단계 조립 순서별로 색상 코딩 (ARCHITECTURE §3.3, API_SPEC §8.1)
- 복사 버튼 (코드 블록 우측 상단)

**2. Responses 탭**
- LLM raw 응답 (메타 태그 포함)
- 메타 태그 파싱 결과 (별도 박스)
- typewriter 적용된 최종 텍스트 (참고)

**3. Token Usage 탭**
- 직전 N턴의 토큰 사용량 (input/output)
- 누적 합계 + 비용 추정 (모델별 단가)
- 그래프 (Recharts LineChart, 옵션)

**4. Memory 탭** (v0.1.3 갱신)
- 현재 working_context 윈도우 내용
- short_term 슬롯: `slot_type` 라벨 표시 (`turn_window` / `daily_summary` 구분, ARCHITECTURE §3.4.1 정합)
- long_term 슬롯: `"Day N"` 키워드 grep 입력창 + ChromaDB k-NN 검색 양방향
- 마지막 Gemma 4 요약 호출 결과 (`trigger` 종류 표기: `turn_window_threshold` / `time_advance_day`)
- ChromaDB 검색 결과 top-5 (직전 턴 기준)

**5. SSE Stream 탭**
- 직전 턴의 SSE 이벤트 시퀀스 (raw)
- 각 이벤트별 timestamp + payload

**6. Errors 탭**
- 거부 감지 로그, API 에러, 외부 서비스 타임아웃 등
- ARCHITECTURE/API_SPEC의 에러 코드 매핑

**API 매핑**
- Prompts/Responses: SSE `debug_capture` 이벤트 (v0.2.18, API_SPEC §6.3.18). `debug.enabled` 시 `turn_complete` 직전 1회 발화. Prompts 탭 = `prompt_sections`(`log_prompts` 종속), Responses 탭 = `raw_response`/`parsed_meta_tags`/`final_text`. 프론트 `useDebugConsoleData`의 `appendPrompt`/`appendResponse` setter가 수신
- Token Usage: SSE `token_usage` 이벤트 누적
- Memory: `POST /memory/list` (각 tier)
- SSE Stream: 클라이언트 측 EventSource raw 캡처
- Errors: 클라이언트 측 catch 로그

**참고**: 본 콘솔은 사용자 자기 진단 + Agent 디버깅 모두를 목적으로 함. CLAUDE.md §12 Forbidden과 별개로 사용자 절대 권한 영역.

---

### 6.12 LLMSwitcher

**역할**: Claude / Gemini 메인 LLM 수동 전환

**진입 경로**:
1. SettingsPanel의 "AI 모델" 섹션 → "전환"
2. SSE `refusal_detected` 수신 후 turn_paused 다이얼로그 → "Gemini로 전환"

**시각**: 작은 다이얼로그 (Radix Dialog, max-w-md)

**구조**
- 헤딩: "AI 모델 전환"
- 본문: 안내문 + Provider Radio 그룹
  - ◉ Claude (메인) — "라나 캐릭터 연기에 최적화"
  - ○ Gemini 3.1 Pro (보조) — "Safety 우회, NSFW 세부묘사 자유도 높음"
- **Claude 모델 Radio 그룹** (v0.1.6 신규, provider=claude 선택 시만 노출):
  - ◉ Claude Opus 4.7 — "최고 품질, 비용↑"
  - ○ Claude Sonnet 4.5 — "균형형, 비용↓ (QA용)"
  - ○ Claude Sonnet 4.6 — "균형형 최신, 비용↓ (QA용)"
- 변경 범위 Radio (v0.1.3 갱신, ARCHITECTURE §3.4.1 / §4.6.1 정합):
  - ◉ 이 씬에 한정 (`scope: "scene"`) — "5턴 후 또는 다음날 시작 시 Claude로 자동 복귀"
  - ○ 영구 변경 (`scope: "permanent"`) — "config.yaml에 저장, 사용자 명시 재전환 시까지 유지"
  - **scope 토글 비활성 조건** (v0.1.6 신규): Claude 모델을 변경하면 scope 토글이 disabled 상태가 되고 "모델 변경 시 영구 적용" 배지로 고정. provider만 변경 시 기존 동작 유지
- 푸터: pill-ghost "취소" + pill-primary "전환"

**API 매핑**
- 전환 시: `POST /llm/switch` (body: `{ target_provider, target_model?, scope? }`, API_SPEC §5.8 정합)
  - `target_model`은 provider=claude일 때만 의미. 미지정 시 현재 모델 유지
  - `target_model` 지정 시 `scope`는 항상 `permanent` 강제 (백엔드에서 적용)
- 응답의 `active_model`을 받아 SettingsContext.claudeModel 갱신
- 활성 LLM 표기 갱신 (`scene_state.active_llm` + 모델명 함께)

**거부 감지 케이스 다이얼로그**
- SSE `refusal_detected` 후 retry 1회까지 자동, 재거부 시 `turn_paused` 이벤트
- 다이얼로그: "이 응답이 거부됐어요. 어떻게 할까요?"
  - pill-ghost "다시 시도" — 같은 LLM에서 재호출
  - pill-primary "Gemini로 전환" — LLMSwitcher와 동일
  - pill-ghost "건너뛰기" — 이 턴 응답 폐기, 다음 입력 대기

---

### 6.13 EpisodesBrowser / EpisodeCard (Should-Have, v0.2.3)

**역할**: 작품·에피소드 카드 그리드 모아보기

**진입 경로**:
- Story Head Bar ⋯ 메뉴 → "에피소드 모아보기"
- SiteHeader nav → "내 작품" (Should-Have 진입 시)

**시각**: 풀 페이지 라우트 `/episodes` 또는 풀스크린 모달

**구조**
```
┌──────────────────────────────────────────────────────┐
│ 내 작품                                              │
├──────────────────────────────────────────────────────┤
│ [작품 카드 — 라나]                                   │
│ ▼ (펼침 토글)                                        │
│   ┌─────────┬─────────┬─────────┐                   │
│   │ Ep 1    │ Ep 2    │ + 새    │                    │
│   │ thumb   │ thumb   │ 에피소드│                   │
│   │ 제목    │ 제목    │         │                    │
│   │ 턴 N    │ 턴 M    │         │                    │
│   │ 시간    │ 시간 ⋯  │         │                    │
│   └─────────┴─────────┴─────────┘                   │
└──────────────────────────────────────────────────────┘
```

**작품 카드**: stories.ts의 `Story` 데이터 (cover, title, 작가 등)
- 클릭 시 펼침/접힘 토글 (Radix Accordion)
- 펼침 시 해당 작품의 모든 세션을 EpisodeCard 그리드로 노출

**EpisodeCard**
- 썸네일: `session.thumbnail_path` 우선, 없으면 작품 cover 상속
- 제목: `session.title` (사용자 지정 또는 "에피소드 N")
- 메타: `턴 {turn_count} · {last_played_at relative}`
- ⋯ 메뉴: [제목 변경 / 썸네일 변경 / 분기 / 삭제]

**제목 변경 모달**
- inline edit 또는 작은 다이얼로그
- `PATCH /sessions/{id}` body: `{ title: "..." }`

**썸네일 변경 모달**
- 그리드 형태로 `scene_cache/` 갤러리 표시 (`_regen_` 패턴 제외)
- 클릭 시 선택 + 미리보기
- "기본값 (작품 썸네일)으로" 옵션 별도
- 저장 시 `PATCH /sessions/{id}` body: `{ thumbnail_path: "..." }`

**EpisodeCard 클릭**
- `<Link to="/play/$id" params={{ id: storyId }}>` + `X-Session-Id` 헤더에 session_id 부착

**+ 새 에피소드 카드**
- 클릭 시 빈 default 세션 생성 → `POST /sessions` → 자동 전환

**API 매핑**
- 진입 시: `GET /sessions` (모든 세션)
- + 새 에피소드: `POST /sessions`
- 메타 변경: `PATCH /sessions/{id}`
- 삭제: `DELETE /sessions/{id}` + ConfirmDialog

---

### 6.14 ConfirmDialog / Toast

**ConfirmDialog (Radix AlertDialog)**

**사용처**
- 턴 삭제 ("이 턴을 삭제할까요? 이후 턴은 유지됩니다.")
- 세션 삭제 ("이 에피소드를 영구 삭제할까요? 복구 불가능합니다.")
- 분기 ("이 시점에서 새 에피소드를 만들까요?")
- 데이터 초기화 ("정말 모든 데이터를 초기화할까요? 복구 불가능합니다.")

**구조**
- 헤딩: 질문 형태
- 본문: 영향 범위 설명
- 푸터:
  - 좌: pill-ghost "취소"
  - 우: pill-primary 또는 destructive 색 (위험 액션은 빨간색 변형)

**Destructive 색 변형**
- 배경: `#ef4444` 또는 `var(--destructive)` (styles.css)
- 텍스트: white
- DESIGN.md의 Portal Blue 단일 강조 원칙 예외 — 위험 액션에만 한정

**Toast (Sonner)**

**사용처**
- API 성공: "메모리가 저장됐어요" (1.5s)
- API 실패: "저장에 실패했어요. 다시 시도해주세요." (3s, 우측 X 버튼)
- 분기 진행률: "이미지 복사 중... (12/45)" (지속, branch_completed 수신 시 dismiss)
- TTS 실패 (외부 서비스): "TTS 호출 실패. 텍스트만 표시합니다." (3s)
- 거부 감지 후 자동 retry: "응답 재시도 중..." (지속)

**Toast 위치**: 우측 하단 (Sonner 기본)

---

### 6.15 GaugePanel (v0.1.5 신규)

**위치**: SessionSidebar의 하단 고정 슬롯 (사이드바 접힘 모드에서는 아이콘만 표시, 클릭 시 popover로 펼침). 응답 본문 내 info 블록 출력 패턴은 채택하지 않음 (몰입 저해 + 토큰 낭비 + 사용자 편집 충돌 가능성).

**책임**: 호감도·굴복도 게이지 + 현재 단계 + 단계 허용/금지 표를 실시간 표시. ARCHITECTURE §3.4.2 / §4.17 게이지·단계 시스템의 사용자 가시성 단독 담당.

**Props**
```ts
interface GaugePanelProps {
  collapsed?: boolean;          // SessionSidebar 접힘 모드 여부
}
```

캐릭터 상태(`GaugeCharacterState[]`)는 `useGauge()` Context hook으로 수신 (`frontend/src/contexts/GaugeContext.tsx`). Provider는 `__root.tsx`에서 트리 최상단에 마운트. 데이터 형태는 다음과 같다.

```ts
interface GaugeCharacterState {
  character_id: string;       // 예: "lana"
  display_name: string;       // 예: "라나"
  affection: number;          // 0~100
  submission: number;         // 0~100
  stage: number;              // 0~5
  stage_name: string;         // 예: "친밀"
  allowed: string[];          // 현재 단계 허용 행동 (Phase 2 합성 시 채워짐)
  forbidden: string[];        // 현재 단계 금지 행동 (Phase 2 합성 시 채워짐)
}
```

**구조 (단일 캐릭터 기준, Phase 1 MVP)**
```
┌─ GaugePanel ──────────────────────┐
│  라나                              │
│  ┌─ 호감도 ─────────────┐         │
│  │ ████████░░░░ 53/100  │ 💕      │
│  └──────────────────────┘         │
│  ┌─ 굴복도 ─────────────┐         │
│  │ ███░░░░░░░░░ 15/100  │ 🔥      │
│  └──────────────────────┘         │
│  현재 단계: [4] 친밀               │
│  ─────────────────────────         │
│  허용 행동 ▾  (클릭 시 확장)        │
│   • 가벼운 신체 접촉                │
│   • 일상 대화·놀림                  │
│  금지 행동 ▾                       │
│   • 노골적 성적 행위               │
└────────────────────────────────────┘
```

**상호작용**
- 게이지 바: 단계 변경 시 부드러운 transition (200ms, `ease-out`)
- 단계 변경 발생 시 단계 뱃지에 일시적 강조 펄스 (1회, 800ms)
- 허용·금지 행동 토글 (`accordion`)은 기본 접힘. 사용자 클릭 시 확장
- 접근성: `aria-live="polite"`로 게이지 변경 사실을 스크린 리더에 통보. 단계 변경은 `aria-live="assertive"` (단계 전환은 RP 진행에 중요한 사건)

**디자인 토큰**
- 호감도 바 색상: `var(--accent-affection)` (분홍 계열, styles.css)
- 굴복도 바 색상: `var(--accent-submission)` (보라 계열, styles.css)
- 단계 뱃지: 단계별 6색 계열 (낮은 단계 cool → 높은 단계 warm). styles.css에 `--stage-0` ~ `--stage-5` 정의

**데이터 흐름**
- 초기 로드 (v0.2.15 임시): `POST /memory/list(tier=relations)`로 `rel_gauge_<character>` 항목 추출 후 `summary` JSON 파싱 (API_SPEC §5.3 fallback). 단계 허용/금지(`allowed` / `forbidden`) 표는 빈 배열로 시작
- 초기 로드 (Phase 2 목표): `GET /scene/state`가 `relations[]` + `stages` 합성 반환 (API_SPEC §5.2). 백엔드 `memory_repo.get_gauge_state()` + `story_loader.load_stages()` 결과를 한 번에 직렬화
- 실시간 갱신: SSE `memory_updated.trigger="gauge_changed"` 수신 시 `gauge_state` 페이로드로 캐릭터 행 갱신 (§7.4 매핑)
- 단계표 (`allowed` / `forbidden`): Phase 2에서 `GET /scene/state` 응답에 stages.yaml의 현재 단계 행 합성. v0.2.15는 fallback으로 빈 배열 표시 (게이지 바·단계 뱃지·단계명은 정상 동작)

**다중 캐릭터 (Phase 2)**
- 캐릭터별 카드를 세로 스택. 캐릭터 수가 늘어나면 사이드바 스크롤 영역에 편입
- MVP는 단일 캐릭터(라나) 기준 단일 카드만 표시

---


## 7. SSE 이벤트 ↔ 컴포넌트 매핑

API_SPEC.md §6.3의 SSE 이벤트 18종을 프론트 컴포넌트 동작에 매핑.

### 7.1 정상 턴 이벤트 (9종)

| 이벤트 | 페이로드 핵심 필드 | 처리 컴포넌트 | UI 동작 |
|---|---|---|---|
| `turn_started` | `turn_id`, `active_llm` | Play.tsx | 로딩 인디케이터 표시, 입력창 비활성, "AI 응답 중..." caption |
| `text_chunk` | `text`, `chunk_index`, `role` (narration/character) | TextStreamer | 본문에 청크 누적, typewriter 진행 |
| `audio_fragment` | `audio_b64`, `fragment_index`, `duration_ms` | AudioQueue | 큐 push, 순차 재생 시작 |
| `scene_image` | `image_b64` 또는 `image_url`, `placeholder_index`, `arrived_after_turn_complete` | SceneRenderer | `[IMG]` placeholder 위치에 인라인 삽입, fade-in |
| `refusal_detected` | `retry_count`, `pattern_matched` | Play.tsx | retry≤1: Toast "응답 재시도 중...", retry>=2: turn_paused 후속 |
| `suggestions` | `options: [...]` (3개), `tones: [...]` | SuggestionsBar | 옵션 3개 갱신, 토글 1 ON일 때만 표시 |
| `memory_updated` | `tier`, `entry_id`, `action`, `title`, `trigger`, `gauge_state?` | trigger별 분기: `gauge_changed` → GaugePanel 갱신 (`gauge_state` 페이로드로 캐릭터 행 업데이트 + 단계 변경 시 펄스 강조). 그 외 trigger (`turn_window_threshold` / `time_advance_day` / `slot_overflow` / `user_edit` / `turn_edit` / `turn_delete`) → MemoryEditor (열려 있을 때 해당 tier 새로고침). 자세한 trigger 의미는 API_SPEC §6.3.7 참조 |
| `token_usage` | `prompt_tokens`, `completion_tokens`, `cost_estimate` | DebugConsole | Token Usage 탭 누적 |
| `turn_complete` | `turn_id`, `final_text`, `duration_ms` | Play.tsx | 로딩 해제, 입력창 활성, scroll to bottom, TurnMenu 활성 |

### 7.2 Regenerate 이벤트 (신규 2종 + 재사용 4종)
신규 이벤트는 `regen_started`, `regen_completed` 2종. `text_chunk`, `audio_fragment`, `scene_image`, `suggestions`는 정상 턴 이벤트를 `candidate_id` 필드 추가하여 재사용.

| 이벤트 | 페이로드 핵심 | 처리 컴포넌트 | UI 동작 |
|---|---|---|---|
| `regen_started` | `candidate_id`, `existing_count` | RegenCompareBar | RegenCompareBar 활성 (없으면 마운트), 새 후보 생성 인디케이터 |
| `text_chunk` (재사용) | + `candidate_id` | RegenCompareBar | 활성 후보의 본문에 누적 |
| `audio_fragment` (재사용) | + `candidate_id` | (대기) | regen 중에는 audio 보존 X (config: preserve_audio: false), 선택 시 TTS 재호출 |
| `scene_image` (재사용) | + `candidate_id` | RegenCompareBar | 활성 후보 본문 내 placeholder 위치 삽입 |
| `suggestions` (재사용) | + `candidate_id` | RegenCompareBar | 후보별 suggestions 보관 |
| `regen_completed` | `candidate_id`, `total_count` | RegenCompareBar | 인디케이터 해제, "이 답변 선택" 버튼 활성 |

### 7.3 Branch 이벤트 (3종)

| 이벤트 | 페이로드 핵심 | 처리 컴포넌트 | UI 동작 |
|---|---|---|---|
| `branch_started` | `new_session_id`, `from_turn_id` | Play.tsx | 진행 Toast 시작 ("새 에피소드 생성 중...") |
| `branch_progress` | `stage` ("sqlite"/"chroma"/"images"), `progress_pct` | Play.tsx | Toast 업데이트 |
| `branch_completed` | `new_session_id`, `session_meta` | Play.tsx + SessionSidebar | Toast dismiss, 새 세션으로 자동 전환, SessionSidebar 갱신 |

### 7.4 보조 이벤트 (4종, v0.2.18 갱신)

| 이벤트 | 페이로드 핵심 | 처리 컴포넌트 | UI 동작 |
|---|---|---|---|
| `turn_paused` | `reason` ("refusal_max_retry" 등) | Play.tsx | LLMSwitcher 다이얼로그 활성 (재시도 / Gemini 전환 / 건너뛰기) |
| `branch_failed` | `error_code`, `partial_progress` | Play.tsx | Toast 에러, 부분 진행분 정리 안내 |
| `error` | `stage` (llm_call/tts_call/image_call/memory/internal/branch), `code`, `message`, `fatal`, `fallback_applied` | Play.tsx | `fatal: false` → Toast 경고 + 폴백 진행 (예: `tts_call` 실패 시 AudioQueue 무음, `image_call` 실패 시 [IMG] 자리 빈 공간 유지). `fatal: true` → SSE 종료 + 입력창 복원 + ConfirmDialog 에러 메시지 |
| `debug_capture` | `turn_id`, `prompt_sections`, `raw_response`, `parsed_meta_tags`, `final_text` | DebugConsole | `debug.enabled` 시 `turn_complete` 직전 1회. `appendPrompt`(Prompts 탭, `log_prompts` 시) + `appendResponse`(Responses 탭) setter 호출. (v0.2.18 신규, API_SPEC §6.3.18) |

### 7.5 SSE 처리 hook (구현 가이드)

`useSceneStream` (frontend/src/hooks/) — 이벤트별 dispatch 패턴:

```typescript
const eventSource = new EventSource('/scene/turn', { withCredentials: false });

eventSource.addEventListener('text_chunk', (e) => {
  const data = JSON.parse(e.data);
  textStreamer.append(data.text, data.role, data.candidate_id);
});

eventSource.addEventListener('audio_fragment', (e) => {
  audioQueue.push(decodeBase64(JSON.parse(e.data).audio_b64));
});
// ... 18종 동일 패턴
```

`useRegenCandidates` — RegenCompareBar의 후보 풀 상태 관리. `regen_started` 시 새 후보 push, `regen_completed` 시 인디케이터 해제.

---

## 8. 인터랙션 패턴

### 8.1 텍스트 입력 → 응답 표시 흐름

1. 사용자가 textarea에 입력 + Enter (또는 ➤ 버튼)
2. 클라이언트: 입력값 검증 (빈 입력 차단) → user TurnBlock 즉시 push (낙관적 UI) → 입력창 클리어 + 비활성
3. `POST /scene/turn` SSE 연결 → 이벤트 18종 처리
4. `turn_started`: 로딩 인디케이터 (라나 아바타 자리에 typing 점 3개)
5. `text_chunk` 도착: 새 character/narration TurnBlock 마운트 + typewriter 시작
6. `audio_fragment` 도착: 무음 → 음성 재생 시작, waveform 활성
7. `scene_image` 도착: 본문 내 [IMG] 위치 (placeholder_index) 또는 narration block 상단에 fade-in
8. `suggestions` 도착: SuggestionsBar 갱신
9. `turn_complete`: 로딩 해제, 입력창 활성, 자동 스크롤

### 8.2 키보드 단축키 (전역)

| 키 | 동작 | 활성 컨텍스트 |
|---|---|---|
| `Enter` | 메시지 전송 | textarea focus |
| `Shift + Enter` | 줄바꿈 (브라우저 기본) | textarea focus |
| `Ctrl + Enter` / `Cmd + Enter` | 줄바꿈 (명시적 `\n` 삽입 + 커서 위치 복원, PR #20 1df6e3a) | textarea focus |
| `Esc` | 모달·다이얼로그 닫기 / 현재 음성 정지 | 전역 |
| `Space` | 현재 typewriter 즉시 완료 | Play 화면, modal 없을 때 |
| `1` `2` `3` | SuggestionsBar 옵션 선택 | Play 화면, modal 없을 때, suggestions 활성 |
| `Cmd/Ctrl + Shift + D` | DebugConsole 토글 | 전역, debug_mode 활성 시 |
| `Cmd/Ctrl + K` | 검색 (Should-Have) | 전역 |
| `Cmd/Ctrl + ,` | SettingsPanel | 전역 |
| `←` `→` | RegenCompareBar 후보 전환 | RegenCompareBar 활성 |

**충돌 회피**
- 입력창(textarea) focus 상태에서는 `Space`, `1`, `2`, `3` 등 단축키 비활성 → 일반 텍스트 입력 우선
- Modal 활성 시 `Esc`는 modal 닫기 우선

### 8.3 로딩·에러 상태 표시

**로딩 패턴**
- 페이지 진입 로딩: Skeleton (`skeleton.tsx` UI 컴포넌트 활용)
- API 호출 로딩: pill-btn 내 spinner (Loader2 icon spin) + disabled
- SSE 응답 대기: 라나 아바타 자리에 typing 점 애니메이션 (`...`)

**에러 패턴**
- API 실패: Toast (Sonner) + 본문 영역에 retry 버튼
- SSE 연결 실패: "AI 응답을 받지 못했어요. 네트워크를 확인하고 다시 시도해주세요." + retry 버튼
- 외부 서비스 다운 (TTS/ComfyUI): graceful degradation — 텍스트만 진행, Toast 안내

### 8.4 빈 상태 (Empty State)

| 컨텍스트 | 빈 상태 메시지 |
|---|---|
| SessionSidebar | "아직 진행 중인 세션이 없어요." |
| MemoryEditor (각 tier) | "아직 메모리가 없어요." + "+ 새 슬롯 추가" 버튼 |
| EpisodesBrowser | "에피소드가 없어요. + 새 에피소드 시작하기" |
| 추천답변 OFF | SuggestionsBar 자체 hidden |
| RegenCompareBar 후보 0 | RegenCompareBar 자체 hidden (Regenerate 호출 안 됨) |

### 8.5 스크롤·자동 스크롤 정책

**Play 트랜스크립트**
- 신규 턴 도착 시 자동 `scrollIntoView({behavior: "smooth"})` (endRef)
- 사용자가 스크롤 위로 올린 상태에서는 자동 스크롤 비활성 (스크롤 위치 추적)
- 우측 하단 floating "↓ 새 메시지" 버튼 노출 시 클릭으로 하단 이동 (Should-Have)

**SessionSidebar**
- nav 영역 `overflow-y-auto` (긴 세션 목록 스크롤)
- 현재 활성 세션이 화면 밖이면 자동 스크롤 (route change 시)

---

## 9. 접근성·키보드 단축키

### 9.1 WAI-ARIA 정책

- 모든 버튼: `aria-label` 명시 (icon-only 버튼 특히 중요)
- Modal·Dialog: Radix UI 기본 ARIA (focus trap, role="dialog", aria-modal)
- DropdownMenu: Radix UI 기본 (role="menu", aria-expanded)
- live region: `text_chunk` 누적 영역에 `aria-live="polite"` (스크린 리더가 신규 응답 읽기)

### 9.2 포커스 가시성

- 모든 인터랙티브 요소: `:focus-visible` 시 Portal Blue 2px ring (`outline: 2px solid var(--color-portal-blue); outline-offset: 2px`)
- pill-btn focus: 기존 box-shadow에 ring 추가

### 9.3 키보드 전용 사용성

- Tab 순서: 좌상단 SessionSidebar → 콘텐츠 영역 → 입력창 → Composer 버튼
- Tab 순서가 시각적 흐름과 일치하도록 DOM 구조 정렬
- Modal 활성 시 focus trap (Radix UI 기본)

### 9.4 색상 대비

- 본문 텍스트 (`#000000` on `#f7f7f7`): WCAG AAA 충족
- 캡션 (`#636363` on `#f7f7f7`): WCAG AA 충족
- Portal Blue on 흰색: WCAG AA 충족 (대비비 4.54:1)
- 본문 텍스트가 frost-card (반투명) 위에 있을 때: 배경 blur 처리로 가독성 확보. 의문 시 카드 배경 불투명도 높임

### 9.5 모션 감소 (prefers-reduced-motion)

- `@media (prefers-reduced-motion: reduce)` 시:
  - typewriter 효과 비활성 (즉시 전체 표시)
  - 카드 hover 시 scale 비활성
  - dawn-bg 그라데이션 정적 유지 (애니메이션 없음)
  - waveform pulse 비활성 (정적 표시)
- 사용자 SettingsPanel에서 수동 토글 옵션도 Should-Have

---

## 10. 반응형 정책

### 10.1 브레이크포인트

Tailwind 기본 브레이크포인트 사용:

| 브레이크포인트 | px | 대상 |
|---|---|---|
| (default) | <640 | mobile |
| `sm:` | ≥640 | small tablet |
| `md:` | ≥768 | tablet / small desktop |
| `lg:` | ≥1024 | desktop |
| `xl:` | ≥1280 | large desktop |
| `2xl:` | ≥1536 | wide desktop |

**MVP 최적화 폭**: 1280px 이상 (xl). md 이상 정상 렌더. mobile은 Nice-to-Have.

### 10.2 페이지별 반응형 동작

**메인 화면 (`/`)**
- Hero: 1줄 또는 2줄로 wrap (`text-[64px] md:text-[88px]`)
- FEATURED 카드: md 미만에서 1열, md 이상에서 2열 (`grid md:grid-cols-[1.1fr_1fr]`)
- 추천 그리드: `grid-cols-2 md:grid-cols-4`

**스토리 상세 (`/story/:id`)**
- Hero Card 그리드: md 미만에서 1열 stack, md 이상에서 `[280px_1fr]`
- 본문 그리드: md 미만에서 1열 stack, md 이상에서 2/3 + 1/3

**Play (`/play/:id`)**
- md 미만에서는 SessionSidebar hidden + 콘텐츠 풀 폭
- Composer는 md 미만에서도 동일 (`max-w-3xl mx-auto`)
- 트랜스크립트 카드 max-w는 모바일에서도 화면 패딩 적용

### 10.3 모바일 (<768px) Nice-to-Have

- SessionSidebar: 햄버거 메뉴 → 드로어 형태
- SiteHeader: nav chip 행 hidden + 메뉴 버튼 추가
- 모달: 풀스크린으로 자동 변환
- Composer: 키보드 활성 시 하단 안전 영역 (safe-area-inset) 처리

### 10.4 viewport meta

`__root.tsx` head에 이미 명시됨:
```html
<meta name="viewport" content="width=device-width, initial-scale=1" />
```

---

## 11. 변경 이력 (부록)

### v0.1.0 (2026-05-17) — 초안
- 사멜 Lovable 정리본 (vnrps-template.zip)을 베이스 프레임으로 채택
- DESIGN.md (Portal Style Reference) + styles.css의 디자인 토큰 통합
- 3개 페이지 명세 (메인 / 스토리 상세 / Play)
- 14개 공통 컴포넌트 명세
- SSE 16종 이벤트 ↔ 컴포넌트 매핑
- 키보드 단축키·접근성·반응형 정책 정의
- 사이드바 상단 헤더 제거 + center-edge floating toggle 반영 (사멜 직접 작업 결과)

### v0.1.1 (2026-05-18) — 정합성 보정
- 수정 1 — §7 헤더 카운트 (L1370) §6.2 → §6.3, 이벤트 16종 -> 17종
- 수정 2 — §7.2 헤더 (L1386) 7.2 Regenerate 이벤트 (3종) -> (신규 2종 + 재사용 4종)
- 수정 3 — §7.4 헤더 + error 행 추가 (L1405~L1410) | `error` |

### v0.1.3 (2026-05-22) — Gemma 트리거 명세 동기 반영
- **§6.11 DebugConsole Memory 탭 보강**: `slot_type` 라벨 표시 (`turn_window` / `daily_summary`), `"Day N"` 키워드 grep 입력창, Gemma 4 `trigger` 종류 표기 (`turn_window_threshold` / `time_advance_day`)
- **§6.12 LLMSwitcher 변경 범위 Radio 라벨 정확화**:
  - "이 씬에 한정" → `scope: "scene"` 명시 + "5턴 후 또는 다음날 시작 시 Claude로 자동 복귀" 의미 명시
  - "영구 변경" → `scope: "permanent"` 명시 + "사용자 명시 재전환 시까지 유지" 의미 명시
- **참조 버전 헤더 갱신**: ARCHITECTURE v0.2.8 → v0.2.10, API_SPEC v0.2.3 → v0.2.4

### v0.1.2 (2026-05-22) — §6.2 접힘 모드 SoT 갱신 + 9-A compliance 보정 누락분 기록
**§6.2 SessionSidebar 접힘 모드 갱신 (9-B 산출물 정합화)**
- 컨테이너 접힘 width: `64px` → `0` (본체 완전 hidden + 화면 공간 회수)
- 접힘 시 floating 토글 명세 신규 (`fixed top-1/2 left-0 -translate-y-1/2 z-50`, lucide `PanelLeftOpen`, aria-label)
- 컨텐츠 영역(`__root.tsx`) 좌측 패딩 동기 전환 명세 신규 (`md:pl-[288px] ↔ md:pl-0`, `SidebarContext` 공유)
- 9-B 사용자 dispatch에서 A안(본체 hidden + floating 토글)을 채택 결정한 사항 반영
- v0.1.1에서 누락. A안 채택 결정은 9-B 작업 시점 사용자 명시 → SoT 정합화
- 보조 정합 (compliance-agent 자동 수정 인계):
  - "Center-edge collapse toggle" 단락에 펼침/접힘 위치 분기 명세 추가 (펼침 `absolute z-10`, 접힘 `fixed z-50 hidden md:flex`)
  - "접힘 시 동작" 단락을 A안(본체 미렌더) 기준으로 전면 재작성 (구 명세 — 아이콘만 노출·라벨 hidden·썸네일 tooltip — 폐기)

**§6.8 RegenCompareBar 타입·prop 정합 (9-A compliance-agent 자동 수정)**
- `RegenCandidate.candidateId` 타입 `string` → `number` (API_SPEC §6.3.12 `candidate_id: int` 정합)
- `RegenCompareBarProps.onSelect` 시그니처 `(candidateId: string)` → `(candidateId: number)`
- `RegenCompareBarProps`에 `isGenerating: boolean` 명시 추가 (실구현 사용 중이었으나 명세 누락)

**§7 SSE 이벤트 카운트 정정 (9-A compliance-agent 자동 수정)**
- L1370 본문 "이벤트 16종" → "17종" (API_SPEC §6.2 정상 9 + Regen 2 + Branch 3 + 보조 3 = 17종 정합)
- 비고: v0.1.1 변경 이력에 L1370 정정 항목이 기록되어 있었으나 본문은 미반영 상태였음. 본 패치에서 본문 정합화 완료

### v0.1.4 (2026-06-03) — QA 3차 정합화

**§6.5 AudioQueue 시각 표현 명세 갱신** (compliance-agent 자동 수정):
- 구 명세 폐기: "일시정지: Pause 아이콘 + '재생 중' 라벨이 '듣기'로 복귀" — 구현·SoT 모두 일시정지 상태가 존재하지 않음
- 신 명세 (TurnBlock 우상단 듣기/중지 토글 버튼):
  - 재생 중: `Square` 아이콘 + "중지" 라벨. 클릭 시 `audioQueue.stop()` (큐 비우기 + 현재 sourceNode stop)
  - 미재생: `Volume2` 아이콘 + "듣기" 라벨. 클릭 시 `audioQueue.replayTurn(turn_id)` (캐시된 buffer 재생)
- 재생 인디케이터(pulsing 7-bar waveform)는 듣기/중지 토글 버튼과 별개 시각 요소로 분리 명시
- 배경: QA 3차 라운드 3-2 (재생 도중 중지 UI 부재) 사용자 보고 → `useAudioQueue.stop()`은 이미 존재하지만 UI 미노출 → 듣기 버튼 토글화로 노출. SoT §6.4 ESC "음성 재생 중지" + §6.5 책임 "재생 중 다른 턴의 듣기 클릭 시 현재 재생 중지" 와 정합한 상태에서 라벨/아이콘만 SoT 명세 누락이었음

**참조 API_SPEC 버전 갱신**: v0.2.13 → v0.2.14

### v0.1.5 (2026-06-03) — 컴파일드 타워

**§6.15 GaugePanel 컴포넌트 신규** (14종 → 15종):
- 호감도·굴복도 게이지 + 현재 단계 뱃지 + 단계별 허용/금지 표 (accordion) 표시
- SessionSidebar 하단 고정 슬롯에 마운트. /play/:id 라우트에서만 렌더. 접힘 모드에서는 아이콘 + popover
- 응답 본문 내 info 블록 출력 패턴 미도입 (크랙 패턴 회피 — 몰입 저해 + 토큰 낭비 + 사용자 편집 충돌)
- 다중 캐릭터(Phase 2) 대응 가능한 props 구조 (`characters: GaugeCharacter[]`)
- 디자인 토큰 신규: `--accent-affection` (분홍), `--accent-submission` (보라), `--stage-0` ~ `--stage-5` (단계별 6색 계열, cool → warm)
- 접근성: 게이지 변경 `aria-live="polite"`, 단계 전환 `aria-live="assertive"` + 800ms 펄스 강조

**§6.2 SessionSidebar 통합 위치 명시**:
- 구조 다이어그램에 GaugePanel 슬롯 추가 (Footer "새 스토리 탐색" 위)
- /play/:id 라우트 외에서는 미렌더

**§7.1 memory_updated 매핑 갱신**:
- 페이로드 필드 확장: `tier`, `entry_id`, `action`, `title`, `trigger`, `gauge_state?` (API_SPEC §6.3.7 정합)
- trigger별 분기: `gauge_changed` → GaugePanel 갱신, 그 외 → MemoryEditor 새로고침

**참조 API_SPEC 버전 갱신**: v0.2.14 → v0.2.15
**참조 ARCHITECTURE 버전 갱신**: v0.2.10 → v0.2.15

### v0.1.6 (2026-06-20) — debug_capture SSE 이벤트 매핑 (17종 → 18종)

**배경**: DebugConsole Prompts/Responses 탭이 영원히 빈 미명시 피처를 QA(S16-02/03)가 검출. 전달 SSE 이벤트가 명세에 부재 → API_SPEC v0.2.18에서 `debug_capture` 신규 정의(Forbidden 9 정식 패치).

**§7 SSE 이벤트 ↔ 컴포넌트 매핑 갱신**:
- 헤더 카운트 "17종" → **18종** (L1485, §8.1 흐름 L1557, hook 주석)
- **§7.4 보조 이벤트 3종 → 4종**: `debug_capture` 행 추가 (DebugConsole, `appendPrompt`/`appendResponse` setter 호출). Branch는 그대로 3종 — `branch_failed`는 SoT 정식 분류상 보조에 속함(API_SPEC §6.2 정상 9 + Regen 2 + Branch 3 + 보조 4 = 18)

**§6.11 DebugConsole API 매핑 정정**:
- 구 "Prompts/Responses: `debug_mode=true` 시 `token_usage` 이벤트 + 별도 `/debug/last_prompt` (Should-Have)" — `token_usage`는 토큰 통계 전용이라 프롬프트/응답 전달 불가, `/debug/last_prompt` 엔드포인트는 미존재(미명시 피처의 근원)
- 신 "Prompts/Responses: SSE `debug_capture` 이벤트(API_SPEC §6.3.18). `debug.enabled` 시 `turn_complete` 직전 1회. Prompts=`prompt_sections`(`log_prompts` 종속), Responses=`raw_response`/`parsed_meta_tags`/`final_text`"

**참조 API_SPEC 버전 갱신**: v0.2.15 → v0.2.18

### 향후 변경 예정 (Phase 1 후반 ~ Should-Have)

- v0.1.x: stories.ts mock → `GET /stories` 응답 매핑 적용 시 갱신
- v0.2.0: EpisodesBrowser 정식 명세 (Should-Have 진입 시)
- v0.2.x: 모바일 햄버거 드로어 명세 (Nice-to-Have 진입 시)
- v0.3.0: 다크 모드 토큰 활성화 (사용자 명시 요청 시)
- v0.3.x: 풀스크린 비주얼 노벨 SceneRenderer (Nice-to-Have)

---
