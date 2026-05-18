"""ComfyUI Image Adapter — SDXL 이미지 생성 인터페이스.

7단계에서 실제 ComfyUI WebSocket API 연결 예정. 현재는 stub.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass


@dataclass(frozen=True)
class GeneratedImage:
    image_b64: str
    prompt: str
    format: str = "png"
    width: int = 1024
    height: int = 1024


class ComfyUIAdapter:
    """ComfyUI 비동기 이미지 생성.

    Stub: 1x1 투명 PNG를 즉시 반환.
    """

    async def generate(self, prompt: str) -> GeneratedImage:
        # 최소 유효 PNG (1x1 transparent)
        dummy_png = base64.b64encode(
            b"\x89PNG\r\n\x1a\n"
            b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
            b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01"
            b"\r\n\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        ).decode()
        return GeneratedImage(image_b64=dummy_png, prompt=prompt)
