"""Meta-tag Parser — [CREATE_IMG], [IMG], [SUGGESTIONS] 3종 메타 태그 파싱.

API_SPEC §7.1 응답 처리 / SPEC.md S-02 step 7, 12:
- [CREATE_IMG: <prompt>]  → 추출 + 본문 제거. ComfyUI 호출용 프롬프트 반환.
- [IMG]                   → 위치(인덱스) 기록. 본문에 그대로 유지 (§6.3.2).
- [SUGGESTIONS: a|||b|||c] → 추출 + 본문 제거. 3분할된 추천답변 리스트 반환.

parse_meta_tags()는 LLM 응답 원문(raw)을 받아
ParseResult(cleaned_text, create_img_prompts, img_positions, suggestions)를 반환한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


_CREATE_IMG_RE = re.compile(
    r"\[CREATE_IMG:\s*(.+?)\]",
    re.DOTALL,
)

_SUGGESTIONS_RE = re.compile(
    r"\[SUGGESTIONS:\s*(.+?)\]",
    re.DOTALL,
)

_IMG_PLACEHOLDER = "[IMG]"

_SUGGESTIONS_DELIMITER = "|||"


@dataclass(frozen=True)
class ImgPosition:
    """본문 내 [IMG] placeholder의 위치 정보."""
    index: int
    char_offset: int


@dataclass
class ParseResult:
    """메타 태그 파싱 결과."""
    cleaned_text: str
    create_img_prompts: list[str] = field(default_factory=list)
    img_positions: list[ImgPosition] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)


def parse_meta_tags(raw: str) -> ParseResult:
    """LLM 응답 원문에서 메타 태그 3종을 파싱한다.

    처리 순서:
    1. [CREATE_IMG: ...] 추출 + 제거 (매 턴 첫 줄, 다중 허용)
    2. [SUGGESTIONS: ...] 추출 + 제거 (응답 마지막)
    3. [IMG] 위치 기록 (본문에 유지 — §6.3.2)
    """
    text = raw

    # 1) [CREATE_IMG: <prompt>] — 추출 후 본문에서 제거
    create_img_prompts: list[str] = []
    for m in _CREATE_IMG_RE.finditer(text):
        prompt = m.group(1).strip()
        if prompt:
            create_img_prompts.append(prompt)
    text = _CREATE_IMG_RE.sub("", text)

    # 2) [SUGGESTIONS: a|||b|||c] — 추출 후 본문에서 제거
    suggestions: list[str] = []
    sug_match = _SUGGESTIONS_RE.search(text)
    if sug_match:
        raw_items = sug_match.group(1)
        suggestions = [
            item.strip()
            for item in raw_items.split(_SUGGESTIONS_DELIMITER)
            if item.strip()
        ]
    text = _SUGGESTIONS_RE.sub("", text)

    # 앞뒤 빈 줄 정리 (메타 태그 제거로 생긴 여분 개행)
    text = _collapse_blank_lines(text)

    # 3) [IMG] — 위치만 기록, 본문 유지
    img_positions: list[ImgPosition] = []
    idx = 0
    search_start = 0
    while True:
        pos = text.find(_IMG_PLACEHOLDER, search_start)
        if pos == -1:
            break
        img_positions.append(ImgPosition(index=idx, char_offset=pos))
        idx += 1
        search_start = pos + len(_IMG_PLACEHOLDER)

    return ParseResult(
        cleaned_text=text,
        create_img_prompts=create_img_prompts,
        img_positions=img_positions,
        suggestions=suggestions,
    )


def strip_all_meta_tags(raw: str) -> str:
    """모든 메타 태그를 제거한 정제본 반환.

    turns 테이블 저장용 (§8.2: Working Context에는 정제본만 주입).
    [IMG]도 제거한다.
    """
    text = _CREATE_IMG_RE.sub("", raw)
    text = _SUGGESTIONS_RE.sub("", text)
    text = text.replace(_IMG_PLACEHOLDER, "")
    return _collapse_blank_lines(text)


def _collapse_blank_lines(text: str) -> str:
    """연속 빈 줄을 최대 1개로 축소, 앞뒤 공백 제거."""
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
