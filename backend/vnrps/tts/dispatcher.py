"""TTS Dispatcher — GPT-SoVITS streaming_mode=1 호출 (API_SPEC §7.3).

POST /tts → wav 바이너리 스트림 수신 → AudioFragment yield.
연결 실패·5초 타임아웃 시 예외 발생 → Orchestrator가 text_only 폴백 처리.

GPT-SoVITS streaming_mode=1 응답 형식:
  1) 44바이트 WAV 헤더 (RIFF 마커 포함)
  2) raw PCM 청크 (문장별 yield, RIFF 마커 없음)
각 raw PCM 청크에 WAV 헤더를 부착하여 재생 가능한 AudioFragment로 분할.
"""

from __future__ import annotations

import base64
import os
import re
import struct
from dataclasses import dataclass
from typing import AsyncIterator

import httpx

_NARRATION_PATTERN = re.compile(r"\*(.*?)\*", re.DOTALL)

_DEFAULT_REF_AUDIO = "C:/LocalAI/Voice-Train/kr__mutsukinewyear_battle_victory_2.ogg"
_DEFAULT_PROMPT_TEXT = "우후후? 조금은 재미있었구? 뭐... 합격점이려나?"

_WAV_HEADER_SIZE = 44
# 32000 Hz * 1 channel * 2 bytes = 64000 bytes/sec ≈ 1초
_CHUNK_THRESHOLD = 64000


def _build_wav(
    pcm_data: bytes,
    sample_rate: int = 32000,
    channels: int = 1,
    sample_width: int = 2,
) -> bytes:
    """Raw PCM → 완전한 WAV 파일. 44바이트 RIFF 헤더 + PCM 데이터."""
    data_size = len(pcm_data)
    byte_rate = sample_rate * channels * sample_width
    block_align = channels * sample_width
    bits_per_sample = sample_width * 8

    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,  # PCM format
        channels,
        sample_rate,
        byte_rate,
        block_align,
        bits_per_sample,
        b"data",
        data_size,
    )
    return header + pcm_data


def _pcm_duration_ms(
    pcm_bytes: int,
    sample_rate: int = 32000,
    channels: int = 1,
    sample_width: int = 2,
) -> int:
    """PCM 바이트 수 → 재생 시간(ms)."""
    bytes_per_sec = sample_rate * channels * sample_width
    if bytes_per_sec == 0:
        return 0
    return int(pcm_bytes * 1000 / bytes_per_sec)


@dataclass(frozen=True)
class AudioFragment:
    audio_b64: str
    index: int
    sentence: str
    format: str = "wav"
    sample_rate: int = 32000
    duration_ms: int = 0


def prepare_tts_text(raw_text: str, voice_mode: str) -> str:
    """voice_mode에 따른 텍스트 전처리. dialogue_only면 나레이션 제거."""
    if voice_mode == "dialogue_only":
        cleaned = _NARRATION_PATTERN.sub("", raw_text)
        return re.sub(r"\s+", " ", cleaned).strip()
    # full 모드: * 마커 제거 (GPT-SoVITS cut1 문장 분할 방해 방지)
    return raw_text.replace("*", "")


class TTSDispatcher:
    """GPT-SoVITS streaming_mode=1 호출.

    POST /tts로 wav 스트림을 수신하고, PCM 크기 기준 fragment 분할.
    """

    def __init__(
        self,
        host: str | None = None,
        ref_audio_path: str = _DEFAULT_REF_AUDIO,
        prompt_text: str = _DEFAULT_PROMPT_TEXT,
        text_split_method: str = "cut1",
        streaming_mode: int = 1,
    ) -> None:
        self._host = host or os.environ.get("GPT_SOVITS_HOST", "http://127.0.0.1:9880")
        self._ref_audio = ref_audio_path
        self._prompt_text = prompt_text
        self._text_split_method = text_split_method
        self._streaming_mode = streaming_mode
        self._timeout = httpx.Timeout(connect=5.0, read=120.0, write=5.0, pool=5.0)

    async def synthesize(
        self,
        text: str,
        voice_mode: str = "dialogue_only",
    ) -> AsyncIterator[AudioFragment]:
        prepared = prepare_tts_text(text, voice_mode)
        if not prepared:
            return

        payload = {
            "text": prepared,
            "text_lang": "ko",
            "ref_audio_path": self._ref_audio,
            "prompt_text": self._prompt_text,
            "prompt_lang": "ko",
            "text_split_method": self._text_split_method,
            "streaming_mode": self._streaming_mode,
            "media_type": "wav",
        }

        idx = 0
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            async with client.stream("POST", f"{self._host}/tts", json=payload) as resp:
                resp.raise_for_status()
                buffer = b""
                header_skipped = False

                async for chunk in resp.aiter_bytes():
                    buffer += chunk

                    if not header_skipped:
                        if len(buffer) < _WAV_HEADER_SIZE:
                            continue
                        # WAV 헤더(44바이트) 건너뛰고 raw PCM만 유지
                        buffer = buffer[_WAV_HEADER_SIZE:]
                        header_skipped = True

                    while len(buffer) >= _CHUNK_THRESHOLD:
                        pcm_chunk = buffer[:_CHUNK_THRESHOLD]
                        buffer = buffer[_CHUNK_THRESHOLD:]
                        wav_data = _build_wav(pcm_chunk)
                        yield AudioFragment(
                            audio_b64=base64.b64encode(wav_data).decode(),
                            index=idx,
                            sentence="",
                            duration_ms=_pcm_duration_ms(len(pcm_chunk)),
                        )
                        idx += 1

                if buffer:
                    wav_data = _build_wav(buffer)
                    yield AudioFragment(
                        audio_b64=base64.b64encode(wav_data).decode(),
                        index=idx,
                        sentence="",
                        duration_ms=_pcm_duration_ms(len(buffer)),
                    )

    async def health_check(self) -> dict:
        """GET /control — 400 응답이 정상 가동 신호 (ping 엔드포인트 없음)."""
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{self._host}/control")
                if resp.status_code == 400:
                    return {"status": "ok", "message": "GPT-SoVITS running"}
                return {"status": "ok", "status_code": resp.status_code}
        except httpx.ConnectError:
            return {"status": "error", "message": "GPT-SoVITS not running"}
        except Exception as exc:
            return {"status": "error", "message": str(exc)}
