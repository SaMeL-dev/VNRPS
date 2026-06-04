"""Meta-tag Parser — v0.2.15 메타 태그 5종 파싱.

API_SPEC §7.1 응답 처리 / SPEC.md S-02 step 7, 12 / CLAUDE.md §11.3:
- [CREATE_IMG: <prompt>]  → 추출 + 본문 제거. ComfyUI 호출용 프롬프트 반환.
- [IMG]                   → 위치(인덱스) 기록. 본문에 그대로 유지 (§6.3.2).
- [SUGGESTIONS: a|||b|||c] → 추출 + 본문 제거. 3분할된 추천답변 리스트 반환.
- [STATE_DELTA: affection=±N, submission=+M] (v0.2.15) → 추출 + 본문 제거.
    * 형식: 콤마로 구분된 key=value 쌍. 게이지 생략 가능
      (예: `[STATE_DELTA: affection=+3]` 단독도 valid)
    * 알려진 키: affection / submission. 미지원 키는 무시
    * 값은 정수(부호 포함). 파싱 실패 → 해당 키 None 처리
    * 다중 매칭 시 첫 번째만 채택, 나머지 토큰은 본문에서 모두 제거
    * 백엔드 parser가 추출 후 MemoryRepository.update_gauge_state 호출 →
      SSE memory_updated(trigger="gauge_changed") 송출
    * 응답 정제본(turns.assistant_response)에 저장 X (메타 태그 누적 환각 방지)
- [TIME_ADVANCE: <unit>]  → 추출 + 본문 제거. v0.2.10 신규.
    * unit ∈ {morning, afternoon, evening, night, day}
    * morning/afternoon/evening/night: turns.time_of_day 갱신만 (memory 트리거 X)
    * day: 일일 요약 트리거 (long_term 직행 INSERT, daily_summary 슬롯)
    * 다중 매칭 시 첫 번째만 채택, 나머지 토큰은 본문에서 모두 제거.
    * 유효하지 않은 unit (정규식 미매칭)은 본문 그대로 두고 time_advance=None.

parse_meta_tags()는 LLM 응답 원문(raw)을 받아 ParseResult를 반환한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal, Optional


TimeAdvanceUnit = Literal["morning", "afternoon", "evening", "night", "day"]


_CREATE_IMG_RE = re.compile(
    r"\[CREATE_IMG:\s*(.+?)\]",
    re.DOTALL,
)

_SUGGESTIONS_RE = re.compile(
    r"\[SUGGESTIONS:\s*(.+?)\]",
    re.DOTALL,
)

# v0.2.10: 4번째 메타 태그. 유효 unit 5종만 매칭 (invalid는 본문 그대로).
_TIME_ADVANCE_RE = re.compile(
    r"\[TIME_ADVANCE:\s*(morning|afternoon|evening|night|day)\s*\]",
)

# v0.2.15: 5번째 메타 태그. 본문에서 [STATE_DELTA: ...] 토큰 추출.
# 내부 key=value 쌍 파싱은 _parse_state_delta_body가 담당 (콤마 구분, 게이지 생략 허용).
# 토큰 본문에 '['/']' 문자가 없는 단순 형식만 매칭 (안전성 우선).
_STATE_DELTA_RE = re.compile(
    r"\[STATE_DELTA:\s*([^\[\]]+?)\s*\]",
)

# 알려진 게이지 키 (확장 시 추가). 미지원 키는 silently 무시.
_KNOWN_GAUGE_KEYS = {"affection", "submission"}

# key=value 단일 쌍 매칭. value는 옵션 부호(±) + 숫자.
_STATE_DELTA_KV_RE = re.compile(
    r"^\s*([a-zA-Z_]+)\s*=\s*([+-]?\d+)\s*$",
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
    # v0.2.10 신규: [TIME_ADVANCE: <unit>] 첫 매칭 값. 미매칭 시 None.
    time_advance: Optional[TimeAdvanceUnit] = None
    # v0.2.15 신규: [STATE_DELTA: ...] 파싱 결과.
    # 첫 매칭 토큰의 key=value 쌍을 파싱한 dict. 미매칭 시 None.
    # 형식: {"affection": int|None, "submission": int|None}
    # 알려진 키만 채우고, 출력 안된 게이지는 None (LLM 침묵 = 변동 없음 신호).
    # 토큰 자체가 비어 있거나 모든 키 파싱 실패 시에도 None.
    state_delta: Optional[dict] = None


def parse_meta_tags(raw: str) -> ParseResult:
    """LLM 응답 원문에서 메타 태그 5종을 파싱한다 (v0.2.15).

    처리 순서:
    1. [CREATE_IMG: ...] 추출 + 제거 (매 턴 첫 줄, 다중 허용)
    2. [SUGGESTIONS: ...] 추출 + 제거 (응답 마지막)
    3. [STATE_DELTA: ...] 추출 + 제거 (v0.2.15, 첫 매칭만 채택)
    4. [TIME_ADVANCE: ...] 추출 + 제거 (v0.2.10, 첫 매칭만 채택)
    5. [IMG] 위치 기록 (본문에 유지 — §6.3.2)

    STATE_DELTA·TIME_ADVANCE 둘 다 응답 마지막 줄 단독 출력 규칙 (API_SPEC §8.1).
    동시 출력 시 STATE_DELTA가 더 앞 줄이지만, parser는 순서와 무관하게 동작한다
    (각각 첫 매칭만 채택, 본문에서는 모두 제거).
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

    # 3) [STATE_DELTA: ...] — 첫 매칭만 채택. 본문의 모든 토큰 제거 (v0.2.15).
    #    파싱 실패·빈 페이로드·미지원 키만 있는 경우 state_delta=None 유지.
    state_delta: Optional[dict] = None
    sd_match = _STATE_DELTA_RE.search(text)
    if sd_match:
        parsed = _parse_state_delta_body(sd_match.group(1))
        # 모든 알려진 키가 None이면 의미 없는 토큰 → state_delta=None
        if parsed and any(v is not None for v in parsed.values()):
            state_delta = parsed
    text = _STATE_DELTA_RE.sub("", text)

    # 4) [TIME_ADVANCE: <unit>] — 첫 매칭만 채택. 본문의 모든 유효 토큰 제거.
    #    invalid unit (정규식 미매칭)은 본문에 그대로 남음.
    time_advance: Optional[TimeAdvanceUnit] = None
    ta_match = _TIME_ADVANCE_RE.search(text)
    if ta_match:
        # mypy/pyright는 정규식 group을 str로만 좁히므로 cast 의도로 명시 할당.
        time_advance = ta_match.group(1)  # type: ignore[assignment]
    text = _TIME_ADVANCE_RE.sub("", text)

    # 앞뒤 빈 줄 정리 (메타 태그 제거로 생긴 여분 개행)
    text = _collapse_blank_lines(text)

    # 5) [IMG] — 위치만 기록, 본문 유지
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
        time_advance=time_advance,
        state_delta=state_delta,
    )


