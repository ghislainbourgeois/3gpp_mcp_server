"""Release version management for 3GPP specifications."""

from __future__ import annotations

from .models import VersionEncoding

# Frozen releases (stable, no new features), sorted newest first
FROZEN_RELEASES: list[str] = [
    "18", "17", "16", "15", "14", "13", "12", "11",
    "10", "9", "8", "7", "6", "5", "4", "1999",
]

# Open releases (ongoing development)
OPEN_RELEASES: list[str] = ["19", "20"]

ALL_RELEASES: list[str] = FROZEN_RELEASES + OPEN_RELEASES

# Known versions for common specs.
# Maps spec_number -> release -> VersionEncoding
# These are discovered from the 3GPP server and cached.
KNOWN_VERSIONS: dict[str, dict[str, VersionEncoding]] = {
    "23.501": {
        "18": VersionEncoding(
            release=18, technical_version=12, revision=0, encoded="ic0",
            spec_number="23501",
        ),
        "17": VersionEncoding(
            release=17, technical_version=0, revision=0, encoded="h00",
            spec_number="23501",
        ),
        "16": VersionEncoding(
            release=16, technical_version=0, revision=0, encoded="g00",
            spec_number="23501",
        ),
    },
    "23.502": {
        "18": VersionEncoding(
            release=18, technical_version=13, revision=0, encoded="id0",
            spec_number="23502",
        ),
        "17": VersionEncoding(
            release=17, technical_version=4, revision=0, encoded="h40",
            spec_number="23502",
        ),
        "16": VersionEncoding(
            release=16, technical_version=4, revision=0, encoded="g40",
            spec_number="23502",
        ),
    },
    "23.003": {
        "18": VersionEncoding(
            release=18, technical_version=22, revision=0, encoded="i70",
            spec_number="23003",
        ),
        "17": VersionEncoding(
            release=17, technical_version=4, revision=0, encoded="h40",
            spec_number="23003",
        ),
        "16": VersionEncoding(
            release=16, technical_version=1, revision=0, encoded="g10",
            spec_number="23003",
        ),
    },
    "38.300": {
        "18": VersionEncoding(
            release=18, technical_version=3, revision=0, encoded="ic0",
            spec_number="38300",
        ),
        "17": VersionEncoding(
            release=17, technical_version=16, revision=0, encoded="hg0",
            spec_number="38300",
        ),
        "16": VersionEncoding(
            release=16, technical_version=0, revision=0, encoded="g00",
            spec_number="38300",
        ),
    },
}


def get_latest_frozen_release() -> str:
    """Get the latest frozen (stable) release number."""
    return FROZEN_RELEASES[0]


def get_release_status(release: str) -> str:
    """Get the status of a release (frozen or open)."""
    if release in FROZEN_RELEASES:
        return "frozen"
    if release in OPEN_RELEASES:
        return "open"
    return "frozen"  # Unknown releases treated as frozen


def get_frozen_releases() -> list[str]:
    """Get a list of all frozen releases, newest first."""
    return list(FROZEN_RELEASES)


def get_releases_for_search(spec_number: str, release: str | None = None) -> list[str]:
    """Get the list of releases to search when looking for a spec.

    If a specific release is given, return only that release.
    Otherwise, return frozen releases starting from latest.

    Args:
        spec_number: The spec number (e.g. "23.501")
        release: Optional specific release to target

    Returns:
        Ordered list of release numbers to try
    """
    if release is not None:
        return [release]
    return list(FROZEN_RELEASES)


def get_known_version(
    spec_number: str, release: str
) -> VersionEncoding | None:
    """Get a known version for a spec in a given release.

    Args:
        spec_number: The spec number (e.g. "23.501")
        release: The release number (e.g. "18")

    Returns:
        VersionEncoding if known, None otherwise
    """
    if spec_number in KNOWN_VERSIONS:
        versions = KNOWN_VERSIONS[spec_number]
        if release in versions:
            return versions[release]
    return None


def discover_versions_for_spec(
    spec_number: str, release: str
) -> list[VersionEncoding]:
    """Get all known versions for a spec in a given release.

    Args:
        spec_number: The spec number (e.g. "23.501")
        release: The release number (e.g. "18")

    Returns:
        List of VersionEncoding instances
    """
    known = get_known_version(spec_number, release)
    if known is not None:
        return [known]

    # For unknown specs, return an empty list - the fetcher will discover versions
    return []
