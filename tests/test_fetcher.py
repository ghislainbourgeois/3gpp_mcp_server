"""Tests for fetcher module."""

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from three_gpp_mcp.fetcher import (
    SpecNotFoundError,
    _check_url_exists,
    resolve_spec,
)


class TestCheckUrlExists:
    """Tests for URL existence checking."""

    def test_url_exists(self) -> None:
        mock_response = MagicMock()
        mock_response.status_code = 200

        with patch("three_gpp_mcp.fetcher.httpx.Client") as mock_client:
            mock_client.return_value.__enter__.return_value.head.return_value = mock_response
            assert _check_url_exists("https://example.com/file.zip") is True
            # Verify User-Agent header is set
            mock_client.assert_called_once()
            call_kwargs = mock_client.call_args
            assert call_kwargs[1]["headers"]["User-Agent"] == "3gpp-mcp-server/1.0 (+https://github.com/ghislainbourgeois/3gpp_mcp_server)"

    def test_url_not_found(self) -> None:
        mock_response = MagicMock()
        mock_response.status_code = 404

        with patch("three_gpp_mcp.fetcher.httpx.Client") as mock_client:
            mock_client.return_value.__enter__.return_value.head.return_value = mock_response
            assert _check_url_exists("https://example.com/missing.zip") is False

    def test_url_connection_error(self) -> None:
        import httpx

        with patch("three_gpp_mcp.fetcher.httpx.Client") as mock_client:
            mock_client.return_value.__enter__.return_value.head.side_effect = httpx.ConnectError("fail")
            assert _check_url_exists("https://invalid.example.com/file.zip") is False


class TestResolveSpec:
    """Tests for spec resolution."""

    def setup_method(self) -> None:
        """Use a temporary database for each test."""
        self._tmpdir = tempfile.TemporaryDirectory()
        self._db_path = Path(self._tmpdir.name) / "test.db"
        self._cache_patcher = patch("three_gpp_mcp.cache._get_db_path", return_value=self._db_path)
        self._cache_patcher.start()
        from three_gpp_mcp.cache import initialize_cache
        initialize_cache()

    def teardown_method(self) -> None:
        """Clean up after each test."""
        self._cache_patcher.stop()
        self._tmpdir.cleanup()

    def test_resolve_known_spec(self) -> None:
        """Test resolving a known spec without network calls."""
        with patch("three_gpp_mcp.fetcher._check_url_exists", return_value=True):
            spec_num, rel, ver = resolve_spec("23.501", "18")
            assert spec_num == "23.501"
            assert rel == "18"
            assert ver.encoded == "ic0"

    def test_resolve_unknown_spec_falls_back(self) -> None:
        """Test that unknown specs fall through to discovery."""
        with patch("three_gpp_mcp.fetcher._check_url_exists", return_value=False), patch(
            "three_gpp_mcp.fetcher._discover_version_by_browsing",
            return_value=None,
        ):
                try:
                    resolve_spec("99.999", "18")
                except SpecNotFoundError as e:
                    assert e.spec_number == "99.999"
                    assert "18" in e.releases_tried

    def test_resolve_with_cache_hit(self) -> None:
        """Test that cached specs are returned without network calls."""
        from three_gpp_mcp.cache import CacheEntry, cache_spec

        entry = CacheEntry(
            spec_number="23.501",
            series="23_series",
            release="18",
            version_encoded="ic0",
            filename="23501-ic0.zip",
            local_path="/tmp/test.zip",
            downloaded_at="2024-01-01T00:00:00+00:00",
            file_size_bytes=1000000,
        )
        cache_spec(entry)

        # Should not make any network calls
        with patch("three_gpp_mcp.fetcher._check_url_exists") as mock_check:
            spec_num, rel, ver = resolve_spec("23.501", "18")
            assert spec_num == "23.501"
            assert rel == "18"
            mock_check.assert_not_called()

    def test_resolve_defaults_to_latest_frozen(self) -> None:
        """Test that unspecified release defaults to latest frozen."""
        with patch("three_gpp_mcp.fetcher._check_url_exists", return_value=True):
            spec_num, rel, ver = resolve_spec("23.501")
            assert rel == "18"
            assert ver.encoded == "ic0"
