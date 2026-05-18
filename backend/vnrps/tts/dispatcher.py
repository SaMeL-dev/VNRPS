"""TTS Dispatcher — GPT-SoVITS 호출 인터페이스.

7단계에서 실제 HTTP 스트리밍 연결 예정. 현재는 stub.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from typing import AsyncIterator

_NARRATION_PATTERN = re.compile(r"\*(.*?)\*", re.DOTALL)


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
    return raw_text


class TTSDispatcher:
    """GPT-SoVITS streaming_mode=1 호출.

    Stub: 문장 단위로 빈 wav fragment를 yield.
    """

    async def synthesize(
        self,
        text: str,
        voice_mode: str = "dialogue_only",
    ) -> AsyncIterator[AudioFragment]:
        prepared = prepare_tts_text(text, voice_mode)
        if not prepared:
            return

        sentences = [s.strip() for s in re.split(r'(?<=[.!?♡"])\s+', prepared) if s.strip()]
        for idx, sentence in enumerate(sentences):
            dummy_wav = base64.b64encode(b"RIFF" + b"\x00" * 40).decode()
            yield AudioFragment(
                audio_b64=dummy_wav,
                index=idx,
                sentence=sentence,
                duration_ms=max(200, len(sentence) * 50),
            )
