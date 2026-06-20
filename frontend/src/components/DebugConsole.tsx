/**
 * DebugConsole.tsx
 * 프롬프트·응답·토큰·메모리·SSE·에러 가시화 (UI_SPEC §6.11, S-16)
 *
 * 진입 경로:
 *   - SettingsPanel → "디버그 콘솔 열기" (debug.enabled 활성 시만)
 *   - 단축키 Cmd/Ctrl + Shift + D (debug.enabled 활성 시만)
 *
 * 시각: 화면 하단 드로어 (높이 40~70vh, 사용자 resize 불가 — 두 단계 높이 토글로 대체)
 *
 * 탭 6종:
 *   1. Prompts     — LLM 전송 프롬프트 색상 코딩 (API_SPEC §8.1 조립 순서)
 *   2. Responses   — LLM raw 응답 + 메타 태그 파싱 결과
 *   3. Token Usage — turn_id별 input/output + 누적 + 비용 추정
 *   4. Memory      — working_context, short_term (slot_type 라벨), long_term grep 입력창,
 *                    마지막 Gemma 4 trigger 종류 (ARCHITECTURE §3.4.1)
 *   5. SSE Stream  — 직전 턴 SSE 이벤트 raw (timestamp + payload)
 *   6. Errors      — 거부 감지, API 에러, 타임아웃
 *
 * API 매핑:
 *   - Memory: POST /memory/list (API_SPEC §5.3~5.7 각 tier)
 *   - Token Usage: token_usage SSE 이벤트 누적
 *   - Prompts/Responses: debug.enabled 시 SSE + 클라이언트 캡처
 *   - SSE Stream: 클라이언트 측 EventSource raw 캡처
 *   - Errors: 클라이언트 catch 로그
 *
 * 참고: 로컬 사용자 전용 모달. 외부 노출 없음 (S-16 §보조 정책).
 */

import { useState, useEffect, useCallback, useRef } from "react";
import { X, Copy, Check, Search } from "lucide-react";
import type { TokenUsagePayload, MemoryUpdatedPayload } from "../hooks/useSceneStream";
import { useSettings } from "../contexts/SettingsContext";

// ---- 공유 타입 ----

export interface PromptEntry {
  turnId: number;
  /** 조립 단계별 섹션 (API_SPEC §8.1 9단계) */
  sections: Array<{
    label: string;
    content: string;
    /** 색상 코딩 클래스 (프롬프트 조립 순서) */
    colorClass: string;
  }>;
}

export interface ResponseEntry {
  turnId: number;
  rawResponse: string;
  parsedMetaTags: Array<{ tag: string; content: string }>;
  finalText: string;
}

export interface SseEventEntry {
  timestamp: string;
  eventType: string;
  payload: unknown;
}

export interface ErrorEntry {
  timestamp: string;
  type: "refusal" | "api_error" | "timeout" | "unknown";
  message: string;
  detail?: string;
}

// ---- Memory API 응답 타입 (API_SPEC §5.3~5.7) ----

interface MemorySlot {
  entry_id: string;
  summary: string;
  slot_type?: "turn_window" | "daily_summary";
  created_at: string;
  trigger?: string;
}

interface MemoryListResponse {
  tier: string;
  entries: MemorySlot[];
}

// ---- Props ----

export interface DebugConsoleProps {
  isOpen: boolean;
  onClose: () => void;
  /** 최신 token_usage SSE 페이로드 누적 배열 */
  tokenUsageLog: Array<{ turnId: number } & TokenUsagePayload>;
  /** 최신 SSE 이벤트 스트림 캡처 */
  sseEvents: SseEventEntry[];
  /** 현재 턴 프롬프트 (debug.log_prompts = true 시 수신) */
  prompts: PromptEntry[];
  /** 현재 턴 응답 (debug.log_prompts = true 시 수신) */
  responses: ResponseEntry[];
  /** 에러 로그 */
  errors: ErrorEntry[];
  /** memory_updated 이벤트 누적 */
  memoryUpdatedEvents: MemoryUpdatedPayload[];
}

// ---- 탭 타입 ----

type TabId = "prompts" | "responses" | "tokens" | "memory" | "sse" | "errors";

