import json
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vnrps.db.models import TokenUsageLog


class TokenUsageRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def add(
        self,
        turn_id: int,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: str,
        candidate_id: Optional[int] = None,
        cache_read_tokens: int = 0,
        cache_creation_tokens: int = 0,
    ) -> int:
        """token_usage_log에 1행 INSERT. 생성된 row id 반환.

        캐시 토큰(cache_read_tokens, cache_creation_tokens)은 직접 컬럼이 없으므로
        breakdown_json에 JSON 직렬화해 저장한다.
        키명은 SSE 페이로드(API_SPEC §6.3.8)와 동일.
        """
        breakdown = {
            "cache_read_tokens": cache_read_tokens,
            "cache_creation_tokens": cache_creation_tokens,
        }
        row = TokenUsageLog(
            turn_id=turn_id,
            candidate_id=candidate_id,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            breakdown_json=json.dumps(breakdown),
        )
        self._session.add(row)
        await self._session.flush()
        return row.id  # type: ignore[return-value]

    async def list_by_turn(self, turn_id: int) -> list[dict]:
        """특정 turn_id의 사용량 로그를 생성 순으로 반환. DebugConsole Token Usage 탭용."""
        stmt = (
            select(TokenUsageLog)
            .where(TokenUsageLog.turn_id == turn_id)
            .order_by(TokenUsageLog.id.asc())
        )
        result = await self._session.execute(stmt)
        rows = result.scalars().all()
        return [self._to_dict(r) for r in rows]

    @staticmethod
    def _to_dict(row: TokenUsageLog) -> dict:
        breakdown: dict = {}
        if row.breakdown_json:
            try:
                breakdown = json.loads(row.breakdown_json)
            except (json.JSONDecodeError, TypeError):
                breakdown = {}
        return {
            "id": row.id,
            "turn_id": row.turn_id,
            "candidate_id": row.candidate_id,
            "model": row.model,
            "input_tokens": row.input_tokens,
            "output_tokens": row.output_tokens,
            "cost_usd": row.cost_usd,
            "cache_read_tokens": breakdown.get("cache_read_tokens", 0),
            "cache_creation_tokens": breakdown.get("cache_creation_tokens", 0),
            "created_at": row.created_at,
        }
