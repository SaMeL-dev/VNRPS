/**
 * useAudioQueue.ts
 * SSE audio_fragment base64 wav 순차 재생 (UI_SPEC §6.5, API_SPEC §6.3.3)
 * Web Audio API 기반. 순차 재생 보장.
 */

import { useRef, useState, useCallback, useEffect } from "react";

export type VoiceMode = "full" | "dialogue_only";
export type ChunkType = "narration" | "character";

interface AudioQueueItem {
  buffer: AudioBuffer;
  turnId: number;
  index: number;
  chunkType: ChunkType;
}

export interface AudioQueueContext {
  storyId: string;
  userId: string;
  sessionId: string;
}

export interface AudioQueueReturn {
  /** 현재 재생 중인 turnId */
  currentTurnId: number | null;
  /** 재생 중 여부 */
  playing: boolean;
  /** base64 wav fragment를 큐에 추가 */
  enqueue: (params: {
    audio_b64: string;
    index: number;
    turnId: number;
    chunkType: ChunkType;
    duration_ms: number;
  }) => Promise<void>;
  /** 특정 턴의 캐시된 오디오 재재생. 캐시 miss 시 ctx가 주어지면 fetch 폴백 */
  replayTurn: (turnId: number, ctx?: AudioQueueContext) => void | Promise<void>;
  /** 재생 중지 */
  stop: () => void;
  /** 현재 fragment 재생 남은 시간 (ms). TextStreamer 동기화용 */
  currentFragmentDuration: number | null;
}

