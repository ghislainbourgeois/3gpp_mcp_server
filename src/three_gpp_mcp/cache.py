"""SQLite-based cache management for downloaded 3GPP specs."""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from .models import CacheEntry, SpecInfo, get_series

__all__ = [
    "CACHE_DIR",
    "CacheEntry",
    "cache_spec",
    "get_cache_dir",
    "get_cache_file_path",
    "get_cached_spec",
    "get_cached_spec_by_version",
    "initialize_cache",
    "list_cached_specs",
    "migrate_old_cache",
    "remove_cached_spec",
]

logger = logging.getLogger(__name__)

# Use XDG_CACHE_HOME if set, otherwise fall back to ~/.cache
_xdg_cache = os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))
CACHE_DIR = Path(_xdg_cache) / "3gpp_mcp_server"

# Legacy cache path (for migration)
_OLD_CACHE_DIR = Path.home() / ".cache" / "3gpp-specs"


def _get_db_path() -> Path:
    """Get the path to the SQLite database file."""
    db_dir = CACHE_DIR / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    return db_dir / "cache.db"


def get_cache_file_path(spec_number: str, release: str, version_encoded: str) -> Path:
    """Get the deterministic cache file path for a spec.

    This function constructs the path without relying on stored local_path values,
    which may be stale (pointing to temp directories).

    Args:
        spec_number: e.g. "23.501"
        release: e.g. "18"
        version_encoded: e.g. "ic0"

    Returns:
        Path to the cached .zip file
    """
    series = get_series(spec_number)
    number_without_dot = spec_number.replace(".", "")
    filename = f"{number_without_dot}-{version_encoded}.zip"
    return CACHE_DIR / series / release / filename


def _migrate_entry_to_new_path(entry: CacheEntry) -> CacheEntry:
    """Migrate a cache entry to use the new deterministic path.

    If the old local_path file doesn't exist but the new path does, update the entry.
    Returns the updated entry (or original if no migration needed).
    """
    new_path = get_cache_file_path(
        entry.spec_number, entry.release, entry.version_encoded
    )
    if not Path(entry.local_path).exists() and new_path.exists():
        logger.info(
            "Migrating cache entry %s release=%s version=%s to new path",
            entry.spec_number, entry.release, entry.version_encoded,
        )
        entry.local_path = str(new_path)
        entry.file_size_bytes = new_path.stat().st_size
    return entry


