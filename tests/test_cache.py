"""Tests for cache module."""

import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from three_gpp_mcp.cache import (
    CacheEntry,
    cache_spec,
    get_cache_dir,
    get_cache_file_path,
    get_cached_spec,
    get_cached_spec_by_version,
    initialize_cache,
    list_cached_specs,
    remove_cached_spec,
)


def _make_entry(
    spec_number: str = "23.501",
    release: str = "18",
    version_encoded: str = "ic0",
    series: str | None = None,
) -> CacheEntry:
    """Create a test cache entry."""
    if series is None:
        prefix = spec_number.split(".")[0]
        series = f"{prefix}_series"
    return CacheEntry(
        spec_number=spec_number,
        series=series,
        release=release,
        version_encoded=version_encoded,
        filename=f"{spec_number.replace('.', '')}-{version_encoded}.zip",
        local_path=f"/tmp/specs/{spec_number.replace('.', '')}-{version_encoded}.zip",
        downloaded_at="2024-01-01T00:00:00+00:00",
        file_size_bytes=1000000,
    )


class TestXDGCacheDir:
    """Tests for XDG cache directory configuration."""

    def test_cache_dir_uses_xdg_cache_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir, patch.dict(os.environ, {"XDG_CACHE_HOME": tmpdir}):
            # Force reimport to pick up new env var
            import importlib

            import three_gpp_mcp.cache
            importlib.reload(three_gpp_mcp.cache)

            assert Path(tmpdir) / "3gpp_mcp_server" == three_gpp_mcp.cache.CACHE_DIR

    def test_cache_dir_fallback_when_no_xdg(self) -> None:
        # Remove XDG_CACHE_HOME if set
        env_copy = os.environ.copy()
        if "XDG_CACHE_HOME" in os.environ:
            del os.environ["XDG_CACHE_HOME"]
        try:
            import importlib

            import three_gpp_mcp.cache
            importlib.reload(three_gpp_mcp.cache)

            expected = Path.home() / ".cache" / "3gpp_mcp_server"
            assert expected == three_gpp_mcp.cache.CACHE_DIR
        finally:
            os.environ.clear()
            os.environ.update(env_copy)


class TestCacheInitialization:
    """Tests for cache initialization."""

    def test_initialize_creates_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir, patch(
            "three_gpp_mcp.cache._get_db_path", return_value=Path(tmpdir) / "test.db"
        ):
            initialize_cache()
            db_path = Path(tmpdir) / "test.db"
            assert db_path.exists()

    def test_cache_dir_exists(self) -> None:
        cache_dir = get_cache_dir()
        assert cache_dir.is_dir()


class TestCacheFilepath:
    """Tests for deterministic cache file path generation."""

    def test_get_cache_file_path_construction(self) -> None:
        path = get_cache_file_path("23.501", "18", "ic0")
        assert "23_series" in str(path)
        assert "18" in str(path)
        assert path.name == "23501-ic0.zip"

    def test_get_cache_file_path_different_series(self) -> None:
        path = get_cache_file_path("38.300", "18", "ic0")
        assert "38_series" in str(path)
        assert path.name == "38300-ic0.zip"


class TestCacheOperations:
    """Tests for cache CRUD operations."""

    def setup_method(self) -> None:
        """Use a temporary database for each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self._db_path = Path(self._tmpdir.name) / "test.db"
        self._patcher = patch("three_gpp_mcp.cache._get_db_path", return_value=self._db_path)
        self._patcher.start()
        initialize_cache()

    def teardown_method(self) -> None:
        """Clean up after each test."""
        self._patcher.stop()
        self._tmpdir.cleanup()

    def test_cache_and_retrieve_spec(self) -> None:
        entry = _make_entry()
        cache_spec(entry)

        result = get_cached_spec("23.501", "18")
        assert result is not None
        assert result.spec_number == "23.501"
        assert result.release == "18"
        assert result.version_encoded == "ic0"

    def test_cache_and_retrieve_by_version(self) -> None:
        entry = _make_entry()
        cache_spec(entry)

        result = get_cached_spec_by_version("23.501", "18", "ic0")
        assert result is not None
        assert result.version_encoded == "ic0"

    def test_get_nonexistent_spec(self) -> None:
        result = get_cached_spec("99.999", "18")
        assert result is None

    def test_get_nonexistent_version(self) -> None:
        entry = _make_entry()
        cache_spec(entry)

        result = get_cached_spec_by_version("23.501", "18", "nonexistent")
        assert result is None

    def test_list_cached_specs(self) -> None:
        entry1 = _make_entry("23.501", "18", "ic0")
        entry2 = _make_entry("23.502", "18", "id0")
        entry3 = _make_entry("23.501", "17", "h00")

        cache_spec(entry1)
        cache_spec(entry2)
        cache_spec(entry3)

        all_specs = list_cached_specs()
        assert len(all_specs) == 3

    def test_list_cached_specs_filter_by_series(self) -> None:
        entry1 = _make_entry("23.501", "18", "ic0")
        entry2 = _make_entry("38.300", "18", "ic0")

        cache_spec(entry1)
        cache_spec(entry2)

        series_specs = list_cached_specs(series="23_series")
        assert len(series_specs) == 1
        assert series_specs[0].spec_number == "23.501"

    def test_list_cached_specs_filter_by_release(self) -> None:
        entry1 = _make_entry("23.501", "18", "ic0")
        entry2 = _make_entry("23.501", "17", "h00")

        cache_spec(entry1)
        cache_spec(entry2)

        release_specs = list_cached_specs(release="18")
        assert len(release_specs) == 1
        assert release_specs[0].release == "18"

    def test_remove_cached_spec(self) -> None:
        entry = _make_entry()
        cache_spec(entry)

        result = remove_cached_spec("23.501", "18", "ic0")
        assert result is True

        result = get_cached_spec("23.501", "18")
        assert result is None

    def test_remove_nonexistent_spec(self) -> None:
        result = remove_cached_spec("99.999", "18", "ic0")
        assert result is False

    def test_replace_cached_spec(self) -> None:
        entry1 = _make_entry("23.501", "18", "ic0")
        entry2 = _make_entry("23.501", "18", "new0")
        entry2.downloaded_at = "2024-02-01T00:00:00+00:00"

        cache_spec(entry1)
        cache_spec(entry2)

        # Should return the latest version
        result = get_cached_spec("23.501", "18")
        assert result is not None
        assert result.version_encoded == "new0"
