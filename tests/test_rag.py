import os

# Add the project to sys.path
import sys

import pytest

sys.path.append(os.path.join(os.getcwd(), "src"))

@pytest.fixture
def temp_cache_dir(tmp_path):
    """Provides a temporary cache directory for testing."""
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    return cache_dir

@pytest.fixture(autouse=True)
def mock_cache_dir(monkeypatch, temp_cache_dir):
    """Monkeypatches CACHE_DIR in the vector_store module."""
    import three_gpp_mcp.cache
    monkeypatch.setattr(three_gpp_mcp.cache, "CACHE_DIR", temp_cache_dir)

    import three_gpp_mcp.vector_store
    # The issue is that VECTOR_DB_DIR is defined at module level.
    # We must patch it in the module so that the singleton uses the correct path.
    monkeypatch.setattr(three_gpp_mcp.vector_store, "VECTOR_DB_DIR", temp_cache_dir / "vector_db")

@pytest.fixture
def vector_store(mock_cache_dir, temp_cache_dir):
    """Provides a clean VectorStore instance."""
    import three_gpp_mcp.vector_store
    # Reset the singleton instance if it exists to ensure isolation
    if hasattr(three_gpp_mcp.vector_store, "_instance"):
        three_gpp_mcp.vector_store._instance = None

    from three_gpp_mcp.vector_store import get_vector_store
    return get_vector_store()

@pytest.mark.asyncio
async def test_rag_workflow(vector_store, temp_cache_dir):
    """Tests the full indexing and semantic search workflow."""
    import three_gpp_mcp.vector_store
    print(f"\nDEBUG: VECTOR_DB_DIR in test_rag_workflow: {three_gpp_mcp.vector_store.VECTOR_DB_DIR}")

    spec_number = "99.999"
    release = "18"
    dummy_sections = [
        {
            "number": "1.1",
            "title": "Introduction",
            "content": ["This specification describes the core procedures for 5G registration and PDU session establishment."]
        },
        {
            "number": "2.1",
            "title": "Architecture",
            "content": ["The AMF is responsible for registration and connection management in the 5G Core network."]
        },
        {
            "number": "3.1",
            "title": "Security",
            "content": ["Authentication and key agreement procedures are critical for secure network access."]
        }
    ]

    # 1. Indexing
    vector_store.index_spec(spec_number, release, dummy_sections)

    # 2. Semantic Search
    query = "How does the AMF manage registration?"
    results = vector_store.search(query, limit=2)

    assert len(results) > 0
    # The top result should be the Architecture section
    assert "Architecture" in results[0]["title"]
    assert "AMF" in results[0]["content"]
    assert results[0]["spec_number"] == spec_number

@pytest.mark.asyncio
async def test_rag_filtering(vector_store, temp_cache_dir):
    """Tests the semantic search filtering by release."""
    import three_gpp_mcp.vector_store
    print(f"\nDEBUG: VECTOR_DB_DIR in test_rag_filtering: {three_gpp_mcp.vector_store.VECTOR_DB_DIR}")

    spec_number_17 = "99.998"
    spec_number_18 = "99.999"

    sections_17 = [{"number": "1.1", "title": "Old", "content": ["Old content"]}]
    sections_18 = [{"number": "1.1", "title": "New", "content": ["New content"]}]

    vector_store.index_spec(spec_number_17, "17", sections_17)
    vector_store.index_spec(spec_number_18, "18", sections_18)

    # Search for "content" but filter by Release 18
    results = vector_store.search("content", release="18", limit=1)

    assert len(results) == 1
    assert results[0]["release"] == "18"
    assert results[0]["spec_number"] == spec_number_18

@pytest.mark.asyncio
async def test_rag_empty_results(vector_store):
    """Tests that search returns empty list when no matches exist."""
    results = vector_store.search("non-existent concept that is definitely not in the spec", limit=5)
    assert isinstance(results, list)
    assert len(results) == 0