def _get_connection() -> sqlite3.Connection:
    """Get a connection to the SQLite database."""
    db_path = _get_db_path()
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def initialize_cache() -> None:
    """Initialize the cache database schema if it doesn't exist.

    Also runs migration to repair stale local_path entries and
    migrate from the old cache directory if it exists.
    """
    conn = _get_connection()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS specs (
                spec_number TEXT NOT NULL,
                series TEXT NOT NULL,
                release TEXT NOT NULL,
                version_encoded TEXT NOT NULL,
                filename TEXT NOT NULL,
                local_path TEXT NOT NULL,
                downloaded_at TEXT NOT NULL,
                file_size_bytes INTEGER,
                PRIMARY KEY (spec_number, release, version_encoded)
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_specs_lookup
            ON specs (spec_number, release)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_specs_series_release
            ON specs (series, release)
        """)
        conn.commit()

        # Migrate stale local_path entries
        _repair_stale_paths(conn)

    finally:
        conn.close()

    # Migrate from old cache directory
    migrate_old_cache()


def _repair_stale_paths(conn: sqlite3.Connection) -> None:
    """Repair cache entries whose local_path points to non-existent files.

    If the new deterministic path exists, update the entry.
    If neither path exists, remove the stale entry.
    """
    cursor = conn.execute(
        "SELECT spec_number, release, version_encoded, local_path, file_size_bytes FROM specs"
    )
    rows = cursor.fetchall()

    for row in rows:
        spec_number = row["spec_number"]
        release = row["release"]
        version_encoded = row["version_encoded"]
        old_path = row["local_path"]
        old_size = row["file_size_bytes"]

        new_path = get_cache_file_path(spec_number, release, version_encoded)

        if Path(old_path).exists():
            # Old path still valid, update to new path
            conn.execute(
                "UPDATE specs SET local_path = ?, file_size_bytes = ? "
                "WHERE spec_number = ? AND release = ? AND version_encoded = ?",
                (str(new_path), old_size, spec_number, release, version_encoded),
            )
        elif new_path.exists():
            # New path exists (from migration), use it
            new_size = new_path.stat().st_size
            conn.execute(
                "UPDATE specs SET local_path = ?, file_size_bytes = ? "
                "WHERE spec_number = ? AND release = ? AND version_encoded = ?",
                (str(new_path), new_size, spec_number, release, version_encoded),
            )
        else:
            # Neither path exists, remove stale entry
            logger.debug(
                "Removing stale cache entry: %s release=%s version=%s",
                spec_number, release, version_encoded,
            )
            conn.execute(
                "DELETE FROM specs "
                "WHERE spec_number = ? AND release = ? AND version_encoded = ?",
                (spec_number, release, version_encoded),
            )

    if conn.total_changes > 0:
        conn.commit()


def migrate_old_cache() -> None:
    """Migrate cache from old location (~/.cache/3gpp-specs) to new location.

    If the old cache directory exists, copy all files to the new location
    and log a migration message.
    """
    if not _OLD_CACHE_DIR.exists():
        return

    logger.info("Found old cache directory at %s, migrating to %s", _OLD_CACHE_DIR, CACHE_DIR)

    # Copy all spec files to new location
    for spec_dir in _OLD_CACHE_DIR.iterdir():
        if not spec_dir.is_dir():
            continue
        if spec_dir.name == "db":
            continue
        # Copy series directory (e.g., 23_series, 24_series)
        new_series_dir = CACHE_DIR / spec_dir.name
        new_series_dir.mkdir(parents=True, exist_ok=True)
        for release_dir in spec_dir.iterdir():
            if not release_dir.is_dir():
                continue
            new_release_dir = new_series_dir / release_dir.name
            new_release_dir.mkdir(parents=True, exist_ok=True)
            for zip_file in release_dir.glob("*.zip"):
                dest = new_release_dir / zip_file.name
                if not dest.exists():
                    shutil.copy2(zip_file, dest)
                    logger.debug("Migrated %s", zip_file)

    logger.info("Cache migration complete. Old directory: %s, New directory: %s", _OLD_CACHE_DIR, CACHE_DIR)


def get_cached_spec(
    spec_number: str, release: str
) -> CacheEntry | None:
    """Look up a cached spec by spec number and release.

    Returns the most recent version found for the given release,
    or None if not cached.

    Also repairs stale local_path entries on lookup.
    """
    conn = _get_connection()
    try:
        cursor = conn.execute(
            """
            SELECT spec_number, series, release, version_encoded,
                   filename, local_path, downloaded_at, file_size_bytes
            FROM specs
            WHERE spec_number = ? AND release = ?
            ORDER BY downloaded_at DESC
            LIMIT 1
            """,
            (spec_number, release),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        entry = _row_to_entry(row)
        # Repair stale path
        entry = _migrate_entry_to_new_path(entry)
        return entry
    finally:
        conn.close()


def get_cached_spec_by_version(
    spec_number: str, release: str, version_encoded: str
) -> CacheEntry | None:
    """Look up a specific cached spec by all identifiers.

    Also repairs stale local_path entries on lookup.
    """
    conn = _get_connection()
    try:
        cursor = conn.execute(
            """
            SELECT spec_number, series, release, version_encoded,
                   filename, local_path, downloaded_at, file_size_bytes
            FROM specs
            WHERE spec_number = ? AND release = ? AND version_encoded = ?
            """,
            (spec_number, release, version_encoded),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        entry = _row_to_entry(row)
        # Repair stale path
        entry = _migrate_entry_to_new_path(entry)
        return entry
    finally:
        conn.close()


def cache_spec(entry: CacheEntry) -> None:
    """Store a spec entry in the cache database."""
    conn = _get_connection()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO specs
            (spec_number, series, release, version_encoded,
             filename, local_path, downloaded_at, file_size_bytes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry.spec_number,
                entry.series,
                entry.release,
                entry.version_encoded,
                entry.filename,
                entry.local_path,
                entry.downloaded_at,
                entry.file_size_bytes,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    logger.info(
        "Cached spec: %s release=%s version=%s",
        entry.spec_number,
        entry.release,
        entry.version_encoded,
    )


def list_cached_specs(series: str | None = None, release: str | None = None) -> list[SpecInfo]:
    """List all cached specs, optionally filtered by series and/or release."""
    conn = _get_connection()
    try:
        query = "SELECT * FROM specs"
        conditions: list[str] = []
        params: list[Any] = []

        if series is not None:
            conditions.append("series = ?")
            params.append(series)
        if release is not None:
            conditions.append("release = ?")
            params.append(release)

        if conditions:
            query += " WHERE " + " AND ".join(conditions)

        query += " ORDER BY series, release, spec_number, version_encoded"

        cursor = conn.execute(query, params)
        rows = cursor.fetchall()
        return [_row_to_spec_info(row) for row in rows]
    finally:
        conn.close()


def get_cached_versions(spec_number: str) -> list[dict[str, str]]:
    """Get all cached versions for a spec number.

    Returns list of dicts with 'release' and 'version_encoded'.
    """
    conn = _get_connection()
    try:
        cursor = conn.execute(
            """
            SELECT release, version_encoded
            FROM specs
            WHERE spec_number = ?
            ORDER BY release DESC, version_encoded
            """,
            (spec_number,),
        )
        rows = cursor.fetchall()
        return [
            {
                "release": row["release"],
                "version_encoded": row["version_encoded"],
            }
            for row in rows
        ]
    finally:
        conn.close()


def remove_cached_spec(spec_number: str, release: str, version_encoded: str) -> bool:
    """Remove a spec from the cache database. Returns True if removed."""
    conn = _get_connection()
    try:
        cursor = conn.execute(
            """
            DELETE FROM specs
            WHERE spec_number = ? AND release = ? AND version_encoded = ?
            """,
            (spec_number, release, version_encoded),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def get_cache_dir() -> Path:
    """Get the base cache directory path."""
    return CACHE_DIR


def _row_to_entry(row: sqlite3.Row) -> CacheEntry:
    """Convert a database row to a CacheEntry."""
    return CacheEntry(
        spec_number=row["spec_number"],
        series=row["series"],
        release=row["release"],
        version_encoded=row["version_encoded"],
        filename=row["filename"],
        local_path=row["local_path"],
        downloaded_at=row["downloaded_at"],
        file_size_bytes=row["file_size_bytes"],
    )


def _row_to_spec_info(row: sqlite3.Row) -> SpecInfo:
    """Convert a database row to a SpecInfo."""
    return SpecInfo(
        spec_number=row["spec_number"],
        series=row["series"],
        release=row["release"],
        version_encoded=row["version_encoded"],
        filename=row["filename"],
        download_date=row["downloaded_at"],
        file_size_bytes=row["file_size_bytes"],
    )