const TABS: Array<{ id: TabId; label: string }> = [
  { id: "prompts", label: "Prompts" },
  { id: "responses", label: "Responses" },
  { id: "tokens", label: "Token Usage" },
  { id: "memory", label: "Memory" },
  { id: "sse", label: "SSE Stream" },
  { id: "errors", label: "Errors" },
];

// ---- 복사 버튼 ----

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  const handleCopy = async () => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <button
      onClick={() => void handleCopy()}
      className="p-1.5 rounded-[8px] hover:bg-black/5 transition-colors"
      aria-label="복사"
    >
      {copied
        ? <Check className="h-3.5 w-3.5 text-green-500" />
        : <Copy className="h-3.5 w-3.5 text-[#636363]" />
      }
    </button>
  );
}

// ---- 코드 블록 ----

function CodeBlock({ content, label, colorClass }: { content: string; label: string; colorClass: string }) {
  return (
    <div className={`rounded-[10px] border ${colorClass} mb-3`}>
      <div className={`flex items-center justify-between px-3 py-1.5 border-b ${colorClass} rounded-t-[10px]`}>
        <span className="text-[11px] font-semibold uppercase tracking-wider opacity-70">{label}</span>
        <CopyButton text={content} />
      </div>
      <pre className="px-3 py-2.5 text-[12px] leading-relaxed overflow-x-auto whitespace-pre-wrap break-words max-h-60 overflow-y-auto">
        {content}
      </pre>
    </div>
  );
}

// ---- 프롬프트 탭 색상 매핑 (ARCHITECTURE §3.3, API_SPEC §8.1) ----

const PROMPT_SECTION_COLORS: Record<string, string> = {
  "페르소나": "border-purple-200 bg-purple-50/60 text-purple-900",
  "World": "border-indigo-200 bg-indigo-50/60 text-indigo-900",
  "관계·목표": "border-blue-200 bg-blue-50/60 text-blue-900",
  "단기 기억": "border-cyan-200 bg-cyan-50/60 text-cyan-900",
  "장기 기억": "border-teal-200 bg-teal-50/60 text-teal-900",
  "지시": "border-green-200 bg-green-50/60 text-green-900",
  "Working Context": "border-yellow-200 bg-yellow-50/60 text-yellow-900",
  "User Input": "border-orange-200 bg-orange-50/60 text-orange-900",
  "Assistant": "border-red-200 bg-red-50/60 text-red-900",
  "default": "border-black/10 bg-white/60 text-[#000000]",
};

// ---- 메인 컴포넌트 ----