export function useAudioQueue(voiceMode: VoiceMode): AudioQueueReturn {
  const [currentTurnId, setCurrentTurnId] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [currentFragmentDuration, setCurrentFragmentDuration] = useState<number | null>(null);

  // AudioContext는 사용자 인터랙션 후 생성
  const audioContextRef = useRef<AudioContext | null>(null);
  // 순차 재생 큐
  const queueRef = useRef<AudioQueueItem[]>([]);
  // 현재 재생 중인 AudioBufferSourceNode
  const sourceNodeRef = useRef<AudioBufferSourceNode | null>(null);
  // 재생 중 여부 (ref로도 관리 — 클로저 캡처 방지)
  const playingRef = useRef(false);
  // 캐시: turnId → AudioBuffer[]
  const cacheRef = useRef<Map<number, AudioBuffer[]>>(new Map());
  // enqueue 직렬화 lock: 동시 디코딩으로 인한 push 순서 역전 방지
  const enqueueLockRef = useRef<Promise<void>>(Promise.resolve());

  // AudioContext 지연 초기화 (첫 사용자 인터랙션 후)
  const getAudioContext = useCallback((): AudioContext => {
    if (!audioContextRef.current || audioContextRef.current.state === "closed") {
      audioContextRef.current = new AudioContext();
    }
    if (audioContextRef.current.state === "suspended") {
      void audioContextRef.current.resume();
    }
    return audioContextRef.current;
  }, []);

  // base64 → ArrayBuffer 디코딩
  const base64ToArrayBuffer = (b64: string): ArrayBuffer => {
    const binary = atob(b64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
      bytes[i] = binary.charCodeAt(i);
    }
    return bytes.buffer;
  };

  // 큐에서 다음 fragment 재생
  const playNext = useCallback(() => {
    if (queueRef.current.length === 0) {
      playingRef.current = false;
      setPlaying(false);
      setCurrentFragmentDuration(null);
      return;
    }

    const item = queueRef.current.shift()!;
    const ctx = getAudioContext();
    const source = ctx.createBufferSource();
    source.buffer = item.buffer;
    source.connect(ctx.destination);

    sourceNodeRef.current = source;
    playingRef.current = true;
    setPlaying(true);
    setCurrentTurnId(item.turnId);
    setCurrentFragmentDuration(item.buffer.duration * 1000);

    source.onended = () => {
      sourceNodeRef.current = null;
      // 다음 fragment 재생
      playNext();
    };

    source.start(0);
  }, [getAudioContext]);

  // fragment 큐에 추가 (VoiceMode 필터링 포함)
  // enqueueLockRef chain으로 직렬화 — 두 fragment가 동시에 도착해도 push 순서가 도착 순서와 일치
  const enqueue = useCallback(
    ({
      audio_b64,
      index,
      turnId,
      chunkType,
      duration_ms: _duration_ms,
    }: {
      audio_b64: string;
      index: number;
      turnId: number;
      chunkType: ChunkType;
      duration_ms: number;
    }): Promise<void> => {
      // dialogue_only 모드에서 나레이션 fragment 건너뜀
      if (voiceMode === "dialogue_only" && chunkType === "narration") {
        return Promise.resolve();
      }

      const doEnqueue = async () => {
        try {
          const ctx = getAudioContext();
          const arrayBuffer = base64ToArrayBuffer(audio_b64);
          const audioBuffer = await ctx.decodeAudioData(arrayBuffer);

          // 캐시 저장
          const cached = cacheRef.current.get(turnId) ?? [];
          cached[index] = audioBuffer;
          cacheRef.current.set(turnId, cached);

          queueRef.current.push({ buffer: audioBuffer, turnId, index, chunkType });

          // 안전망: 같은 turnId 내 fragment가 index 순서대로 재생되도록 정렬
          // lock으로 이미 직렬화되어 있으나 future-proof 보강
          queueRef.current.sort((a, b) => a.turnId - b.turnId || a.index - b.index);

          // 재생 중이 아니면 즉시 시작
          if (!playingRef.current) {
            playNext();
          }
        } catch (err) {
          console.warn("[useAudioQueue] 오디오 디코딩 실패:", err);
        }
      };

      // 이전 enqueue 완료 후 순서대로 실행 (race 방지)
      enqueueLockRef.current = enqueueLockRef.current.then(doEnqueue);
      return enqueueLockRef.current;
    },
    [voiceMode, getAudioContext, playNext]
  );

  // 특정 턴 캐시 재재생. 캐시 miss 시 ctx가 주어지면 GET /scene/audio fetch 폴백 (QA 5-2)
  const replayTurn = useCallback(
    async (turnId: number, ctx?: AudioQueueContext) => {
      // 1) 현재 재생 중지 (캐시 hit/miss 공통)
      if (sourceNodeRef.current) {
        sourceNodeRef.current.onended = null;
        try {
          sourceNodeRef.current.stop();
        } catch {
          // ignore
        }
        sourceNodeRef.current = null;
      }
      queueRef.current = [];
      playingRef.current = false;

      const cached = cacheRef.current.get(turnId);
      if (cached && cached.length > 0) {
        // 캐시 hit: 기존 흐름
        cached.forEach((buffer, index) => {
          if (buffer) {
            queueRef.current.push({
              buffer,
              turnId,
              index,
              chunkType: "character",
            });
          }
        });
        playNext();
        return;
      }

      // 캐시 miss + 컨텍스트 부재 → 폴백 불가
      if (!ctx) return;

      // 캐시 miss + 컨텍스트 존재 → GET /scene/audio fetch
      try {
        const url =
          `/scene/audio/${turnId}` +
          `?story_id=${encodeURIComponent(ctx.storyId)}` +
          `&user_id=${encodeURIComponent(ctx.userId)}` +
          `&session_id=${encodeURIComponent(ctx.sessionId)}`;
        const res = await fetch(url, {
          headers: {
            "X-User-Id": ctx.userId,
            "X-Session-Id": ctx.sessionId,
            "X-Story-Id": ctx.storyId,
          },
        });
        if (!res.ok) return; // 404 등 — 무동작 (TTS 미수행 턴)
        const arrayBuffer = await res.arrayBuffer();
        const audioCtx = getAudioContext();
        const audioBuffer = await audioCtx.decodeAudioData(arrayBuffer);

        // 캐시 채우기 + 큐 삽입
        cacheRef.current.set(turnId, [audioBuffer]);
        queueRef.current.push({
          buffer: audioBuffer,
          turnId,
          index: 0,
          chunkType: "character",
        });
        playNext();
      } catch (err) {
        console.warn("[useAudioQueue] 듣기 fetch 실패:", err);
      }
    },
    [playNext, getAudioContext]
  );

  // 재생 중지
  const stop = useCallback(() => {
    if (sourceNodeRef.current) {
      sourceNodeRef.current.onended = null;
      try {
        sourceNodeRef.current.stop();
      } catch {
        // 이미 종료된 경우 무시
      }
      sourceNodeRef.current = null;
    }
    queueRef.current = [];
    playingRef.current = false;
    setPlaying(false);
    setCurrentFragmentDuration(null);
  }, []);

  // 언마운트 시 정리
  useEffect(() => {
    return () => {
      stop();
      if (audioContextRef.current && audioContextRef.current.state !== "closed") {
        void audioContextRef.current.close();
      }
    };
  }, [stop]);

  return {
    currentTurnId,
    playing,
    enqueue,
    replayTurn,
    stop,
    currentFragmentDuration,
  };
}
