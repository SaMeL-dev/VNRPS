/**
 * TextStreamer.tsx
 * typewriter 효과 텍스트 표시 + TTS 동기화 (UI_SPEC §6.4)
 *
 * - 기본 30 chars/sec typewriter
 * - audioDuration 수신 시 text.length / audioDuration 으로 cps 보정
 * - voice_mode=dialogue_only + narration: 즉시 표시 (typewriter 스킵)
 * - 키보드: 스페이스바 → 즉시 완료, ESC → 즉시 완료
 */

import { useEffect, useRef, useState, useCallback, type ReactNode } from "react";

const DEFAULT_CPS = 30; // chars per second 기본값

// 완결된 *...* 패턴 (캡처 그룹 포함 — split에서 구분자 보존)
const NARRATION_RE = /(\*[^*]+\*)/g;
// 미완성 *... 패턴 (typewriter 중 닫는 * 미도착 시)
const NARRATION_OPEN_RE = /\*([^*]+)$/;

/**
 * *...*를 회색·이탤릭 span으로 변환.
 * 스트리밍 중 닫는 * 미도착 상태(미완성 패턴)도 처리:
 *   "안녕! *손을 흔들" → *이후 텍스트를 이탤릭+회색으로 미리 렌더링.
 * 이렇게 하면 typewriter 진행 중에도 나레이션 스타일이 즉시 반영됨.
 */
export function formatNarration(text: string): ReactNode {
  // 1) 완결된 패턴 분리
  const parts = text.split(NARRATION_RE);
  if (parts.length === 1) {
    // 완결된 패턴 없음 — 미완성 패턴 확인
    const openMatch = NARRATION_OPEN_RE.exec(text);
    if (!openMatch) return text;
    const openIdx = text.indexOf("*");
    return (
      <>
        <span>{text.slice(0, openIdx)}</span>
        <span className="italic text-[#636363]">{openMatch[1]}</span>
      </>
    );
  }

  // 2) 완결된 패턴이 1개 이상 존재
  const nodes = parts.map((part, i) => {
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      // 완결된 나레이션
      return (
        <span key={i} className="italic text-[#636363]">
          {part.slice(1, -1)}
        </span>
      );
    }
    // 마지막 조각에 미완성 패턴이 있는지 확인
    if (i === parts.length - 1) {
      const openMatch = NARRATION_OPEN_RE.exec(part);
      if (openMatch) {
        const openIdx = part.indexOf("*");
        return (
          <span key={i}>
            {part.slice(0, openIdx)}
            <span className="italic text-[#636363]">{openMatch[1]}</span>
          </span>
        );
      }
    }
    return <span key={i}>{part}</span>;
  });
  return <>{nodes}</>;
}

interface TextStreamerProps {
  text: string;
  /** 현재 음성 재생 중인지 */
  speaking: boolean;
  /** 음성 총 시간(ms), 있으면 typewriter 속도 동기화 */
  audioDuration?: number;
  /** 즉시 표시 (typewriter 스킵) */
  immediate?: boolean;
  onComplete?: () => void;
}

export default function TextStreamer({
  text,
  speaking: _speaking,
  audioDuration,
  immediate = false,
  onComplete,
}: TextStreamerProps) {
  const [displayedChars, setDisplayedChars] = useState(() =>
    immediate ? text.length : 0
  );
  const [isTyping, setIsTyping] = useState(false);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const onCompleteRef = useRef(onComplete);
  onCompleteRef.current = onComplete;

  // 즉시 표시 or immediate 모드
  const showAll = useCallback(() => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
    setDisplayedChars(text.length);
    setIsTyping(false);
    onCompleteRef.current?.();
  }, [text.length]);

  useEffect(() => {
    if (!text) {
      setDisplayedChars(0);
      return;
    }

    if (immediate) {
      showAll();
      return;
    }

    // 이미 완전히 표시된 경우
    if (displayedChars >= text.length) return;

    // chars/sec 계산
    // audioDuration이 있으면 text.length / (audioDuration/1000) 으로 보정
    const cps =
      audioDuration && audioDuration > 0
        ? Math.max(1, text.length / (audioDuration / 1000))
        : DEFAULT_CPS;

    const intervalMs = Math.max(16, 1000 / cps);

    setIsTyping(true);

    intervalRef.current = setInterval(() => {
      setDisplayedChars((prev) => {
        const next = prev + Math.ceil(cps * (intervalMs / 1000));
        if (next >= text.length) {
          if (intervalRef.current) {
            clearInterval(intervalRef.current);
            intervalRef.current = null;
          }
          setIsTyping(false);
          onCompleteRef.current?.();
          return text.length;
        }
        return next;
      });
    }, intervalMs);

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current);
        intervalRef.current = null;
      }
    };
    // text 변경(청크 추가)마다 재계산
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, immediate, audioDuration]);

  // 키보드: 스페이스바/ESC → 즉시 완료
  useEffect(() => {
    if (!isTyping) return;

    const handleKey = (e: KeyboardEvent) => {
      if (e.code === "Space" || e.code === "Escape") {
        e.preventDefault();
        showAll();
      }
    };

    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [isTyping, showAll]);

  return <>{formatNarration(text.slice(0, displayedChars))}</>;
}
