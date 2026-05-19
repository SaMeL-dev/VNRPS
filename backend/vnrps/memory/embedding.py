"""ChromaDB + bge-m3 임베딩 엔진 — API_SPEC §7.6.

sentence-transformers BAAI/bge-m3 로컬 로드 + chromadb.PersistentClient k-NN 검색.
첫 로드 시 HuggingFace Hub에서 모델 자동 다운로드 (~2GB).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import chromadb
from sentence_transformers import SentenceTransformer

_COLLECTION_NAME = "long_term_memory"


class EmbeddingEngine:
    def __init__(
        self,
        chroma_db_path: str | Path | None = None,
        model_name: str = "BAAI/bge-m3",
    ) -> None:
        self._model_name = model_name
        self._embedder: SentenceTransformer | None = None
        self._chroma_db_path: str | None = str(chroma_db_path) if chroma_db_path else None
        self._client: chromadb.ClientAPI | None = None
        self._collection: chromadb.Collection | None = None

    def _get_embedder(self) -> SentenceTransformer:
        if self._embedder is None:
            self._embedder = SentenceTransformer(self._model_name)
        return self._embedder

    def _get_collection(self, db_path: str | None = None) -> chromadb.Collection:
        path = db_path or self._chroma_db_path
        if path is None:
            raise ValueError("chroma_db_path is required")
        if self._client is None or self._chroma_db_path != path:
            self._chroma_db_path = path
            self._client = chromadb.PersistentClient(path=path)
            self._collection = self._client.get_or_create_collection(
                name=_COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collection  # type: ignore[return-value]

    def search_similar(
        self,
        query_text: str,
        db_path: str | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """query_text와 의미 유사한 long_term 엔트리 top-k 반환."""
        embedder = self._get_embedder()
        collection = self._get_collection(db_path)
        query_embedding = embedder.encode(query_text).tolist()
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
        )
        if not results["ids"] or not results["ids"][0]:
            return []
        return [
            {
                "entry_id": eid,
                "title": meta.get("title", ""),
                "summary": doc,
                "distance": dist,
            }
            for eid, meta, doc, dist in zip(
                results["ids"][0],
                results["metadatas"][0],
                results["documents"][0],
                results["distances"][0],
            )
        ]

    def add_entry(
        self,
        entry_id: str,
        title: str,
        summary: str,
        metadata: dict[str, Any],
        db_path: str | None = None,
    ) -> None:
        """long_term 엔트리 추가. entry_id = lt_NNN 형식."""
        embedder = self._get_embedder()
        collection = self._get_collection(db_path)
        embedding = embedder.encode(summary).tolist()
        collection.add(
            ids=[entry_id],
            embeddings=[embedding],
            documents=[summary],
            metadatas=[{"title": title, **metadata}],
        )

    def update_entry(
        self,
        entry_id: str,
        title: str,
        summary: str,
        metadata: dict[str, Any],
        db_path: str | None = None,
    ) -> None:
        """기존 long_term 엔트리 갱신. 사용자 편집 시 호출."""
        embedder = self._get_embedder()
        collection = self._get_collection(db_path)
        embedding = embedder.encode(summary).tolist()
        collection.update(
            ids=[entry_id],
            embeddings=[embedding],
            documents=[summary],
            metadatas=[{"title": title, **metadata}],
        )

    def health_check(self) -> dict[str, Any]:
        """PersistentClient 초기화 + 컬렉션 list."""
        try:
            self._get_embedder()
            result: dict[str, Any] = {"status": "ok", "embedder": self._model_name}
            if self._chroma_db_path:
                client = chromadb.PersistentClient(path=self._chroma_db_path)
                collections = [c.name for c in client.list_collections()]
                result["collections"] = collections
            return result
        except Exception as exc:
            return {"status": "error", "message": str(exc)}
