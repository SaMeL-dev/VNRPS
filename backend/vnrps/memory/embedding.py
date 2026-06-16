"""EmbeddingService — BAAI/bge-m3 + ChromaDB 어댑터.

API_SPEC §7.6 구현.
- SentenceTransformer 모델은 프로세스 전역 싱글턴 (1회 로드, ~2GB RAM)
- ChromaDB PersistentClient는 세션별 격리 (세션마다 별도 chroma_db/ 디렉터리)
"""

from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)

# ── 전역 싱글턴: bge-m3 모델 (프로세스 1회 로드) ──
_global_embedder = None


def _get_embedder():
    """SentenceTransformer 싱글턴 반환. 최초 호출 시 로드."""
    global _global_embedder
    if _global_embedder is None:
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
            logger.info("bge-m3 모델 로드 시작 (최초 1회)...")
            _global_embedder = SentenceTransformer("BAAI/bge-m3")
            logger.info("bge-m3 모델 로드 완료.")
        except Exception as exc:
            logger.error("bge-m3 모델 로드 실패: %s", exc)
            raise
    return _global_embedder


class EmbeddingService:
    """세션별 ChromaDB + 전역 bge-m3 임베딩 서비스.

    initialize() 호출 후 사용. 세션마다 별도 인스턴스를 생성해야 한다.
    """

    def __init__(self) -> None:
        self._chroma_db_path: Optional[str] = None
        self._client = None          # chromadb.PersistentClient
        self._collection = None      # chromadb.Collection
        self._initialized = False

    def initialize(self, chroma_db_path: str) -> None:
        """ChromaDB PersistentClient + collection 초기화.

        Args:
            chroma_db_path: 세션별 chroma_db/ 절대·상대 경로.
                            예) stories/lana_default/users/local/sessions/default/chroma_db
        """
        if self._initialized and self._chroma_db_path == chroma_db_path:
            return

        try:
            import chromadb  # type: ignore
        except ImportError as exc:
            raise ImportError("chromadb 패키지가 설치되어 있지 않습니다: pip install chromadb") from exc

        self._chroma_db_path = chroma_db_path
        self._client = chromadb.PersistentClient(path=chroma_db_path)
        self._collection = self._client.get_or_create_collection(
            name="long_term_memory",
            metadata={"hnsw:space": "cosine"},
        )
        self._initialized = True
        logger.info("ChromaDB 초기화 완료: %s", chroma_db_path)

    def _require_init(self) -> None:
        if not self._initialized or self._collection is None:
            raise RuntimeError(
                "EmbeddingService가 초기화되지 않았습니다. initialize(chroma_db_path) 먼저 호출하세요."
            )

    def search_similar(self, query_text: str, top_k: int = 5) -> list[dict]:
        """query_text와 의미적으로 유사한 long_term 항목 top_k 반환.

        Args:
            query_text: 검색 쿼리 (사용자 입력)
            top_k: 반환할 최대 결과 수 (기본 5, S-02 k-NN top-5)

        Returns:
            [{"entry_id": str, "title": str, "summary": str, "distance": float}, ...]
            컬렉션이 비어있거나 top_k보다 항목이 적으면 존재하는 만큼 반환.
        """
        self._require_init()

        count = self._collection.count()
        if count == 0:
            return []

        actual_k = min(top_k, count)
        embedder = _get_embedder()
        query_embedding = embedder.encode(query_text).tolist()

        results = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=actual_k,
        )

        output = []
        ids = results.get("ids", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        documents = results.get("documents", [[]])[0]
        distances = results.get("distances", [[]])[0]

        for entry_id, meta, doc, dist in zip(ids, metadatas, documents, distances):
            output.append(
                {
                    "entry_id": entry_id,
                    "title": meta.get("title", ""),
                    "summary": doc,
                    "distance": dist,
                }
            )

        return output

    def add_entry(
        self,
        entry_id: str,
        title: str,
        summary: str,
        metadata: dict,
    ) -> None:
        """ChromaDB에 long_term 항목 추가.

        Args:
            entry_id: lt_NNN 형식 ID (SQLite long_term_memory entry_id와 동일)
            title: 항목 제목 (metadata["title"]로 저장)
            summary: 요약 본문 (임베딩 벡터 생성 + document로 저장)
            metadata: 추가 메타 (day, time_of_day 등)
        """
        self._require_init()

        embedder = _get_embedder()
        embedding = embedder.encode(summary).tolist()

        self._collection.add(
            ids=[entry_id],
            embeddings=[embedding],
            documents=[summary],
            metadatas=[{"title": title, **metadata}],
        )
        logger.debug("ChromaDB add: %s", entry_id)

    def update_entry(
        self,
        entry_id: str,
        title: str,
        summary: str,
        metadata: dict,
    ) -> None:
        """ChromaDB에서 long_term 항목 갱신 (summary/title 변경 시 embedding 재생성).

        Args:
            entry_id: 대상 항목 ID
            title: 새 제목
            summary: 새 요약 본문
            metadata: 새 메타
        """
        self._require_init()

        embedder = _get_embedder()
        embedding = embedder.encode(summary).tolist()

        self._collection.update(
            ids=[entry_id],
            embeddings=[embedding],
            documents=[summary],
            metadatas=[{"title": title, **metadata}],
        )
        logger.debug("ChromaDB update: %s", entry_id)

    def delete_entries(self, entry_ids: list[str]) -> None:
        """ChromaDB에서 여러 항목 삭제.

        Args:
            entry_ids: 삭제할 entry_id 목록
        """
        self._require_init()

        if not entry_ids:
            return

        self._collection.delete(ids=entry_ids)
        logger.debug("ChromaDB delete: %s", entry_ids)

    def close(self) -> None:
        """리소스 정리. ChromaDB client close → SQLite 파일 핸들 해제.

        Windows에서는 단순 참조 해제만으로 chroma.sqlite3 잠금이 풀리지 않아
        세션 폴더 삭제 시 ``WinError 32`` 발생. 1.0+ 부터 ``client.close()`` 가
        SharedSystem 참조 카운트를 감소시키고 마지막 참조에서 system.stop()을
        호출해 모든 SQLite 연결을 닫는다.
        """
        if self._client is not None:
            try:
                self._client.close()
            except Exception as exc:  # noqa: BLE001
                logger.warning("ChromaDB client.close() 실패: %s", exc)
        self._client = None
        self._collection = None
        self._initialized = False
        logger.debug("EmbeddingService closed.")

    def health_check(self) -> dict:
        """bge-m3 모델 로드 + ChromaDB 컬렉션 확인."""
        try:
            _get_embedder()
            result: dict = {"status": "ok", "embedder": "BAAI/bge-m3"}
            if self._initialized and self._client is not None:
                collections = [c.name for c in self._client.list_collections()]
                result["collections"] = collections
            return result
        except Exception as exc:
            return {"status": "error", "message": str(exc)}
