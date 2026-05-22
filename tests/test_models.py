"""Tests for 3GPP models."""

from three_gpp_mcp.models import (
    VersionEncoding,
    build_spec_url,
    get_series,
)


class TestGetSeries:
    """Tests for the get_series function."""

    def test_series_23(self) -> None:
        assert get_series("23.501") == "23_series"

    def test_series_38(self) -> None:
        assert get_series("38.300") == "38_series"

    def test_series_28(self) -> None:
        assert get_series("28.503") == "28_series"

    def test_series_24(self) -> None:
        assert get_series("24.501") == "24_series"


class TestBuildSpecUrl:
    """Tests for the build_spec_url function."""

    def test_url_23_501(self) -> None:
        url = build_spec_url("23.501", "18", "ic0")
        assert url == "https://www.3gpp.org/ftp/Specs/latest/Rel-18/23_series/23501-ic0.zip"

    def test_url_38_300(self) -> None:
        url = build_spec_url("38.300", "17", "hg0")
        assert url == "https://www.3gpp.org/ftp/Specs/latest/Rel-17/38_series/38300-hg0.zip"

    def test_url_decimal_format(self) -> None:
        url = build_spec_url("23.003", "8", "083700")
        assert url == "https://www.3gpp.org/ftp/Specs/latest/Rel-8/23_series/23003-083700.zip"


class TestVersionEncoding:
    """Tests for the VersionEncoding model."""

    def test_filename_with_spec_number(self) -> None:
        v = VersionEncoding(
            release=18,
            technical_version=12,
            revision=0,
            encoded="ic0",
            spec_number="23501",
        )
        assert v.filename == "23501-ic0.zip"

    def test_filename_without_spec_number(self) -> None:
        v = VersionEncoding(
            release=18,
            technical_version=12,
            revision=0,
            encoded="ic0",
        )
        assert v.filename == "-ic0.zip"

    def test_build_url(self) -> None:
        v = VersionEncoding(
            release=18,
            technical_version=12,
            revision=0,
            encoded="ic0",
            spec_number="23501",
        )
        url = v.build_url("18", "23_series")
        assert url == "https://www.3gpp.org/ftp/Specs/latest/Rel-18/23_series/23501-ic0.zip"

    def test_known_versions_in_releases(self) -> None:
        from three_gpp_mcp.releases import KNOWN_VERSIONS

        assert "23.501" in KNOWN_VERSIONS
        assert "18" in KNOWN_VERSIONS["23.501"]
        assert KNOWN_VERSIONS["23.501"]["18"].encoded == "ic0"

        assert "38.300" in KNOWN_VERSIONS
        assert "17" in KNOWN_VERSIONS["38.300"]
        assert KNOWN_VERSIONS["38.300"]["17"].encoded == "hg0"
