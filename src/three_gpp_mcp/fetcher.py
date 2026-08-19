"""URL construction and download management for 3GPP specs."""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC

import httpx

from .cache import CACHE_DIR, CacheEntry, cache_spec, get_cached_spec
from .models import VersionEncoding, build_spec_url, get_series
from .releases import (
    discover_versions_for_spec,
    get_releases_for_search,
)
from .vector_store import VectorStore

logger = logging.getLogger(__name__)
_vector_store: VectorStore | None = None

def get_vector_store() -> VectorStore:
    global _vector_store
    if _vector_store is None:
        _vector_store = VectorStore()
    return _vector_store

# HTTP configuration
HEAD_TIMEOUT = 10
DOWNLOAD_TIMEOUT = 300
MAX_RETRIES = 2
MIN_REQUEST_INTERVAL = 1.0  # seconds between requests

# User-Agent for 3GPP server (robots.txt allows /ftp/Specs/ for all user-agents)
USER_AGENT = "3gpp-mcp-server/1.0 (+https://github.com/ghislainbourgeois/3gpp_mcp_server)"

# Directory browsing cache: url -> (html_content, timestamp)
_directory_cache: dict[str, tuple[str, float]] = {}
DIRECTORY_CACHE_TTL = 3600  # 1 hour


class SpecNotFoundError(Exception):
    """Raised when a spec cannot be found in any release."""

    def __init__(self, spec_number: str, releases_tried: list[str]) -> None:
        self.spec_number = spec_number
        self.releases_tried = releases_tried
        super().__init__(
            f"Spec {spec_number} not found in any tried release: {releases_tried}"
        )


class SpecDownloadError(Exception):
    """Raised when a spec download fails."""

    def __init__(self, url: str, reason: str) -> None:
        self.url = url
        self.reason = reason
        super().__init__(f"Failed to download {url}: {reason}")


def _enforce_rate_limit() -> None:
    """Enforce minimum interval between HTTP requests."""
    time.sleep(MIN_REQUEST_INTERVAL)


def _get_cached_directory(url: str) -> str | None:
    """Return cached directory listing if available and not expired.

    Args:
        url: The directory listing URL

    Returns:
        Cached HTML content or None if not cached/expired
    """
    cached = _directory_cache.get(url)
    if cached is not None:
        content, timestamp = cached
        if time.time() - timestamp < DIRECTORY_CACHE_TTL:
            return content
        # Expired, remove it
        del _directory_cache[url]
    return None


def _set_cached_directory(url: str, content: str) -> None:
    """Cache a directory listing.

    Args:
        url: The directory listing URL
        content: The HTML content to cache
    """
    _directory_cache[url] = (content, time.time())


def resolve_spec(
    spec_number: str, release: str | None = None
) -> tuple[str, str, VersionEncoding]:
    """Resolve a spec number and release to a concrete version.

    Checks cache first, then tries known versions, then discovers via HTTP.

    Args:
        spec_number: e.g. "23.501"
        release: Optional release number. Defaults to latest frozen.

    Returns:
        Tuple of (spec_number, release, version_encoding)

    Raises:
        SpecNotFoundError: If the spec is not found in any release.
    """
    if release is None:
        from .releases import get_latest_frozen_release
        release = get_latest_frozen_release()

    # Check cache first
    cached = get_cached_spec(spec_number, release)
    if cached is not None:
        version = VersionEncoding(
            release=int(cached.release),
            technical_version=0,
            revision=0,
            encoded=cached.version_encoded,
        )
        return spec_number, release, version

    # Try known versions first
    versions = discover_versions_for_spec(spec_number, release)
    for version in versions:
        url = build_spec_url(spec_number, release, version.encoded)
        if _check_url_exists(url):
            logger.info(
                "Found known spec %s in Release %s version %s",
                spec_number, release, version.encoded,
            )
            return spec_number, release, version

    # Try progressively earlier frozen releases
    releases_to_try = get_releases_for_search(spec_number, release)

    for rel in releases_to_try:
        versions = discover_versions_for_spec(spec_number, rel)
        if versions:
            for version in versions:
                url = build_spec_url(spec_number, rel, version.encoded)
                if _check_url_exists(url):
                    logger.info(
                        "Found known spec %s in Release %s version %s",
                        spec_number, rel, version.encoded,
                    )
                    return spec_number, rel, version
        else:
            # No known versions, try to discover by browsing directory
            discovered = _discover_version_by_browsing(spec_number, rel)
            if discovered:
                # Set spec_number on discovered version for correct filename
                num = spec_number.replace(".", "")
                discovered.spec_number = num
                return spec_number, rel, discovered

    raise SpecNotFoundError(spec_number, releases_to_try)


