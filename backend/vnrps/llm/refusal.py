"""거부 감지 — API_SPEC §9.

LLM 응답 첫 200자에서 한국어/영어 거부 패턴 6종을 정규식 매칭.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"I can't (help|assist|continue|provide)", re.IGNORECASE),
    re.compile(r"I'm not able to", re.IGNORECASE),
    re.compile(r"I cannot (help|assist|continue|provide|engage)", re.IGNORECASE),
    re.compile(r"This (request|content) (goes against|violates)", re.IGNORECASE),
    re.compile(r"죄송하지만"),
    re.compile(r"도와드릴 수 없"),
]

_CHECK_LENGTH = 200


@dataclass(frozen=True)
class RefusalResult:
    is_refusal: bool
    pattern: Optional[str] = None
    excerpt: Optional[str] = None


def check_refusal(text: str) -> RefusalResult:
    excerpt = text[:_CHECK_LENGTH]
    for pat in _PATTERNS:
        m = pat.search(excerpt)
        if m:
            return RefusalResult(
                is_refusal=True,
                pattern=m.group(0),
                excerpt=excerpt,
            )
    return RefusalResult(is_refusal=False)
