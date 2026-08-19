import logging
from typing import Any

import lancedb
import pandas as pd
from fastembed import TextEmbedding

from .cache import CACHE_DIR
from .models import get_series

logger = logging.getLogger(__name__)

VECTOR_DB_DIR = CACHE_DIR / "vector_db"
TABLE_NAME = "spec_sections"

class VectorStore:
    def __init__(self) -> None:
        """Initialize the vector store and embedding model."""
        VECTOR_DB_DIR.mkdir(parents=True, exist_ok=True)
        self.db = lancedb.connect(str(VECTOR_DB_DIR))
        # TextEmbedding is lazy-loaded, so it's fine here.
        self.model = TextEmbedding()
        self._ensure_table()

    def _ensure_table(self) -> None:
        """Ensure the vector table exists with the correct schema."""
        if TABLE_NAME not in self.db.list_tables().tables:
            # We create an empty table with the required schema.
            # LanceDB allows creating a table from a pandas DataFrame.
            logger.info("Vector table %s not found. It will be created on first indexing.", TABLE_NAME)

    def index_spec(self, spec_number: str, release: str, sections: list[dict[str, Any]]) -> None:
        """Embed and store a list of sections from a spec."""
        if not sections:
            return

        series = get_series(spec_number)

        # Prepare data for embedding
        # We embed a concatenated string of metadata + content to improve retrieval
        rows = []
        texts_to_embed = []

        for sec in sections:
            num = sec.get("number") or ""
            title = sec.get("title") or ""
            content_list = sec.get("content", [])
            content = "\n".join(content_list) if isinstance(content_list, list) else str(content_list)

            # Truncate content to avoid massive embedding overhead if a section is huge
            # (though 3GPP sections are usually manageable)
            content_truncated = content[:5000]

            # The string used for the actual embedding calculation
            embedding_text = f"Spec {spec_number} ({release}), Section {num} {title}: {content_truncated}"

            rows.append({
                "spec_number": spec_number,
                "release": release,
                "section_number": num,
                "title": title,
                "content": content,
                "series": series
            })
            texts_to_embed.append(embedding_text)

        if not texts_to_embed:
            return

        print(f"DEBUG: Indexing {len(texts_to_embed)} sections for spec {spec_number} (release {release})...")

        # Generate embeddings
        embeddings = list(self.model.embed(texts_to_embed))
        print(f"DEBUG: Generated {len(embeddings)} embeddings")

        # Create DataFrame
        df = pd.DataFrame(rows)
        from typing import Any, cast
        df = df.assign(vector=cast(Any, embeddings))

        # Add to LanceDB
        try:
            table = self.db.open_table(TABLE_NAME)
            print(f"DEBUG: Found existing table {TABLE_NAME}, appending.")
            table.add(df)
        except Exception as e:
            print(f"DEBUG: Table {TABLE_NAME} not found or error opening, creating. Error: {e}")
            self.db.create_table(TABLE_NAME, data=df)

        print(f"DEBUG: Successfully indexed spec {spec_number}.")

    def search(self, query: str, series: str | None = None, release: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
        """Perform a semantic search."""
        try:
            table = self.db.open_table(TABLE_NAME)
        except Exception:
            logger.warning("Vector table %s does not exist. No results returned.", TABLE_NAME)
            return []

        # Embed the query
        query_embedding = list(self.model.embed([query]))[0]

        # Build filter string for LanceDB
        filters = []
        if series:
            filters.append(f"series = '{series}'")
        if release:
            filters.append(f"release = '{release}'")

        filter_str = " AND ".join(filters) if filters else None

        # Execute search
        # LanceDB's .search() uses the vector column by default
        logger.info("Searching in table %s with filter %s", TABLE_NAME, filter_str)
        results = table.search(query_embedding).limit(limit)

        if filter_str:
            results = results.where(filter_str)

        logger.info("Found %d results after filtering", len(results.to_pandas()))
        df_results = results.to_pandas()

        # Convert to list of dicts for MCP tool output
        output = []
        for _, row in df_results.iterrows():
            output.append({
                "spec_number": row["spec_number"],
                "release": row["release"],
                "section_number": row["section_number"],
                "title": row["title"],
                "content": row["content"][:1000] + ("..." if len(row["content"]) > 1000 else "")
            })

        return output

_instance: VectorStore | None = None

def get_vector_store() -> VectorStore:
    """Singleton-ish access to the VectorStore."""
    global _instance
    if _instance is None:
        _instance = VectorStore()
    return _instance