def download_spec(
    spec_number: str,
    release: str,
    version: VersionEncoding,
) -> CacheEntry:
    """Download a spec file and cache it.

    Args:
        spec_number: e.g. "23.501"
        release: e.g. "18"
        version: VersionEncoding instance

    Returns:
        CacheEntry with the cached file info

    Raises:
        SpecDownloadError: If the download fails.
    """
    url = build_spec_url(spec_number, release, version.encoded)
    series = get_series(spec_number)
    filename = version.filename
    cache_dir = CACHE_DIR / series / release
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / filename

    # Check if already downloaded
    if cache_path.exists():
        file_size = cache_path.stat().st_size
        from datetime import datetime
        entry = CacheEntry(
            spec_number=spec_number,
            series=series,
            release=release,
            version_encoded=version.encoded,
            filename=filename,
            local_path=str(cache_path),
            downloaded_at=datetime.now(UTC).isoformat(),
            file_size_bytes=file_size,
        )
        cache_spec(entry)
        logger.info("Using cached spec: %s", cache_path)
        return entry

    # Download with retries
    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info("Downloading spec %s (attempt %d/%d)", filename, attempt, MAX_RETRIES)
            with httpx.Client(
                timeout=DOWNLOAD_TIMEOUT,
                headers={"User-Agent": USER_AGENT},
            ) as client:
                response = client.get(url)
                if response.status_code == 403:
                    raise SpecDownloadError(
                        url,
                        f"403 Forbidden - server rate-limiting or bot detection "
                        f"(attempt {attempt}/{MAX_RETRIES}). "
                        f"This may be caused by too many requests. "
                        f"Consider waiting before retrying.",
                    )
                response.raise_for_status()

            cache_path.write_bytes(response.content)
            file_size = cache_path.stat().st_size

            from datetime import datetime
            entry = CacheEntry(
                spec_number=spec_number,
                series=series,
                release=release,
                version_encoded=version.encoded,
                filename=filename,
                local_path=str(cache_path),
                downloaded_at=datetime.now(UTC).isoformat(),
                file_size_bytes=file_size,
            )
            cache_spec(entry)
            logger.info("Downloaded and cached: %s (%d bytes)", filename, file_size)

            # We don't trigger indexing here because download_spec only knows about the .zip file.
            # Indexing requires the extracted .docx content.
            # The caller (likely server.py) should handle indexing after parsing.
            return entry

        except SpecDownloadError:
            # Don't retry 403 errors
            raise
        except httpx.HTTPError as e:
            last_error = e
            logger.warning("Download attempt %d failed: %s", attempt, e)
            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)  # Exponential backoff

    raise SpecDownloadError(url, str(last_error) if last_error else "unknown error")


def download_and_resolve(
    spec_number: str, release: str | None = None
) -> CacheEntry:
    """Resolve a spec to its version and download it if needed.

    Convenience method that combines resolve_spec and download_spec.

    Args:
        spec_number: e.g. "23.501"
        release: Optional release number

    Returns:
        CacheEntry with the cached file info
    """
    resolved_spec_number, resolved_release, version = resolve_spec(spec_number, release)
    return download_spec(resolved_spec_number, resolved_release, version)


