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

_WAV_HEADER_SIZE = 44
# 32000 Hz * 1 channel * 2 bytes = 64000 bytes/sec ≈ 1초
_CHUNK_THRESHOLD = 64000

# ── Sentence boundary detector (갈래 A — LLM streaming 중 첫 문장 부분 TTS) ──
#
# LLM streaming 중 누적된 buffer에서 "첫 문장 끝" 또는 "첫 본문 라인 끝"을
# 검출하여 partial TTS spawn 타이밍을 결정한다. 후속 본문은 stream 종료 후 final TTS.
#
# 규칙 (Orchestrator/Regen이 동일 규칙 공유):
#  1) 첫 줄이 `[CREATE_IMG: ...]`로 시작하면 그 줄 끝까지는 본문 아님 → skip
#  2) 본문 시작 후 다음 패턴 중 하나로 첫 문장 종료 감지:
#     - 종결부호 [。.!?♡♥] + (공백/줄바꿈/문자열 끝)
#     - 줄바꿈 2회 연속 (문단 경계)
#     - 본문 누적이 _PARTIAL_MAX_CHARS 초과 시 강제 boundary
#  3) 최소 길이 가드: 본문 첫 문장이 _PARTIAL_MIN_CHARS 미만이면 다음 boundary 대기
#  4) `[IMG]` placeholder는 partial 결과에서 strip (TTS 텍스트에 포함 X)
#  5) `[CREATE_IMG: ...]`가 매칭되지 않은 채 ']'가 안 닫혔으면 미완성 → 대기

_SENTENCE_END_RE = re.compile(r"[。\.!\?♡♥]+(?:\s|\n|$)")
_DOUBLE_NEWLINE_RE = re.compile(r"\n\s*\n")
_CREATE_IMG_LINE_RE = re.compile(r"^\s*\[CREATE_IMG:[^\]]*\](?:\n|$)")
_IMG_PLACEHOLDER = "[IMG]"
# v0.2.16 갈래 A 임계값
_PARTIAL_MIN_CHARS = 10
_PARTIAL_MAX_CHARS = 300


def detect_first_sentence_boundary(
    buffer: str,
    *,
    min_chars: int = _PARTIAL_MIN_CHARS,
    max_chars: int = _PARTIAL_MAX_CHARS,
) -> tuple[str, int] | None:
    """누적 buffer에서 첫 문장(또는 첫 본문 라인) 종료 지점을 찾는다.

    Args:
        buffer: LLM stream 누적 텍스트 (메타 태그 미파싱 raw).
        min_chars: 본문 첫 문장 최소 길이. 미달이면 None 반환.
        max_chars: 본문 누적 강제 boundary 임계.

    Returns:
        (partial_text, consumed_length) 또는 None.
        - partial_text: TTS에 넘길 본문 부분 (CREATE_IMG 제거 + IMG placeholder strip).
        - consumed_length: buffer에서 partial 영역이 차지한 길이 (CREATE_IMG 줄 포함).
        None이면 boundary 미검출 (계속 대기).

    검출 실패는 두 가지:
    1) CREATE_IMG가 미완성 (']' 미도달) → None
    2) CREATE_IMG 이후 본문이 min_chars 미달 또는 boundary 패턴 미매칭 → None
    """
    if not buffer:
        return None

    # 1) [CREATE_IMG: ...] 첫 줄이 있으면 본문 시작 offset 계산
    body_start = 0
    stripped = buffer.lstrip()
    leading_skip = len(buffer) - len(stripped)
    if stripped.startswith("[CREATE_IMG:"):
        # 닫는 ']' + 줄바꿈까지 도달했는지 확인
        m = _CREATE_IMG_LINE_RE.match(stripped)
        if m is None:
            # 미완성 → 대기
            return None
        body_start = leading_skip + m.end()

    body = buffer[body_start:]
    if not body:
        return None

    # 2) 본문에서 boundary 검출 (이중 줄바꿈 → 종결부호 순)
    boundary_end: int | None = None

    dbl_m = _DOUBLE_NEWLINE_RE.search(body)
    if dbl_m is not None:
        boundary_end = dbl_m.end()

    sent_m = _SENTENCE_END_RE.search(body)
    if sent_m is not None:
        if boundary_end is None or sent_m.end() < boundary_end:
            boundary_end = sent_m.end()

    # 3) 강제 boundary (max_chars 초과)
    if boundary_end is None and len(body) >= max_chars:
        boundary_end = max_chars

    if boundary_end is None:
        return None

    # 4) 최소 길이 가드
    partial_body = body[:boundary_end]
    cleaned_body = partial_body.replace(_IMG_PLACEHOLDER, "").strip()
    if len(cleaned_body) < min_chars:
        return None

    consumed_length = body_start + boundary_end
    return cleaned_body, consumed_length


def build_wav(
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


class TTSConfigError(RuntimeError):
    """TTS 레퍼런스 보이스 미설정. config.yaml 안내 목적의 명확한 초기 에러."""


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
        ref_audio_path: str = "",
        prompt_text: str = "",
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
        *,
        index_offset: int = 0,
    ) -> AsyncIterator[AudioFragment]:
        """GPT-SoVITS POST /tts 호출 → AudioFragment 스트림 yield.

        Args:
            text: 합성할 본문.
            voice_mode: dialogue_only | full.
            index_offset: yield되는 fragment.index의 시작값. 갈래 A 부분 TTS에서
                partial→final 직렬 호출 시 final 측이 partial fragment 개수만큼
                offset을 받아 index 단조 증가를 보장한다.
        """
        prepared = prepare_tts_text(text, voice_mode)
        if not prepared:
            return

        # 레퍼런스 보이스 미설정 시 GPT-SoVITS의 불친절한 에러 전에 초기 차단.
        if not self._ref_audio or not self._prompt_text:
            raise TTSConfigError(
                "TTS 레퍼런스 보이스가 설정되지 않았습니다. "
                "config.yaml의 tts.ref_audio_path / tts.prompt_text를 설정하세요."
            )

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

        idx = index_offset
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
                        wav_data = build_wav(pcm_chunk)
                        yield AudioFragment(
                            audio_b64=base64.b64encode(wav_data).decode(),
                            index=idx,
                            sentence="",
                            duration_ms=_pcm_duration_ms(len(pcm_chunk)),
                        )
                        idx += 1

                if buffer:
                    wav_data = build_wav(buffer)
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
