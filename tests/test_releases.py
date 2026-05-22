"""Tests for releases module."""

from three_gpp_mcp.releases import (
    ALL_RELEASES,
    FROZEN_RELEASES,
    OPEN_RELEASES,
    discover_versions_for_spec,
    get_frozen_releases,
    get_known_version,
    get_latest_frozen_release,
    get_release_status,
    get_releases_for_search,
)


class TestReleaseConstants:
    """Tests for release constants."""

    def test_frozen_releases_sorted(self) -> None:
        assert FROZEN_RELEASES[0] == "18"
        assert FROZEN_RELEASES[-1] == "1999"

    def test_open_releases(self) -> None:
        assert "19" in OPEN_RELEASES
        assert "20" in OPEN_RELEASES

    def test_all_releases_combines(self) -> None:
        assert len(ALL_RELEASES) == len(FROZEN_RELEASES) + len(OPEN_RELEASES)


class TestReleaseFunctions:
    """Tests for release management functions."""

    def test_get_latest_frozen(self) -> None:
        assert get_latest_frozen_release() == "18"

    def test_get_frozen_releases(self) -> None:
        releases = get_frozen_releases()
        assert releases == FROZEN_RELEASES
        assert releases[0] == "18"

    def test_get_release_status_frozen(self) -> None:
        assert get_release_status("18") == "frozen"
        assert get_release_status("17") == "frozen"
        assert get_release_status("4") == "frozen"

    def test_get_release_status_open(self) -> None:
        assert get_release_status("19") == "open"
        assert get_release_status("20") == "open"

    def test_get_release_status_unknown(self) -> None:
        assert get_release_status("99") == "frozen"


class TestReleasesForSearch:
    """Tests for release search ordering."""

    def test_specific_release(self) -> None:
        result = get_releases_for_search("23.501", "17")
        assert result == ["17"]

    def test_no_release_returns_all_frozen(self) -> None:
        result = get_releases_for_search("23.501")
        assert result == FROZEN_RELEASES


class TestKnownVersions:
    """Tests for known version lookups."""

    def test_get_known_version_23_501_rel18(self) -> None:
        ver = get_known_version("23.501", "18")
        assert ver is not None
        assert ver.encoded == "ic0"
        assert ver.release == 18

    def test_get_known_version_23_501_rel17(self) -> None:
        ver = get_known_version("23.501", "17")
        assert ver is not None
        assert ver.encoded == "h00"

    def test_get_known_version_38_300_rel17(self) -> None:
        ver = get_known_version("38.300", "17")
        assert ver is not None
        assert ver.encoded == "hg0"

    def test_get_known_version_unknown_spec(self) -> None:
        ver = get_known_version("99.999", "18")
        assert ver is None

    def test_get_known_version_unknown_release(self) -> None:
        ver = get_known_version("23.501", "99")
        assert ver is None

    def test_discover_versions_known_spec(self) -> None:
        versions = discover_versions_for_spec("23.501", "18")
        assert len(versions) == 1
        assert versions[0].encoded == "ic0"

    def test_discover_versions_unknown_spec(self) -> None:
        versions = discover_versions_for_spec("99.999", "18")
        assert len(versions) == 0