def strip_all_meta_tags(raw: str) -> str:
    """모든 메타 태그를 제거한 정제본 반환 (v0.2.15 — 5종).

    turns 테이블 저장용 (§8.2: Working Context에는 정제본만 주입).
    [IMG], [TIME_ADVANCE], [STATE_DELTA] 모두 제거한다.
    특히 [STATE_DELTA]는 LLM 컨텍스트로 재주입되면 자기 추정으로 게이지를
    임의 출력하는 환각 위험 → 정제본에서 반드시 제거 (API_SPEC §8.2 v0.2.15).
    """
    text = _CREATE_IMG_RE.sub("", raw)
    text = _SUGGESTIONS_RE.sub("", text)
    text = _STATE_DELTA_RE.sub("", text)
    text = _TIME_ADVANCE_RE.sub("", text)
    text = text.replace(_IMG_PLACEHOLDER, "")
    return _collapse_blank_lines(text)


def _parse_state_delta_body(body: str) -> Optional[dict]:
    """[STATE_DELTA: <body>] 내부 페이로드 파싱 (v0.2.15).

    형식: 콤마 구분된 `key=value` 쌍 (예: `affection=+3, submission=+2`).
    - 알려진 키(affection / submission)만 채움. 미지원 키는 silently 무시.
    - 값은 옵션 부호(±) + 정수. 파싱 실패 시 해당 키 미설정.
    - 모든 알려진 키 미매칭 시 None 반환.

    Returns:
        {"affection": int|None, "submission": int|None} 또는 None.
        각 키는 LLM이 출력한 경우에만 int, 미출력 시 None (변동 없음 신호).
    """
    if not body or not body.strip():
        return None

    result: dict[str, Optional[int]] = {key: None for key in _KNOWN_GAUGE_KEYS}
    matched_any = False

    for pair in body.split(","):
        pair = pair.strip()
        if not pair:
            continue
        m = _STATE_DELTA_KV_RE.match(pair)
        if m is None:
            continue
        key = m.group(1).lower()
        if key not in _KNOWN_GAUGE_KEYS:
            continue
        try:
            result[key] = int(m.group(2))
            matched_any = True
        except ValueError:
            continue

    return result if matched_any else None


def _collapse_blank_lines(text: str) -> str:
    """연속 빈 줄을 최대 1개로 축소, 앞뒤 공백 제거."""
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
