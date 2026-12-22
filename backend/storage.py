from __future__ import annotations

import hashlib
import io
import math
import re
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings
import duckdb
import numpy as np
import pandas as pd
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings
from pypdf import PdfReader

from guardrails import open_readonly_duckdb, sanitize_identifier

DATA_DIR = Path(__file__).parent / "runtime_data"
DUCKDB_PATH = DATA_DIR / "analyst.duckdb"
CHROMA_DIR = DATA_DIR / "chromadb"
SAMPLE_DIR = Path(__file__).parent / "sample_data"
COLLECTION_NAME = "executive_knowledge"

STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "into", "over", "under", "about", "against", "between",
    "your", "our", "their", "what", "which", "when", "where", "how", "why",
    "can", "will", "would", "should", "could", "also", "more", "than", "then",
    "its", "been", "being", "not", "all", "any", "each", "both", "such",
}


class LocalHashEmbeddingFunction(EmbeddingFunction[Documents]):
    """Deterministic offline embedding function using signed word + bigram + char-trigram hashing."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _embed_one(self, text: str) -> list[float]:
        vec = np.zeros(self.dim, dtype=np.float32)
        lowered = text.lower()
        tokens = [t for t in re.findall(r"[a-z0-9_]+", lowered) if len(t) > 1 and t not in STOP_WORDS]

        features: list[tuple[str, float]] = []
        for tok in tokens:
            features.append((f"w:{tok}", 2.0))
            if len(tok) > 4:
                features.append((f"stem:{tok[:5]}", 1.2))
            for i in range(max(0, len(tok) - 2)):
                features.append((f"c3:{tok[i:i+3]}", 0.35))
        for i in range(len(tokens) - 1):
            features.append((f"bi:{tokens[i]}_{tokens[i+1]}", 1.5))

        if not features:
            return vec.tolist()

        for feat, weight in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            val = int.from_bytes(digest, byteorder="little", signed=False)
            idx = val % self.dim
            sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
            vec[idx] += sign * weight

        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec.tolist()

    def __call__(self, input: Documents) -> Embeddings:
        return [self._embed_one(doc) for doc in input]


class DataStore:
    """Manages DuckDB (structured) and ChromaDB (unstructured) storage."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or DATA_DIR
        self.duckdb_path = self.data_dir / "analyst.duckdb"
        self.chroma_dir = self.data_dir / "chromadb"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)

        # Ensure DuckDB file exists before any read_only=True connection opens it
        if not self.duckdb_path.exists():
            con = duckdb.connect(str(self.duckdb_path))
            con.close()

        self._embedder = LocalHashEmbeddingFunction(dim=384)
        self._chroma = chromadb.PersistentClient(
            path=str(self.chroma_dir),
            settings=Settings(anonymized_telemetry=False),
        )
        self._collection = self._chroma.get_or_create_collection(
            name=COLLECTION_NAME,
            embedding_function=self._embedder,
            metadata={"hnsw:space": "cosine"},
        )

    def _sanitize_dataframe_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        seen: dict[str, int] = {}
        new_cols: list[str] = []
        for col in df.columns:
            base = sanitize_identifier(str(col), "col")
            count = seen.get(base, 0)
            seen[base] = count + 1
            new_cols.append(base if count == 0 else f"{base}_{count}")
        out = df.copy()
        out.columns = new_cols
        return out

    def load_structured_bytes(self, filename: str, content: bytes, table_name: str | None = None) -> dict[str, Any]:
        ext = Path(filename).suffix.lower()
        safe_table = sanitize_identifier(table_name or filename, "tbl")

        if ext == ".csv":
            df = pd.read_csv(io.BytesIO(content))
        elif ext == ".parquet":
            df = pd.read_parquet(io.BytesIO(content))
        else:
            raise ValueError(f"Unsupported structured extension: {ext}")

        df = self._sanitize_dataframe_columns(df)
        if df.empty:
            raise ValueError("Uploaded structured file contains zero rows.")

        con = duckdb.connect(str(self.duckdb_path))
        try:
            con.register("_incoming_df", df)
            con.execute(f'CREATE OR REPLACE TABLE "{safe_table}" AS SELECT * FROM _incoming_df')
            con.unregister("_incoming_df")
        finally:
            con.close()

        return self.get_table_schema(safe_table)

    def get_table_schema(self, table_name: str) -> dict[str, Any]:
        safe_table = sanitize_identifier(table_name, "tbl")
        con = open_readonly_duckdb(self.duckdb_path)
        try:
            cols_rows = con.execute(f'DESCRIBE "{safe_table}"').fetchall()
            row_count = int(con.execute(f'SELECT COUNT(*) FROM "{safe_table}"').fetchone()[0])
            preview_df = con.execute(f'SELECT * FROM "{safe_table}" LIMIT 5').fetchdf()
        finally:
            con.close()

        columns = [
            {"name": str(r[0]), "type": str(r[1]), "nullable": str(r[2]) == "YES"}
            for r in cols_rows
        ]
        preview = preview_df.where(pd.notna(preview_df), None).to_dict(orient="records")
        return {
            "table_name": safe_table,
            "row_count": row_count,
            "columns": columns,
            "preview": preview,
        }

    def get_all_schemas(self) -> dict[str, Any]:
        con = open_readonly_duckdb(self.duckdb_path)
        try:
            tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
            result: dict[str, Any] = {}
            for tbl in tables:
                cols_rows = con.execute(f'DESCRIBE "{tbl}"').fetchall()
                row_count = int(con.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0])
                preview_df = con.execute(f'SELECT * FROM "{tbl}" LIMIT 3').fetchdf()
                result[tbl] = {
                    "table_name": tbl,
                    "row_count": row_count,
                    "columns": [
                        {"name": str(r[0]), "type": str(r[1]), "nullable": str(r[2]) == "YES"}
                        for r in cols_rows
                    ],
                    "preview": preview_df.where(pd.notna(preview_df), None).to_dict(orient="records"),
                }
            return result
        finally:
            con.close()

    def execute_readonly_sql(self, validated_sql: str) -> pd.DataFrame:
        con = open_readonly_duckdb(self.duckdb_path)
        try:
            return con.execute(validated_sql).fetchdf()
        finally:
            con.close()

    def _chunk_text(self, text: str, doc_name: str) -> list[dict[str, Any]]:
        """Split text into structured, citation-ready chunks preserving section headers."""
        normalized = text.replace("\r\n", "\n").strip()
        # Split on markdown headings or double newlines
        raw_sections = re.split(r"\n(?=#+\s)", normalized)
        chunks: list[dict[str, Any]] = []
        chunk_idx = 0

        for section in raw_sections:
            section = section.strip()
            if not section:
                continue
            lines = section.splitlines()
            heading = ""
            if lines and lines[0].lstrip().startswith("#"):
                heading = lines[0].lstrip("#").strip()
                body = "\n".join(lines[1:]).strip()
            else:
                body = section

            if not body:
                continue

            # Further split long bodies into ~750-char overlapping chunks
            words = body.split()
            max_words = 140
            if len(words) <= max_words:
                chunk_idx += 1
                chunk_id = f"{sanitize_identifier(doc_name, 'doc')}_c{chunk_idx:02d}"
                text_out = f"[{heading}]\n{body}" if heading else body
                chunks.append({
                    "id": chunk_id,
                    "text": text_out,
                    "metadata": {
                        "doc_name": doc_name,
                        "section": heading or f"Chunk {chunk_idx}",
                        "chunk_index": chunk_idx,
                    },
                })
            else:
                step = 110
                for start in range(0, len(words), step):
                    slice_words = words[start:start + max_words]
                    if not slice_words:
                        break
                    chunk_idx += 1
                    chunk_id = f"{sanitize_identifier(doc_name, 'doc')}_c{chunk_idx:02d}"
                    piece = " ".join(slice_words)
                    text_out = f"[{heading}]\n{piece}" if heading else piece
                    chunks.append({
                        "id": chunk_id,
                        "text": text_out,
                        "metadata": {
                            "doc_name": doc_name,
                            "section": heading or f"Chunk {chunk_idx}",
                            "chunk_index": chunk_idx,
                        },
                    })
                    if start + max_words >= len(words):
                        break
        return chunks

    def load_unstructured_bytes(self, filename: str, content: bytes) -> dict[str, Any]:
        ext = Path(filename).suffix.lower()
        safe_name = Path(filename).name

        if ext in {".txt", ".md"}:
            text = content.decode("utf-8", errors="replace")
        elif ext == ".pdf":
            reader = PdfReader(io.BytesIO(content))
            pages = [page.extract_text() or "" for page in reader.pages]
            text = "\n\n".join(pages).strip()
        else:
            raise ValueError(f"Unsupported unstructured extension: {ext}")

        if not text.strip():
            raise ValueError("Uploaded document contains no extractable text.")

        chunks = self._chunk_text(text, safe_name)
        if not chunks:
            raise ValueError("No text chunks could be created from uploaded document.")

        # Remove prior chunks for same document name to avoid duplicates on re-upload
        try:
            existing = self._collection.get(where={"doc_name": safe_name})
            if existing and existing.get("ids"):
                self._collection.delete(ids=existing["ids"])
        except Exception:
            pass

        self._collection.upsert(
            ids=[c["id"] for c in chunks],
            documents=[c["text"] for c in chunks],
            metadatas=[c["metadata"] for c in chunks],
        )

        return {
            "doc_name": safe_name,
            "chunk_count": len(chunks),
            "char_count": len(text),
            "chunk_ids": [c["id"] for c in chunks],
        }

    def list_unstructured_docs(self) -> list[dict[str, Any]]:
        data = self._collection.get(include=["metadatas"])
        metas = data.get("metadatas") or []
        ids = data.get("ids") or []
        grouped: dict[str, dict[str, Any]] = {}
        for cid, meta in zip(ids, metas):
            if not meta:
                continue
            name = str(meta.get("doc_name", "unknown"))
            entry = grouped.setdefault(
                name,
                {"doc_name": name, "chunk_count": 0, "sections": [], "chunk_ids": []},
            )
            entry["chunk_count"] += 1
            entry["chunk_ids"].append(cid)
            sec = str(meta.get("section", ""))
            if sec and sec not in entry["sections"]:
                entry["sections"].append(sec)
        return sorted(grouped.values(), key=lambda x: x["doc_name"])

    def query_chunks(self, query: str, n_results: int = 4) -> list[dict[str, Any]]:
        total = self._collection.count()
        if total == 0:
            return []
        k = min(n_results, total)
        res = self._collection.query(
            query_texts=[query],
            n_results=k,
            include=["documents", "metadatas", "distances"],
        )
        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]

        chunks: list[dict[str, Any]] = []
        for cid, doc, meta, dist in zip(ids, docs, metas, dists):
            similarity = max(0.0, min(1.0, 1.0 - float(dist)))
            chunks.append({
                "chunk_id": cid,
                "text": doc,
                "doc_name": (meta or {}).get("doc_name", "unknown"),
                "section": (meta or {}).get("section", "General"),
                "similarity": round(similarity, 4),
            })
        return chunks

    def count_chunks(self) -> int:
        return int(self._collection.count())

    def seed_sample_data(self) -> dict[str, Any]:
        csv_path = SAMPLE_DIR / "sales_data.csv"
        txt_path = SAMPLE_DIR / "executive_notes.txt"
        structured_info = self.load_structured_bytes("sales_data.csv", csv_path.read_bytes(), "sales_data")
        unstructured_info = self.load_unstructured_bytes("executive_notes.txt", txt_path.read_bytes())
        return {
            "structured": structured_info,
            "unstructured": unstructured_info,
        }


# Singleton store used by FastAPI and graph nodes
_STORE: DataStore | None = None


def get_store() -> DataStore:
    global _STORE
    if _STORE is None:
        _STORE = DataStore()
    return _STORE
