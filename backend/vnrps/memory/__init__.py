"""Memory 4계층 패키지.

- EmbeddingService: BAAI/bge-m3 + ChromaDB (API_SPEC §7.6)
- SummaryService: Gemma 4 E4B Ollama 스텁 (7단계 연동 예정)
- MemoryManager: 4계층 조립 오케스트레이터 (ARCHITECTURE §3.4)
"""

from vnrps.memory.embedding import EmbeddingService
from vnrps.memory.manager import MemoryManager
from vnrps.memory.summary import SummaryService

__all__ = ["EmbeddingService", "MemoryManager", "SummaryService"]
