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

const NARRATION_RE = /(\*[^*]+\*)/g;

function formatNarration(text: string): ReactNode {
  const parts = text.split(NARRATION_RE);
  if (parts.length === 1) return text;
  return parts.map((part, i) => {
    if (part.startsWith("*") && part.endsWith("*")) {
      return (
        <span key={i} className="italic text-[#636363]">
          {part.slice(1, -1)}
        </span>
      );
    }
    return <span key={i}>{part}</span>;
  });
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