export default function DebugConsole({
  isOpen,
  onClose,
  tokenUsageLog,
  sseEvents,
  prompts,
  responses,
  errors,
  memoryUpdatedEvents,
}: DebugConsoleProps) {
  const { settings } = useSettings();
  const [activeTab, setActiveTab] = useState<TabId>("prompts");
  // 높이 2단계 토글 (40vh / 70vh)
  const [heightMode, setHeightMode] = useState<"half" | "tall">("half");

  // Memory 탭: API에서 로드된 슬롯
  const [memoryData, setMemoryData] = useState<{
    workingContext: MemorySlot[];
    shortTerm: MemorySlot[];
    longTerm: MemorySlot[];
  }>({ workingContext: [], shortTerm: [], longTerm: [] });
  const [memoryLoading, setMemoryLoading] = useState(false);
  const [longTermQuery, setLongTermQuery] = useState("");

  // 마지막 Gemma trigger 표시
  const lastMemoryEvent = memoryUpdatedEvents[memoryUpdatedEvents.length - 1];

  // 단축키 Cmd/Ctrl + Shift + D (UI_SPEC §8.2) — debug.enabled 활성 시만
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (settings.debug.enabled && (e.metaKey || e.ctrlKey) && e.shiftKey && e.key === "D") {
        e.preventDefault();
        if (isOpen) onClose();
        // 열기는 부모에서 토글 처리 (isOpen prop)
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [isOpen, onClose, settings.debug.enabled]);

  // Memory 탭 진입 시 API 로드
  const loadMemory = useCallback(async () => {
    setMemoryLoading(true);
    try {
      // POST /memory/list — tier 별로 각각 호출 (API_SPEC §5.3~5.7)
      const [wc, st, lt] = await Promise.allSettled([
        fetch("/memory/list", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-User-Id": settings.userId,
            "X-Session-Id": settings.sessionId,
            "X-Story-Id": settings.storyId,
          },
          body: JSON.stringify({ tier: "working" }),
        }).then((r) => r.json() as Promise<MemoryListResponse>),
        fetch("/memory/list", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-User-Id": settings.userId,
            "X-Session-Id": settings.sessionId,
            "X-Story-Id": settings.storyId,
          },
          body: JSON.stringify({ tier: "short_term" }),
        }).then((r) => r.json() as Promise<MemoryListResponse>),
        fetch("/memory/list", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-User-Id": settings.userId,
            "X-Session-Id": settings.sessionId,
            "X-Story-Id": settings.storyId,
          },
          body: JSON.stringify({ tier: "long_term", query: longTermQuery || undefined }),
        }).then((r) => r.json() as Promise<MemoryListResponse>),
      ]);

      setMemoryData({
        workingContext: wc.status === "fulfilled" ? (wc.value.entries ?? []) : [],
        shortTerm: st.status === "fulfilled" ? (st.value.entries ?? []) : [],
        longTerm: lt.status === "fulfilled" ? (lt.value.entries ?? []) : [],
      });
    } catch (err) {
      console.warn("[DebugConsole] Memory 로드 실패:", err);
    } finally {
      setMemoryLoading(false);
    }
  }, [settings, longTermQuery]);

  useEffect(() => {
    if (isOpen && activeTab === "memory") {
      void loadMemory();
    }
  }, [isOpen, activeTab, loadMemory]);

  // 누적 토큰 계산
  const totalTokens = tokenUsageLog.reduce(
    (acc, e) => ({
      input: acc.input + e.input_tokens,
      output: acc.output + e.output_tokens,
      cost: acc.cost + e.cost_usd,
    }),
    { input: 0, output: 0, cost: 0 }
  );

  if (!isOpen) return null;

  const heightClass = heightMode === "half" ? "h-[40vh]" : "h-[70vh]";

  return (
    <div
      className={`fixed bottom-0 left-0 right-0 z-50 flex flex-col bg-white/95 backdrop-blur-xl
                  border-t border-black/8 shadow-2xl transition-[height] duration-300 ${heightClass}`}
      role="dialog"
      aria-label="디버그 콘솔"
    >
      {/* ===== 콘솔 헤더 ===== */}
      <div className="flex items-center justify-between px-4 py-2.5 border-b border-black/5 shrink-0">
        <div className="flex items-center gap-2">
          <span className="text-[13px] font-semibold text-[#000000]"
                style={{ fontFamily: "var(--font-display)" }}>
            디버그 콘솔
          </span>
          <span className="text-[11px] text-[#636363] bg-black/5 px-2 py-0.5 rounded-full">
            로컬 전용
          </span>
        </div>
        <div className="flex items-center gap-1">
          {/* 높이 토글 */}
          <button
            onClick={() => setHeightMode((v) => v === "half" ? "tall" : "half")}
            className="px-3 py-1 rounded-full text-[11px] font-medium text-[#636363]
                       hover:bg-black/5 transition-colors border border-black/8"
          >
            {heightMode === "half" ? "확장" : "축소"}
          </button>
          <button
            onClick={onClose}
            aria-label="닫기"
            className="h-7 w-7 rounded-full hover:bg-black/5 flex items-center justify-center transition-colors"
          >
            <X className="h-3.5 w-3.5 text-[#636363]" />
          </button>
        </div>
      </div>

      {/* ===== 탭 바 ===== */}
      <div className="flex items-center gap-0.5 px-4 py-1.5 border-b border-black/5 overflow-x-auto shrink-0">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`px-3 py-1.5 rounded-[8px] text-[12px] font-medium whitespace-nowrap transition-colors
                        ${activeTab === tab.id
                          ? "bg-[#007aff]/10 text-[#007aff]"
                          : "text-[#636363] hover:bg-black/5"}`}
          >
            {tab.label}
            {/* 에러 탭 배지 */}
            {tab.id === "errors" && errors.length > 0 && (
              <span className="ml-1.5 h-4 min-w-[16px] px-1 bg-red-500 text-white text-[10px]
                               rounded-full inline-flex items-center justify-center">
                {errors.length}
              </span>
            )}
          </button>
        ))}
      </div>

      {/* ===== 탭 콘텐츠 ===== */}
      <div className="flex-1 overflow-y-auto px-4 py-4">

        {/* 1. Prompts */}
        {activeTab === "prompts" && (
          <div>
            {prompts.length === 0 ? (
              <EmptyState text="프롬프트 데이터 없음 — debug.log_prompts 활성 후 다음 턴 진행" />
            ) : (
              prompts.slice(-1).map((entry) => (
                <div key={entry.turnId}>
                  <p className="text-[11px] text-[#636363] mb-3">Turn #{entry.turnId}</p>
                  {entry.sections.map((section) => (
                    <CodeBlock
                      key={section.label}
                      label={section.label}
                      content={section.content}
                      colorClass={PROMPT_SECTION_COLORS[section.label] ?? PROMPT_SECTION_COLORS["default"]}
                    />
                  ))}
                </div>
              ))
            )}
          </div>
        )}

        {/* 2. Responses */}
        {activeTab === "responses" && (
          <div>
            {responses.length === 0 ? (
              <EmptyState text="응답 데이터 없음 — 다음 턴 진행 후 표시됩니다" />
            ) : (
              responses.slice(-1).map((entry) => (
                <div key={entry.turnId} className="space-y-4">
                  <p className="text-[11px] text-[#636363]">Turn #{entry.turnId}</p>

                  {/* Raw 응답 */}
                  <CodeBlock
                    label="LLM Raw 응답 (메타 태그 포함)"
                    content={entry.rawResponse}
                    colorClass="border-black/10 bg-white/60 text-[#000000]"
                  />

                  {/* 파싱된 메타 태그 */}
                  {entry.parsedMetaTags.length > 0 && (
                    <div>
                      <p className="text-[12px] font-semibold text-[#636363] mb-2">메타 태그 파싱 결과</p>
                      <div className="space-y-1.5">
                        {entry.parsedMetaTags.map((meta, i) => (
                          <div key={i} className="flex items-start gap-2 rounded-[8px] bg-amber-50 border border-amber-200 px-3 py-2">
                            <span className="text-[11px] font-mono font-bold text-amber-700 shrink-0">[{meta.tag}]</span>
                            <span className="text-[12px] text-amber-800 break-words">{meta.content}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* typewriter 최종 텍스트 */}
                  <CodeBlock
                    label="typewriter 최종 텍스트"
                    content={entry.finalText}
                    colorClass="border-green-200 bg-green-50/60 text-green-900"
                  />
                </div>
              ))
            )}
          </div>
        )}

        {/* 3. Token Usage */}
        {activeTab === "tokens" && (
          <div className="space-y-4">
            {/* 누적 합계 카드 */}
            <div className="grid grid-cols-3 gap-3">
              <StatCard label="누적 입력 토큰" value={totalTokens.input.toLocaleString()} />
              <StatCard label="누적 출력 토큰" value={totalTokens.output.toLocaleString()} />
              <StatCard label="누적 비용 추정" value={`$${totalTokens.cost.toFixed(4)}`} />
            </div>

            {/* turn_id별 상세 */}
            {tokenUsageLog.length === 0 ? (
              <EmptyState text="토큰 데이터 없음 — debug.enabled + log_token_usage 활성 후 다음 턴 진행" />
            ) : (
              <div className="space-y-2">
                {[...tokenUsageLog].reverse().map((entry, i) => (
                  <div key={i} className="rounded-[12px] border border-black/8 bg-white/60 px-4 py-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-[12px] font-semibold text-[#000000]">
                        Turn #{entry.turnId}
                      </span>
                      <span className="text-[11px] text-[#636363]">{entry.model}</span>
                    </div>
                    <div className="grid grid-cols-2 gap-2 text-[12px]">
                      <div>
                        <span className="text-[#636363]">입력:</span>{" "}
                        <span className="font-medium">{entry.input_tokens.toLocaleString()} tok</span>
                      </div>
                      <div>
                        <span className="text-[#636363]">출력:</span>{" "}
                        <span className="font-medium">{entry.output_tokens.toLocaleString()} tok</span>
                      </div>
                      <div>
                        <span className="text-[#636363]">비용:</span>{" "}
                        <span className="font-medium">${entry.cost_usd.toFixed(4)}</span>
                      </div>
                    </div>
                    {/* breakdown */}
                    {entry.breakdown && (
                      <div className="text-[11px] text-[#636363] space-y-0.5">
                        <BreakdownRow label="시스템 프롬프트" value={entry.breakdown.system_prompt} />
                        <BreakdownRow label="메모리 컨텍스트" value={entry.breakdown.memory_context} />
                        <BreakdownRow label="사용자 입력" value={entry.breakdown.user_input} />
                        <BreakdownRow label="응답" value={entry.breakdown.response} />
                      </div>
                    )}
                    {/* 프롬프트 캐싱 통계 (API_SPEC §6.3.8 v0.2.12, 11단계-B) */}
                    {(entry.cache_read_tokens !== undefined || entry.cache_creation_tokens !== undefined) && (
                      <div className="text-[11px] text-[#636363] space-y-0.5 pt-1 border-t border-black/5">
                        <BreakdownRow label="캐시 읽기" value={entry.cache_read_tokens ?? 0} />
                        <BreakdownRow label="캐시 생성" value={entry.cache_creation_tokens ?? 0} />
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* 4. Memory */}
        {activeTab === "memory" && (
          <div className="space-y-5">
            {/* Gemma trigger 마지막 호출 표기 (ARCHITECTURE §3.4.1) */}
            {lastMemoryEvent && (
              <div className="rounded-[12px] border border-blue-200 bg-blue-50 px-4 py-3">
                <p className="text-[12px] font-semibold text-blue-800 mb-1">마지막 Gemma 4 요약 호출</p>
                <div className="text-[12px] text-blue-700 space-y-0.5">
                  <p>
                    <span className="font-medium">Trigger:</span>{" "}
                    <TriggerBadge trigger={lastMemoryEvent.trigger} />
                  </p>
                  <p>
                    <span className="font-medium">Entry:</span> {lastMemoryEvent.entry_id} ({lastMemoryEvent.tier})
                  </p>
                  <p>
                    <span className="font-medium">제목:</span> {lastMemoryEvent.title}
                  </p>
                </div>
              </div>
            )}

            {/* Long-term grep 입력창 (UI_SPEC §6.11 v0.1.3) */}
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-[#636363]" />
              <input
                type="text"
                value={longTermQuery}
                onChange={(e) => setLongTermQuery(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") void loadMemory(); }}
                placeholder='"Day N" 키워드 grep 검색 (Enter)"'
                className="w-full pl-8 pr-4 py-2.5 rounded-[10px] border border-black/10 bg-white/80
                           text-[13px] outline-none focus:border-[#007aff] transition-colors"
              />
            </div>

            {memoryLoading ? (
              <p className="text-[13px] text-[#636363] text-center py-4">로딩 중…</p>
            ) : (
              <>
                {/* Working Context */}
                <MemorySection title="Working Context" count={memoryData.workingContext.length}>
                  {memoryData.workingContext.length === 0
                    ? <EmptyState text="Working Context 없음" />
                    : memoryData.workingContext.map((slot) => (
                        <MemorySlotCard key={slot.entry_id} slot={slot} />
                      ))
                  }
                </MemorySection>

                {/* Short-term (slot_type 라벨 표시 — UI_SPEC §6.11 v0.1.3) */}
                <MemorySection title="Short-term Memory" count={memoryData.shortTerm.length}>
                  {memoryData.shortTerm.length === 0
                    ? <EmptyState text="Short-term Memory 없음" />
                    : memoryData.shortTerm.map((slot) => (
                        <MemorySlotCard key={slot.entry_id} slot={slot} showSlotType />
                      ))
                  }
                </MemorySection>

                {/* Long-term (ChromaDB k-NN top-5) */}
                <MemorySection title={`Long-term Memory${longTermQuery ? ` — "${longTermQuery}"` : " (직전 턴 기준 top-5)"}`} count={memoryData.longTerm.length}>
                  {memoryData.longTerm.length === 0
                    ? <EmptyState text="Long-term Memory 없음" />
                    : memoryData.longTerm.map((slot) => (
                        <MemorySlotCard key={slot.entry_id} slot={slot} />
                      ))
                  }
                </MemorySection>
              </>
            )}
          </div>
        )}

        {/* 5. SSE Stream */}
        {activeTab === "sse" && (
          <div>
            {sseEvents.length === 0 ? (
              <EmptyState text="SSE 이벤트 없음 — 다음 턴 진행 후 표시됩니다" />
            ) : (
              <div className="space-y-1.5">
                {[...sseEvents].reverse().map((ev, i) => (
                  <div key={i}
                       className="rounded-[10px] border border-black/8 bg-white/60 px-3 py-2.5">
                    <div className="flex items-center gap-2 mb-1">
                      <span
                        className="text-[11px] font-mono font-bold px-2 py-0.5 rounded-full"
                        style={{
                          backgroundColor: sseEventColor(ev.eventType).bg,
                          color: sseEventColor(ev.eventType).text,
                        }}
                      >
                        {ev.eventType}
                      </span>
                      <span className="text-[11px] text-[#636363]">{ev.timestamp}</span>
                    </div>
                    <pre className="text-[11px] text-[#3e3e3e] overflow-x-auto whitespace-pre-wrap break-words max-h-28">
                      {JSON.stringify(ev.payload, null, 2)}
                    </pre>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* 6. Errors */}
        {activeTab === "errors" && (
          <div>
            {errors.length === 0 ? (
              <EmptyState text="에러 없음" />
            ) : (
              <div className="space-y-2">
                {[...errors].reverse().map((err, i) => (
                  <div key={i}
                       className={`rounded-[12px] border px-4 py-3 space-y-1
                                   ${err.type === "refusal"
                                     ? "border-amber-200 bg-amber-50"
                                     : "border-red-200 bg-red-50"}`}>
                    <div className="flex items-center gap-2">
                      <span className={`text-[11px] font-bold uppercase rounded-full px-2 py-0.5
                                       ${err.type === "refusal" ? "bg-amber-200 text-amber-800" : "bg-red-200 text-red-800"}`}>
                        {err.type}
                      </span>
                      <span className="text-[11px] text-[#636363]">{err.timestamp}</span>
                    </div>
                    <p className="text-[13px] text-[#000000] font-medium">{err.message}</p>
                    {err.detail && (
                      <p className="text-[12px] text-[#636363] break-words">{err.detail}</p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

      </div>
    </div>
  );
}

// ---- 보조 컴포넌트들 ----

function EmptyState({ text }: { text: string }) {
  return (
    <p className="text-[13px] text-[#636363] text-center py-8">{text}</p>
  );
}

function StatCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-[12px] border border-black/8 bg-white/60 px-3 py-3 text-center">
      <p className="text-[11px] text-[#636363] leading-tight mb-1">{label}</p>
      <p className="text-[15px] font-semibold text-[#000000]">{value}</p>
    </div>
  );
}

function BreakdownRow({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex justify-between">
      <span>{label}</span>
      <span className="font-medium">{value.toLocaleString()} tok</span>
    </div>
  );
}

interface MemorySectionProps {
  title: string;
  count: number;
  children: React.ReactNode;
}

function MemorySection({ title, count, children }: MemorySectionProps) {
  const [collapsed, setCollapsed] = useState(false);
  return (
    <div>
      <button
        type="button"
        onClick={() => setCollapsed((v) => !v)}
        className="flex items-center gap-2 text-[12px] font-semibold text-[#636363] mb-2
                   hover:text-[#000000] transition-colors"
      >
        <span>{collapsed ? "▶" : "▼"}</span>
        <span>{title}</span>
        <span className="ml-1 text-[11px] bg-black/5 px-1.5 py-0.5 rounded-full">{count}</span>
      </button>
      {!collapsed && <div className="space-y-2 pl-3">{children}</div>}
    </div>
  );
}

interface MemorySlotCardProps {
  slot: MemorySlot;
  showSlotType?: boolean;
}

function MemorySlotCard({ slot, showSlotType = false }: MemorySlotCardProps) {
  return (
    <div className="rounded-[10px] border border-black/8 bg-white/60 px-3 py-2.5 space-y-1">
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-[11px] font-mono text-[#007aff]">{slot.entry_id}</span>
        {/* slot_type 라벨 (UI_SPEC §6.11 v0.1.3 — turn_window / daily_summary 구분) */}
        {showSlotType && slot.slot_type && (
          <SlotTypeBadge slotType={slot.slot_type} />
        )}
        <span className="text-[11px] text-[#636363]">{slot.created_at}</span>
      </div>
      <p className="text-[13px] text-[#000000] leading-snug">{slot.summary}</p>
    </div>
  );
}

function SlotTypeBadge({ slotType }: { slotType: "turn_window" | "daily_summary" }) {
  // ARCHITECTURE §3.4.1 정합 라벨
  const label = slotType === "turn_window" ? "5턴 요약" : "일일 요약";
  const colorClass =
    slotType === "turn_window"
      ? "bg-cyan-100 text-cyan-700"
      : "bg-violet-100 text-violet-700";
  return (
    <span className={`text-[10px] font-semibold px-1.5 py-0.5 rounded-full ${colorClass}`}>
      {label}
    </span>
  );
}

function TriggerBadge({ trigger }: { trigger: string }) {
  // ARCHITECTURE §3.4.1 / API_SPEC §6.3.7 trigger enum 매핑
  const MAP: Record<string, { label: string; color: string }> = {
    "turn_window_threshold": { label: "5턴 임계", color: "bg-cyan-100 text-cyan-700" },
    "time_advance_day":      { label: "[TIME_ADVANCE: day]", color: "bg-violet-100 text-violet-700" },
    "slot_overflow":         { label: "슬롯 초과", color: "bg-orange-100 text-orange-700" },
    "user_edit":             { label: "사용자 편집", color: "bg-green-100 text-green-700" },
    "turn_edit":             { label: "턴 편집", color: "bg-yellow-100 text-yellow-700" },
    "turn_delete":           { label: "턴 삭제", color: "bg-red-100 text-red-700" },
  };
  const entry = MAP[trigger] ?? { label: trigger, color: "bg-gray-100 text-gray-700" };
  return (
    <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-full ${entry.color}`}>
      {entry.label}
    </span>
  );
}

function sseEventColor(eventType: string): { bg: string; text: string } {
  const MAP: Record<string, { bg: string; text: string }> = {
    "turn_started":      { bg: "#e0f2fe", text: "#0369a1" },
    "text_chunk":        { bg: "#f0fdf4", text: "#166534" },
    "audio_fragment":    { bg: "#fdf4ff", text: "#7e22ce" },
    "scene_image":       { bg: "#fff7ed", text: "#c2410c" },
    "refusal_detected":  { bg: "#fef2f2", text: "#dc2626" },
    "suggestions":       { bg: "#fffbeb", text: "#b45309" },
    "memory_updated":    { bg: "#f0f9ff", text: "#0284c7" },
    "token_usage":       { bg: "#fafaf9", text: "#44403c" },
    "turn_complete":     { bg: "#f0fdf4", text: "#15803d" },
    "turn_paused":       { bg: "#fef2f2", text: "#dc2626" },
    "error":             { bg: "#fef2f2", text: "#dc2626" },
    "regen_started":     { bg: "#f5f3ff", text: "#6d28d9" },
    "regen_completed":   { bg: "#f5f3ff", text: "#5b21b6" },
    "branch_started":    { bg: "#fff1f2", text: "#be123c" },
    "branch_progress":   { bg: "#fff1f2", text: "#be123c" },
    "branch_completed":  { bg: "#fff1f2", text: "#be123c" },
    "branch_failed":     { bg: "#fef2f2", text: "#dc2626" },
  };
  return MAP[eventType] ?? { bg: "#f9fafb", text: "#374151" };
}

// ---- DebugConsole 상태 관리 훅 (play.$id.tsx에서 사용) ----

export interface DebugConsoleState {
  tokenUsageLog: Array<{ turnId: number } & TokenUsagePayload>;
  sseEvents: SseEventEntry[];
  prompts: PromptEntry[];
  responses: ResponseEntry[];
  errors: ErrorEntry[];
  memoryUpdatedEvents: MemoryUpdatedPayload[];
}

/**
 * DebugConsole 데이터 수집 훅
 * play.$id.tsx 에서 마운트하고 SSE 핸들러에 연결해 사용
 */
export function useDebugConsoleData() {
  const stateRef = useRef<DebugConsoleState>({
    tokenUsageLog: [],
    sseEvents: [],
    prompts: [],
    responses: [],
    errors: [],
    memoryUpdatedEvents: [],
  });

  const [, forceUpdate] = useState(0);
  const invalidate = useCallback(() => forceUpdate((n) => n + 1), []);

  const appendTokenUsage = useCallback(
    (turnId: number, payload: TokenUsagePayload) => {
      stateRef.current.tokenUsageLog = [
        ...stateRef.current.tokenUsageLog,
        { turnId, ...payload },
      ];
      invalidate();
    },
    [invalidate]
  );

  const appendSseEvent = useCallback(
    (eventType: string, payload: unknown) => {
      const entry: SseEventEntry = {
        timestamp: new Date().toISOString(),
        eventType,
        payload,
      };
      // 최대 200개 유지
      stateRef.current.sseEvents = [
        ...stateRef.current.sseEvents.slice(-199),
        entry,
      ];
      invalidate();
    },
    [invalidate]
  );

  const appendError = useCallback(
    (type: ErrorEntry["type"], message: string, detail?: string) => {
      stateRef.current.errors = [
        ...stateRef.current.errors.slice(-99),
        {
          timestamp: new Date().toISOString(),
          type,
          message,
          detail,
        },
      ];
      invalidate();
    },
    [invalidate]
  );

  const appendMemoryUpdated = useCallback(
    (payload: MemoryUpdatedPayload) => {
      stateRef.current.memoryUpdatedEvents = [
        ...stateRef.current.memoryUpdatedEvents,
        payload,
      ];
      invalidate();
    },
    [invalidate]
  );

  // debug_capture SSE (API_SPEC §6.3.18, v0.2.18 신규) — Prompts 탭 데이터 출처.
  // 백엔드는 label/content/order만 송신 — colorClass는 프론트가 label로 결정.
  const appendPrompt = useCallback(
    (turnId: number, sections: Array<{ label: string; content: string; order: number }>) => {
      const entry: PromptEntry = {
        turnId,
        sections: [...sections]
          .sort((a, b) => a.order - b.order)
          .map((section) => ({
            label: section.label,
            content: section.content,
            colorClass: PROMPT_SECTION_COLORS[section.label] ?? PROMPT_SECTION_COLORS["default"],
          })),
      };
      stateRef.current.prompts = [...stateRef.current.prompts, entry];
      invalidate();
    },
    [invalidate]
  );

  // debug_capture SSE (API_SPEC §6.3.18, v0.2.18 신규) — Responses 탭 데이터 출처.
  const appendResponse = useCallback(
    (
      turnId: number,
      rawResponse: string,
      parsedMetaTags: Array<{ tag: string; content: string }>,
      finalText: string
    ) => {
      const entry: ResponseEntry = {
        turnId,
        rawResponse,
        parsedMetaTags,
        finalText,
      };
      stateRef.current.responses = [...stateRef.current.responses, entry];
      invalidate();
    },
    [invalidate]
  );

  const clearAll = useCallback(() => {
    stateRef.current = {
      tokenUsageLog: [],
      sseEvents: [],
      prompts: [],
      responses: [],
      errors: [],
      memoryUpdatedEvents: [],
    };
    invalidate();
  }, [invalidate]);

  return {
    debugState: stateRef.current,
    appendTokenUsage,
    appendSseEvent,
    appendError,
    appendMemoryUpdated,
    appendPrompt,
    appendResponse,
    clearAll,
  };
}