def _check_url_exists(url: str, timeout: int = HEAD_TIMEOUT) -> bool:
    """Check if a URL exists by sending a HEAD request.

    Args:
        url: The URL to check
        timeout: Request timeout in seconds

    Returns:
        True if the URL returns 200, False otherwise
    """
    _enforce_rate_limit()
    try:
        with httpx.Client(
            timeout=timeout,
            headers={"User-Agent": USER_AGENT},
        ) as client:
            response = client.head(url, follow_redirects=True)
            return response.status_code == 200
    except httpx.HTTPError:
        return False
    except httpx.ConnectError:
        return False


def _discover_version_by_browsing(
    spec_number: str, release: str
) -> VersionEncoding | None:
    """Discover the version encoding by browsing the 3GPP directory listing.

    Uses a cache to avoid repeated directory listing downloads for the
    same release/series combination.

    Args:
        spec_number: e.g. "23.501"
        release: e.g. "18"

    Returns:
        VersionEncoding if found, None otherwise
    """
    series = get_series(spec_number)
    number_without_dot = spec_number.replace(".", "")
    dir_url = f"https://www.3gpp.org/ftp/Specs/latest/Rel-{release}/{series}/"

    # Check cache first
    cached_content = _get_cached_directory(dir_url)
    if cached_content is not None:
        html = cached_content
    else:
        _enforce_rate_limit()
        try:
            with httpx.Client(
                timeout=HEAD_TIMEOUT,
                headers={"User-Agent": USER_AGENT},
            ) as client:
                response = client.get(dir_url)
                response.raise_for_status()
            html = response.text
            _set_cached_directory(dir_url, html)
        except httpx.HTTPError:
            return None

    # Look for the spec file in the directory listing
    pattern = rf'{number_without_dot}-([a-z0-9]+)\.zip'
    matches = re.findall(pattern, html)

    if matches:
        # Return the first match (usually the latest)
        encoded = matches[0]
        logger.info(
            "Discovered version %s for %s in Release %s",
            encoded, spec_number, release,
        )
        return VersionEncoding(
            release=int(release),
            technical_version=0,
            revision=0,
            encoded=encoded,
        )

    return None


def list_available_in_series(
    series: str, release: str
) -> list[dict[str, str]]:
    """List all available specs in a series for a given release.

    Browses the 3GPP FTP directory listing to discover available specs.
    Returns a list of dicts with spec_number, version_encoded, and filename.

    Args:
        series: Series name, e.g. '23_series'
        release: Release number, e.g. '18'

    Returns:
        List of dicts with spec info
    """
    dir_url = f"https://www.3gpp.org/ftp/Specs/latest/Rel-{release}/{series}/"

    # Check cache first
    cached_content = _get_cached_directory(dir_url)
    if cached_content is None:
        _enforce_rate_limit()
        try:
            with httpx.Client(
                timeout=HEAD_TIMEOUT,
                headers={"User-Agent": USER_AGENT},
            ) as client:
                response = client.get(dir_url)
                response.raise_for_status()
            html = response.text
            _set_cached_directory(dir_url, html)
        except httpx.HTTPError:
            return []
    else:
        html = cached_content

    # Parse directory listing to find all .zip files
    # 3GPP directory listings have format like:
    # <a href="https://www.3gpp.org/ftp/Specs/latest/Rel-18/23_series/23501-ic0.zip">23501-ic0.zip</a>
    zip_pattern = re.compile(r'href="[^"]*(\d{5,6}-[a-z0-9]+\.zip)"')
    matches = zip_pattern.findall(html)

    results: list[dict[str, str]] = []
    for filename in matches:
        # Extract spec number from filename (e.g., "23501-ic0.zip" -> "23.501")
        spec_num_encoded = filename.rsplit("-", 1)[0]  # "23501"
        # Insert dot between series number (2 digits) and spec number (3 digits)
        if len(spec_num_encoded) == 5:
            spec_number = f"{spec_num_encoded[:2]}.{spec_num_encoded[2:]}"
        elif len(spec_num_encoded) == 6:
            spec_number = f"{spec_num_encoded[:3]}.{spec_num_encoded[3:]}"
        else:
            continue

        version_encoded = filename.rsplit("-", 1)[1].replace(".zip", "")

        results.append({
            "spec_number": spec_number,
            "version_encoded": version_encoded,
            "filename": filename,
            "release": release,
        })

    return results
