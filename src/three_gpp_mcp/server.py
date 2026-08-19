"""MCP server for 3GPP specification lookup and research."""

from __future__ import annotations

import logging
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from mcp.server import Server
from mcp.types import Tool

from .cache import (
    CACHE_DIR,
    get_cache_file_path,
    initialize_cache,
)
from .fetcher import (
    SpecDownloadError,
    SpecNotFoundError,
    _check_url_exists,
    download_and_resolve,
    list_available_in_series,
    resolve_spec,
)
from .models import SERIES_INFO, CacheEntry, get_series
from .parser import (
    _section_tuple,
    parse_docx,
    search_cached_specs,
    search_in_series,
    search_in_spec,
)
from .releases import (
    ALL_RELEASES,
    OPEN_RELEASES,
    get_frozen_releases,
    get_latest_frozen_release,
    get_release_status,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)


def create_server() -> Server:
    """Create and configure the MCP server instance."""
    server = Server("3gpp-specs")

    @server.list_tools()  # type: ignore[no-untyped-call,untyped-decorator]
    async def list_tools() -> list[Tool]:
        return [
            Tool(
                name="get_spec",
                description=(
                    "Get the full text of a 3GPP specification. "
                    "Downloads and caches the spec if not already available. "
                    "If no release is specified, uses the latest frozen release (Release 18)."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "spec_number": {
                            "type": "string",
                            "description": (
                                "The spec number, e.g. '23.501', '38.300', '23.502'"
                            ),
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "The release number, e.g. '18', '17'. "
                                "Defaults to latest frozen release (18) if not specified."
                            ),
                        },
                    },
                    "required": ["spec_number"],
                },
            ),
            Tool(
                name="search_spec",
                description=(
                    "Search within a 3GPP specification for a query. "
                    "Downloads and caches the spec if not already available. "
                    "Supports regex patterns. Returns matching sections with context."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "spec_number": {
                            "type": "string",
                            "description": "The spec number, e.g. '23.501'",
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "The release number. Defaults to latest frozen release (18)."
                            ),
                        },
                        "query": {
                            "type": "string",
                            "description": (
                                "Search query. Supports regex patterns, e.g. '5\\.2\\.1' "
                                "or 'AMF.*registration'"
                            ),
                        },
                        "context_lines": {
                            "type": "integer",
                            "description": (
                                "Number of context lines to include around each match. "
                                "Default: 5"
                            ),
                            "default": 5,
                        },
                    },
                    "required": ["spec_number", "query"],
                },
            ),
            Tool(
                name="search_spec_section",
                description=(
                    "Search within a 3GPP specification and return results organized by section. "
                    "Unlike search_spec which returns raw line matches, this returns matched "
                    "sections with their numbers, titles, and brief excerpts showing the match.\n\n"
                    "Use this to quickly find which sections of a spec are relevant without "
                    "reading through all matches. Combine with get_spec_section to read full content.\n\n"
                    "Examples:\n"
                    "  - Find sections about PDU sessions: spec_number='23.502', query='PDU.*session'\n"
                    "  - Find AMF registration: spec_number='23.502', query='AMF.*register'"
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "spec_number": {
                            "type": "string",
                            "description": "The spec number, e.g. '23.501'",
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "The release number. Defaults to latest frozen release (18)."
                            ),
                        },
                        "query": {
                            "type": "string",
                            "description": (
                                "Search query. Supports regex patterns, e.g. 'PDU.*session'"
                            ),
                        },
                        "max_matches": {
                            "type": "integer",
                            "description": (
                                "Maximum number of matching sections to return. Default: 10"
                            ),
                            "default": 10,
                        },
                    },
                    "required": ["spec_number", "query"],
                },
            ),
            Tool(
                name="search_in_series",
                description=(
                    "Search across all 3GPP specifications in a series for a query.\n\n"
                    "Downloads and searches each spec in the series. Returns compact results "
                    "showing which specs and sections match. Ideal for discovering which specs "
                    "cover a topic before diving into individual specs.\n\n"
                    "Use this when:\n"
                    "  - You want to find all specs in a series that mention a concept\n"
                    "  - You're researching a topic across an entire domain (e.g. core network)\n"
                    "  - You want to discover relevant specs before reading them\n\n"
                    "Common series: '23_series' (Core Network), '28_series' (Management), "
                    "'33_series' (Security), '38_series' (NR Radio)\n\n"
                    "Examples:\n"
                    "  - Find specs about registration: series='23_series', query='registration'\n"
                    "  - Find QoS-related specs: series='23_series', query='QoS'"
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "series": {
                            "type": "string",
                            "description": (
                                "Series to search, e.g. '23_series', '28_series'. "
                                "Use list_series to see all available series."
                            ),
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "Optional release filter. Defaults to latest frozen (18)."
                            ),
                        },
                        "query": {
                            "type": "string",
                            "description": (
                                "Search query. Supports regex patterns."
                            ),
                        },
                        "max_specs": {
                            "type": "integer",
                            "description": (
                                "Maximum number of specs to search/return. Default: 20"
                            ),
                            "default": 20,
                        },
                    },
                    "required": ["series", "query"],
                },
            ),
            Tool(
                name="search_cached_specs",
                description=(
                    "Search across all locally cached 3GPP specifications for a query.\n\n"
                    "Only searches specs that are already downloaded (no network). "
                    "Returns compact results showing which specs and sections match.\n\n"
                    "Use this to quickly find relevant content across your cached specs "
                    "without downloading new ones. Great for research after you've built up "
                    "a cache of relevant specs.\n\n"
                    "Examples:\n"
                    "  - Search all cached: query='PDU session'\n"
                    "  - Search core network only: series='23_series', query='AMF'\n"
                    "  - Search Release 17 only: release='17', query='security'"
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": (
                                "Search query. Supports regex patterns."
                            ),
                        },
                        "series": {
                            "type": "string",
                            "description": (
                                "Optional series filter, e.g. '23_series'"
                            ),
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "Optional release filter, e.g. '17'"
                            ),
                        },
                        "max_specs": {
                            "type": "integer",
                            "description": (
                                "Maximum number of specs to search. Default: 30"
                            ),
                            "default": 30,
                        },
                    },
                    "required": ["query"],
                },
            ),
            Tool(
                name="get_spec_info",
                description=(
                    "Get metadata about a 3GPP specification, including available "
                    "versions and releases. Checks both cache and remote availability."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "spec_number": {
                            "type": "string",
                            "description": "The spec number, e.g. '23.501'",
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "Optional specific release to get info for. "
                                "If not specified, checks the latest frozen release."
                            ),
                        },
                    },
                    "required": ["spec_number"],
                },
            ),
            Tool(
                name="list_available_specs",
                description=(
                    "List all available 3GPP specifications in a series for a given release. "
                    "If no series is specified, lists specs across all series. "
                    "If no release is specified, uses the latest frozen release."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "series": {
                            "type": "string",
                            "description": (
                                "Optional series filter, e.g. '23_series', '38_series'. "
                                "Omit to list all series."
                            ),
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "Optional release number. Defaults to latest frozen (18)."
                            ),
                        },
                    },
                    "required": [],
                },
            ),
            Tool(
                name="get_releases",
                description=(
                    "Get information about 3GPP releases, including frozen and open releases."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {},
                    "required": [],
                },
            ),
            Tool(
                name="get_spec_section",
                description=(
                    "Get a specific section of a 3GPP specification by its number. "
                    "Downloads and caches the spec if not already available."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "spec_number": {
                            "type": "string",
                            "description": "The spec number, e.g. '23.501'",
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "The release number. Defaults to latest frozen release (18)."
                            ),
                        },
                        "section_number": {
                            "type": "string",
                            "description": (
                                "Section number to retrieve, e.g. '5.2.1' or '6.3'"
                            ),
                        },
                    },
                    "required": ["spec_number", "section_number"],
                },
            ),
            Tool(
                name="get_spec_toc",
                description=(
                    "Get the table of contents / section outline of a 3GPP "
                    "specification. Downloads and caches the spec if not already available."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "spec_number": {
                            "type": "string",
                            "description": "The spec number, e.g. '23.501'",
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "The release number. Defaults to latest frozen release (18)."
                            ),
                        },
                    },
                    "required": ["spec_number"],
                },
            ),
            Tool(
                name="get_spec_range",
                description=(
                    "Get a range of sections from a 3GPP specification. "
                    "Downloads and caches the spec if not already available.\n\n"
                    "Use this to read a contiguous block of sections, e.g. sections 4.3.3 to 4.3.5.\n"
                    "For a single section, use get_spec_section instead.\n"
                    "For the full spec, use get_spec.\n\n"
                    "Examples:\n"
                    "  - Read PDU Session Modification procedure: spec_number='23.502', start_section='4.3.3', end_section='4.3.3.3'\n"
                    "  - Read QoS framework: spec_number='23.501', start_section='5.7', end_section='5.7.5'"
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "spec_number": {
                            "type": "string",
                            "description": "The spec number, e.g. '23.501'",
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "The release number. Defaults to latest frozen release (18)."
                            ),
                        },
                        "start_section": {
                            "type": "string",
                            "description": (
                                "Starting section number, e.g. '5.1'"
                            ),
                        },
                        "end_section": {
                            "type": "string",
                            "description": (
                                "Ending section number (inclusive), e.g. '5.5'"
                            ),
                        },
                    },
                    "required": ["spec_number", "start_section", "end_section"],
                },
            ),
            Tool(
                name="get_spec_summary",
                description=(
                    "Get lightweight metadata about a 3GPP specification without downloading it.\n\n"
                    "Returns: spec number, series, release, available versions (from cache and HTTP check),\n"
                    "whether it's cached, and a human-readable description of the spec's series.\n\n"
                    "Use this BEFORE downloading to:\n"
                    "  - Verify a spec exists before investing in a download\n"
                    "  - Find which releases a spec is available in\n"
                    "  - Get a description of what the spec covers\n"
                    "  - Check cache status\n\n"
                    "Examples:\n"
                    "  - Check if 23.502 exists: spec_number='23.502'\n"
                    "  - Check Release 17 version: spec_number='23.501', release='17'"
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "spec_number": {
                            "type": "string",
                            "description": "The spec number, e.g. '23.501'",
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "Optional release to check. If omitted, checks latest frozen release (18)."
                            ),
                        },
                    },
                    "required": ["spec_number"],
                },
            ),
            Tool(
                name="list_series",
                description=(
                    "List all known 3GPP specification series with descriptions.\n\n"
                    "Returns series name, short name, and description for each series.\n"
                    "This helps agents discover which specs exist and what they cover.\n\n"
                    "Use this when:\n"
                    "  - You need to find specs in a particular domain (e.g. core network, security, NR)\n"
                    "  - You're unsure which series a spec number belongs to\n"
                    "  - You want to browse available spec families\n\n"
                    "Common series:\n"
                    "  - 23_series: Core Network / 5GS architecture and procedures\n"
                    "  - 28_series: Management & Provisioning (OAM, charging, KPIs)\n"
                    "  - 33_series: Security (authentication, key management)\n"
                    "  - 38_series: NR / 5G Radio (physical layers, channels)\n"
                    "  - 29_series: Core Network interfaces (Diameter, GTP)\n"
                    "  - 24_series: NAS protocols (5G NAS, IMS)\n\n"
                    "After identifying a series, use list_available_specs with the series filter."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {},
                    "required": [],
                },
            ),
            Tool(
                name="get_spec_diagrams",
                description=(
                    "Extract figures (diagrams, sequence diagrams, architecture diagrams) from a 3GPP specification.\n\n"
                    "Downloads and parses the spec docx, extracting all figure captions and their\n"
                    "associated reference numbers. This helps agents understand architecture and\n"
                    "procedural flow diagrams referenced in 3GPP specs.\n\n"
                    "Returns: list of figures with reference number, caption text, and page number.\n\n"
                    "Use this to:\n"
                    "  - Find sequence diagrams for procedures (e.g. PDU Session Establishment)\n"
                    "  - Locate architecture diagrams\n"
                    "  - Identify figure numbers referenced in text\n\n"
                    "Examples:\n"
                    "  - Find all figures in 23.502: spec_number='23.502'\n"
                    "  - Find figures in Release 17: spec_number='23.502', release='17'"
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "spec_number": {
                            "type": "string",
                            "description": "The spec number, e.g. '23.501'",
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "The release number. Defaults to latest frozen release (18)."
                            ),
                        },
                    },
                    "required": ["spec_number"],
                },
            ),
            Tool(
                name="get_related_specs",
                description=(
                    "Find 3GPP specs that are cross-referenced within a given spec.\n\n"
                    "Downloads and searches the spec for references to other 3GPP specs\n"
                    "(e.g. '[23.501]', 'TS 28.501', 'clause 5.2.3 of 23.502').\n\n"
                    "Returns: list of referenced spec numbers with reference count and context.\n\n"
                    "Use this to:\n"
                    "  - Discover related specs when researching a topic\n"
                    "  - Build a knowledge graph of spec dependencies\n"
                    "  - Find which specs reference a particular procedure\n\n"
                    "Examples:\n"
                    "  - Find cross-refs in PDU Session procedures: spec_number='23.502', query='TS [0-9]+'\n"
                    "  - Find all references to 23.501: spec_number='23.502', query='23\\.501'"
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "spec_number": {
                            "type": "string",
                            "description": "The spec number, e.g. '23.502'",
                        },
                        "release": {
                            "type": "string",
                            "description": (
                                "The release number. Defaults to latest frozen release (18)."
                            ),
                        },
                        "query": {
                            "type": "string",
                            "description": (
                                "Regex pattern to find spec references. Default pattern finds 3GPP spec numbers."
                            ),
                        },
                    },
                    "required": ["spec_number"],
                },
            ),
            Tool(
                name="semantic_search_specs",
                description=(
                    "Perform a semantic search across all 3GPP specifications. "
                    "Finds relevant sections based on meaning rather than exact keyword matches.\n\n"
                    "Use this when you have a general question or concept and aren't sure which spec or section contains the answer."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "The semantic search query (e.g., 'How is a PDU session established?')",
                        },
                        "series": {
                            "type": "string",
                            "description": "Optional series filter, e.g., '23_series'",
                        },
                        "release": {
                            "type": "string",
                            "description": "Optional release filter, e.g., '18'",
                        },
                        "limit": {
                            "type": "integer",
                            "description": "Maximum number of results to return. Default: 10",
                            "default": 10,
                        },
                    },
                    "required": ["query"],
                },
            ),
        ]

    @server.call_tool()  # type: ignore[untyped-decorator]
    async def call_tool(name: str, arguments: dict[str, Any] | None) -> list[Any]:
        if arguments is None:
            arguments = {}

        match name:
            case "get_spec":
                return await _handle_get_spec(arguments)
            case "search_spec":
                return await _handle_search_spec(arguments)
            case "search_spec_section":
                return await _handle_search_spec_section(arguments)
            case "search_in_series":
                return await _handle_search_in_series(arguments)
            case "search_cached_specs" | "semantic_search_specs":
                return await _handle_semantic_search(arguments)
                return await _handle_search_cached_specs(arguments)
            case "semantic_search_specs":
                return await _handle_semantic_search(arguments)
            case "get_spec_info":
                return await _handle_get_spec_info(arguments)
            case "list_available_specs":
                return await _handle_list_available_specs(arguments)
            case "get_releases":
                return await _handle_get_releases(arguments)
            case "get_spec_section":
                return await _handle_get_spec_section(arguments)
            case "get_spec_toc":
                return await _handle_get_spec_toc(arguments)
            case "get_spec_range":
                return await _handle_get_spec_range(arguments)
            case "get_spec_summary":
                return await _handle_get_spec_summary(arguments)
            case "list_series":
                return await _handle_list_series(arguments)
            case "get_spec_diagrams":
                return await _handle_get_spec_diagrams(arguments)
            case "get_related_specs":
                return await _handle_get_related_specs(arguments)
            case _:
                available = (
                    "get_spec, search_spec, search_spec_section, search_in_series, "
                    "search_cached_specs, get_spec_info, list_available_specs, "
                    "get_releases, get_spec_section, get_spec_toc, "
                    "get_spec_range, get_spec_summary, list_series, get_spec_diagrams, "
                    "get_related_specs"
                )
                raise ValueError(f"Unknown tool: {name}. Available: {available}")

    return server


def _get_zip_path(cache_entry: CacheEntry) -> Path:
    """Get the zip file path for a cache entry using deterministic path.

    Uses get_cache_file_path() instead of cached local_path to avoid
    stale entries that point to temp directories.

    Args:
        cache_entry: The cache entry

    Returns:
        Path to the zip file
    """
    return get_cache_file_path(
        cache_entry.spec_number, cache_entry.release, cache_entry.version_encoded
    )


async def _handle_get_spec(arguments: dict[str, Any]) -> list[Any]:
    """Handle the get_spec tool call."""
    spec_number: str = arguments["spec_number"]
    release: str | None = arguments.get("release")

    try:
        cache_entry = download_and_resolve(spec_number, release)
        zip_path = _get_zip_path(cache_entry)

        with tempfile.TemporaryDirectory() as tmpdir:
            extract_dir = Path(tmpdir) / "spec"
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)

            docx_files = list(extract_dir.glob("*.docx"))
            if not docx_files:
                docx_files = list(extract_dir.glob("*.dotx"))
            if not docx_files:
                return [{
                    "type": "text",
                    "text": f"Error: No .docx file found in {cache_entry.local_path}",
                }]

            docx_path = docx_files[0]

            from .parser import parse_docx
            parsed = parse_docx(str(docx_path))

            text = parsed["text"]
            sections = parsed.get("sections", [])

            # Automatic indexing
            try:
                from .vector_store import get_vector_store
                get_vector_store().index_spec(spec_number, cache_entry.release, sections)
            except Exception as e:
                logger.error("Failed to index spec %s: %s", spec_number, e)

            result = {
                "spec_number": spec_number,
                "release": cache_entry.release,
                "version": cache_entry.version_encoded,
                "filename": cache_entry.filename,
                "cached": True,
                "total_sections": len(sections),
                "text": text,
            }

            max_text_len = 100_000
            if len(result["text"]) > max_text_len:
                result["text"] = (
                    result["text"][:max_text_len]
                    + f"\n\n... [truncated, total size exceeds {max_text_len} chars]"
                )
                result["truncated"] = True

            return [{"type": "text", "text": str(result)}]

    except SpecNotFoundError as e:
        return _error_spec_not_found(e)
    except SpecDownloadError as e:
        return _error_download_failed(e)
    except Exception as e:
        logger.exception("Error in get_spec")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


async def _handle_search_spec(arguments: dict[str, Any]) -> list[Any]:
    """Handle the search_spec tool call."""
    spec_number: str = arguments["spec_number"]
    query: str = arguments["query"]
    release: str | None = arguments.get("release")
    context_lines: int = arguments.get("context_lines", 5)

    try:
        cache_entry = download_and_resolve(spec_number, release)
        zip_path = _get_zip_path(cache_entry)

        with tempfile.TemporaryDirectory() as tmpdir:
            extract_dir = Path(tmpdir) / "spec"
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)

            docx_files = list(extract_dir.glob("*.docx"))
            if not docx_files:
                docx_files = list(extract_dir.glob("*.dotx"))
            if not docx_files:
                return [{
                    "type": "text",
                    "text": f"Error: No .docx file found in {zip_path}",
                }]

            docx_path = docx_files[0]

            matches = search_in_spec(str(docx_path), query, context_lines)

            result: dict[str, Any] = {
                "spec_number": spec_number,
                "release": cache_entry.release,
                "version": cache_entry.version_encoded,
                "query": query,
                "total_matches": len(matches),
                "matches": matches,
            }

            max_matches = 50
            if len(result["matches"]) > max_matches:
                result["matches"] = result["matches"][:max_matches]
                result["truncated"] = True
                result["total_shown"] = max_matches

            return [{"type": "text", "text": str(result)}]

    except SpecNotFoundError as e:
        return _error_spec_not_found(e)
    except SpecDownloadError as e:
        return _error_download_failed(e)
    except Exception as e:
        logger.exception("Error in search_spec")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


async def _handle_search_spec_section(arguments: dict[str, Any]) -> list[Any]:
    """Handle the search_spec_section tool call."""
    spec_number: str = arguments["spec_number"]
    query: str = arguments["query"]
    release: str | None = arguments.get("release")
    max_matches: int = arguments.get("max_matches", 10)

    try:
        cache_entry = download_and_resolve(spec_number, release)
        zip_path = _get_zip_path(cache_entry)

        with tempfile.TemporaryDirectory() as tmpdir:
            extract_dir = Path(tmpdir) / "spec"
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)

            docx_files = list(extract_dir.glob("*.docx"))
            if not docx_files:
                docx_files = list(extract_dir.glob("*.dotx"))
            if not docx_files:
                return [{
                    "type": "text",
                    "text": f"Error: No .docx file found in {zip_path}",
                }]

            docx_path = docx_files[0]
            from .parser import (
                _compile_query,
                _search_sections_by_match,
                parse_docx,
            )

            parsed = parse_docx(str(docx_path))
            sections = parsed.get("sections", [])
            # Automatic indexing
            try:
                from .vector_store import get_vector_store
                get_vector_store().index_spec(spec_number, cache_entry.release, sections)
            except Exception as e:
                logger.error("Failed to index spec %s: %s", spec_number, e)

            pattern = _compile_query(query)

            matched = _search_sections_by_match(sections, pattern, max_matches)

            result = {
                "spec_number": spec_number,
                "release": cache_entry.release,
                "version": cache_entry.version_encoded,
                "query": query,
                "max_matches": max_matches,
                "total_matching_sections": len(matched),
                "matching_sections": matched,
            }

            return [{"type": "text", "text": str(result)}]

    except SpecNotFoundError as e:
        return _error_spec_not_found(e)
    except SpecDownloadError as e:
        return _error_download_failed(e)
    except Exception as e:
        logger.exception("Error in search_spec_section")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


async def _handle_search_in_series(arguments: dict[str, Any]) -> list[Any]:
    """Handle the search_in_series tool call."""
    series: str = arguments["series"]
    query: str = arguments["query"]
    release: str | None = arguments.get("release")
    max_specs: int = arguments.get("max_specs", 20)

    try:
        result = search_in_series(
            series=series,
            query=query,
            release=release,
            max_matches_per_spec=3,
            max_specs=max_specs,
        )

        return [{"type": "text", "text": str(result)}]

    except Exception as e:
        logger.exception("Error in search_in_series")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


async def _handle_search_cached_specs(arguments: dict[str, Any]) -> list[Any]:
    """Handle the search_cached_specs tool call."""
    query: str = arguments["query"]
    series: str | None = arguments.get("series")
    release: str | None = arguments.get("release")
    max_specs: int = arguments.get("max_specs", 30)

    try:
        result = search_cached_specs(
            query=query,
            series=series,
            release=release,
            max_matches_per_spec=3,
            max_specs=max_specs,
        )

        return [{"type": "text", "text": str(result)}]

    except Exception as e:
        logger.exception("Error in search_cached_specs")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


async def _handle_get_spec_info(arguments: dict[str, Any]) -> list[Any]:
    """Handle the get_spec_info tool call."""
    spec_number: str = arguments["spec_number"]
    release: str | None = arguments.get("release")

    try:
        resolved_number, resolved_release, version = resolve_spec(spec_number, release)

        info = {
            "spec_number": resolved_number,
            "series": get_series(resolved_number),
            "release": resolved_release,
            "version_encoded": version.encoded,
            "filename": version.filename,
        }

        return [{"type": "text", "text": str(info)}]

    except SpecNotFoundError as e:
        return _error_spec_not_found(e)
    except Exception as e:
        logger.exception("Error in get_spec_info")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


async def _handle_list_available_specs(arguments: dict[str, Any]) -> list[Any]:
    """Handle the list_available_specs tool call."""
    series: str | None = arguments.get("series")
    release: str | None = arguments.get("release")

    if release is None:
        release = get_latest_frozen_release()

    if series is None:
        # List specs across all series
        from .models import SERIES_INFO
        all_specs: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for series_key in SERIES_INFO:
            try:
                specs = list_available_in_series(series_key, release)
                for spec in specs:
                    key = (spec["spec_number"], release)
                    if key not in seen:
                        seen.add(key)
                        all_specs.append({
                            "spec_number": spec["spec_number"],
                            "series": series_key,
                            "version": spec["version_encoded"],
                        })
            except Exception:
                continue
        all_specs.sort(key=lambda s: (s["series"], s["spec_number"]))
        result = {
            "release": release,
            "series_filter": series,
            "total_specs": len(all_specs),
            "specs": all_specs,
        }
    else:
        try:
            specs = list_available_in_series(series, release)
        except Exception:
            specs = []

        result = {
            "release": release,
            "series_filter": series,
            "total_specs": len(specs),
            "specs": [
                {
                    "spec_number": spec["spec_number"],
                    "series": series,
                    "version": spec["version_encoded"],
                }
                for spec in specs
            ],
        }

    return [{"type": "text", "text": str(result)}]


async def _handle_get_releases(arguments: dict[str, Any]) -> list[Any]:
    """Handle the get_releases tool call."""
    result = {
        "latest_frozen": get_latest_frozen_release(),
        "frozen_releases": get_frozen_releases(),
        "open_releases": OPEN_RELEASES,
    }

    return [{"type": "text", "text": str(result)}]


async def _handle_get_spec_section(arguments: dict[str, Any]) -> list[Any]:
    """Handle the get_spec_section tool call."""
    spec_number: str = arguments["spec_number"]
    section_number: str = arguments["section_number"]
    release: str | None = arguments.get("release")

    try:
        cache_entry = download_and_resolve(spec_number, release)
        zip_path = _get_zip_path(cache_entry)

        with tempfile.TemporaryDirectory() as tmpdir:
            extract_dir = Path(tmpdir) / "spec"
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)

            docx_files = list(extract_dir.glob("*.docx"))
            if not docx_files:
                docx_files = list(extract_dir.glob("*.dotx"))
            if not docx_files:
                return [{
                    "type": "text",
                    "text": f"Error: No .docx file found in {zip_path}",
                }]

            docx_path = docx_files[0]

            from .parser import get_section_by_number
            result = get_section_by_number(str(docx_path), section_number)

            result["spec_number"] = spec_number
            result["release"] = cache_entry.release
            result["version"] = cache_entry.version_encoded

            return [{"type": "text", "text": str(result)}]

    except SpecNotFoundError as e:
        return _error_spec_not_found(e)
    except SpecDownloadError as e:
        return _error_download_failed(e)
    except Exception as e:
        logger.exception("Error in get_spec_section")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


async def _handle_get_spec_toc(arguments: dict[str, Any]) -> list[Any]:
    """Handle the get_spec_toc tool call."""
    spec_number: str = arguments["spec_number"]
    release: str | None = arguments.get("release")

    try:
        cache_entry = download_and_resolve(spec_number, release)
        zip_path = _get_zip_path(cache_entry)

        with tempfile.TemporaryDirectory() as tmpdir:
            extract_dir = Path(tmpdir) / "spec"
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)

            docx_files = list(extract_dir.glob("*.docx"))
            if not docx_files:
                docx_files = list(extract_dir.glob("*.dotx"))
            if not docx_files:
                return [{
                    "type": "text",
                    "text": f"Error: No .docx file found in {zip_path}",
                }]

            docx_path = docx_files[0]

            from .parser import get_spec_toc
            result = get_spec_toc(str(docx_path))

            result["spec_number"] = spec_number
            result["release"] = cache_entry.release
            result["version"] = cache_entry.version_encoded

            return [{"type": "text", "text": str(result)}]

    except SpecNotFoundError as e:
        return _error_spec_not_found(e)
    except SpecDownloadError as e:
        return _error_download_failed(e)
    except Exception as e:
        logger.exception("Error in get_spec_toc")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


async def _handle_get_spec_range(arguments: dict[str, Any]) -> list[Any]:
    """Handle the get_spec_range tool call."""
    spec_number: str = arguments["spec_number"]
    start_section: str = arguments["start_section"]
    end_section: str = arguments["end_section"]
    release: str | None = arguments.get("release")

    try:
        cache_entry = download_and_resolve(spec_number, release)
        zip_path = _get_zip_path(cache_entry)

        with tempfile.TemporaryDirectory() as tmpdir:
            extract_dir = Path(tmpdir) / "spec"
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)

            docx_files = list(extract_dir.glob("*.docx"))
            if not docx_files:
                docx_files = list(extract_dir.glob("*.dotx"))
            if not docx_files:
                return [{
                    "type": "text",
                    "text": f"Error: No .docx file found in {zip_path}",
                }]

            docx_path = docx_files[0]

            from .parser import get_section_range
            result = get_section_range(str(docx_path), start_section, end_section)

            result["spec_number"] = spec_number
            result["release"] = cache_entry.release
            result["version"] = cache_entry.version_encoded

            return [{"type": "text", "text": str(result)}]

    except SpecNotFoundError as e:
        return _error_spec_not_found(e)
    except SpecDownloadError as e:
        return _error_download_failed(e)
    except Exception as e:
        logger.exception("Error in get_spec_range")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


# ---------------------------------------------------------------------------
# New tool handlers
# ---------------------------------------------------------------------------

async def _handle_get_spec_summary(arguments: dict[str, Any]) -> list[Any]:
    """Handle the get_spec_summary tool call."""
    spec_number: str = arguments["spec_number"]
    release: str | None = arguments.get("release")

    try:
        resolved_number, resolved_release, version = resolve_spec(spec_number, release)
        series = get_series(resolved_number)
        series_desc = SERIES_INFO.get(series, {})

        # Check remote availability
        url = version.build_url(resolved_release, series)
        remote_exists = _check_url_exists(url)

        # Check all releases for this spec
        all_releases_info = []
        for rel in ALL_RELEASES:
            try:
                rel_number, rel_release, rel_version = resolve_spec(spec_number, rel)
                all_releases_info.append({
                    "release": rel_release,
                    "version": rel_version.encoded,
                    "status": get_release_status(rel_release),
                })
            except SpecNotFoundError:
                all_releases_info.append({
                    "release": rel,
                    "status": get_release_status(rel),
                    "available": "false",
                })

        summary = {
            "spec_number": resolved_number,
            "series": series,
            "series_name": series_desc.get("name", "Unknown"),
            "series_description": series_desc.get("description", ""),
            "release": resolved_release,
            "version_encoded": version.encoded,
            "filename": version.filename,
            "remote_available": remote_exists,
            "url_checked": url,
            "available_releases": all_releases_info,
        }

        return [{"type": "text", "text": str(summary)}]

    except SpecNotFoundError as e:
        return _error_spec_not_found(e)
    except Exception as e:
        logger.exception("Error in get_spec_summary")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


async def _handle_list_series(arguments: dict[str, Any]) -> list[Any]:
    """Handle the list_series tool call."""
    series_list = []
    for series_key, info in sorted(SERIES_INFO.items()):
        series_list.append({
            "series": series_key,
            "name": info["name"],
            "description": info["description"],
        })

    result = {
        "total_series": len(series_list),
        "series": series_list,
    }

    return [{"type": "text", "text": str(result)}]


async def _handle_get_spec_diagrams(arguments: dict[str, Any]) -> list[Any]:
    """Handle the get_spec_diagrams tool call."""
    spec_number: str = arguments["spec_number"]
    release: str | None = arguments.get("release")

    try:
        cache_entry = download_and_resolve(spec_number, release)
        zip_path = _get_zip_path(cache_entry)

        with tempfile.TemporaryDirectory() as tmpdir:
            extract_dir = Path(tmpdir) / "spec"
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)

            docx_files = list(extract_dir.glob("*.docx"))
            if not docx_files:
                docx_files = list(extract_dir.glob("*.dotx"))
            if not docx_files:
                return [{
                    "type": "text",
                    "text": f"Error: No .docx file found in {zip_path}",
                }]

            docx_path = docx_files[0]
            figures = _extract_figures_from_docx(str(docx_path))

            result = {
                "spec_number": spec_number,
                "release": cache_entry.release,
                "version": cache_entry.version_encoded,
                "total_figures": len(figures),
                "figures": figures,
            }

            return [{"type": "text", "text": str(result)}]

    except SpecNotFoundError as e:
        return _error_spec_not_found(e)
    except SpecDownloadError as e:
        return _error_download_failed(e)
    except Exception as e:
        logger.exception("Error in get_spec_diagrams")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


async def _handle_get_related_specs(arguments: dict[str, Any]) -> list[Any]:
    """Handle the get_related_specs tool call."""
    spec_number: str = arguments["spec_number"]
    release: str | None = arguments.get("release")
    query: str | None = arguments.get("query")

    if query is None:
        query = r"(?:TS\s*)?(\d{2}\.\d{3})"

    try:
        cache_entry = download_and_resolve(spec_number, release)
        zip_path = _get_zip_path(cache_entry)

        with tempfile.TemporaryDirectory() as tmpdir:
            extract_dir = Path(tmpdir) / "spec"
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)

            docx_files = list(extract_dir.glob("*.docx"))
            if not docx_files:
                docx_files = list(extract_dir.glob("*.dotx"))
            if not docx_files:
                return [{
                    "type": "text",
                    "text": f"Error: No .docx file found in {zip_path}",
                }]

            docx_path = docx_files[0]
            related = _find_related_specs(str(docx_path), query)

            result = {
                "spec_number": spec_number,
                "release": cache_entry.release,
                "version": cache_entry.version_encoded,
                "query": query,
                "total_related": len(related),
                "related_specs": related,
            }

            return [{"type": "text", "text": str(result)}]

    except SpecNotFoundError as e:
        return _error_spec_not_found(e)
    except SpecDownloadError as e:
        return _error_download_failed(e)
    except Exception as e:
        logger.exception("Error in get_related_specs")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]


# ---------------------------------------------------------------------------
# Error helpers
# ---------------------------------------------------------------------------


async def _handle_semantic_search(arguments: dict[str, Any]) -> list[Any]:
    """Handle the semantic_search_specs tool call."""
    query: str = arguments["query"]
    series: str | None = arguments.get("series")
    release: str | None = arguments.get("release")
    limit: int = arguments.get("limit", 10)

    try:
        from .vector_store import get_vector_store
        results = get_vector_store().search(query, series=series, release=release, limit=limit)
        return [{"type": "text", "text": str(results)}]
    except Exception as e:
        logger.exception("Error in semantic_search_specs")
        return [{"type": "text", "text": f"Error: {type(e).__name__}: {e}"}]

def _error_spec_not_found(e: SpecNotFoundError) -> list[Any]:
    """Format a SpecNotFoundError with actionable guidance."""
    releases_tried = e.releases_tried
    spec = e.spec_number
    suggestions = []

    # Suggest checking available specs
    suggestions.append(
        f"Tip: Use list_available_specs to see what specs exist. "
        f"Tried releases: {releases_tried}"
    )

    # Suggest trying specific releases
    if "18" in releases_tried and len(releases_tried) > 1:
        suggestions.append(
            f"Try an earlier release: {', '.join(r for r in releases_tried if r != '18')[:1]}"
        )

    return [{
        "type": "text",
        "text": (
            f"Spec not found: {spec}. "
            f"Tried releases: {releases_tried}. "
            + " ".join(suggestions)
        ),
    }]


def _error_download_failed(e: SpecDownloadError) -> list[Any]:
    """Format a SpecDownloadError with actionable guidance."""
    url = e.url
    reason = e.reason or "unknown error"
    suggestions = [
        f"URL checked: {url}",
        f"Reason: {reason}",
        "Tip: Check network connectivity or try a different release.",
    ]

    return [{
        "type": "text",
        "text": f"Download failed: {'; '.join(suggestions)}",
    }]


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

def _human_readable_size(size: int) -> str:
    """Convert bytes to human-readable size string."""
    size_f = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if size_f < 1024:
            return f"{size_f:.1f} {unit}"
        size_f /= 1024
    return f"{size_f:.1f} TB"


# ---------------------------------------------------------------------------
# Parser helpers (figure extraction, related specs)
# ---------------------------------------------------------------------------

def _extract_figures_from_docx(docx_path: str) -> list[dict[str, Any]]:
    """Extract figure captions from a .docx file using python-docx."""
    try:
        from docx import Document
    except ImportError:
        return [{"error": "python-docx not available", "figures": []}]

    doc = Document(str(docx_path))
    figures: list[dict[str, Any]] = []

    # Pattern for figure captions: "Figure X.X.X - ..." or "Fig. X.X.X"
    figure_pattern = re.compile(
        r"(?:Figure|Fig\.?)\s+(\d+\.\d+(?:\.\d+)?)\s*[:-]\s*(.+)",
        re.IGNORECASE,
    )

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue

        match = figure_pattern.search(text)
        if match:
            fig_num = match.group(1)
            fig_caption = match.group(2).strip()
            figures.append({
                "number": fig_num,
                "caption": fig_caption,
            })

    # Also check for table captions as they often contain diagrams
    table_pattern = re.compile(
        r"(?:Table|Tab\.?)\s+(\d+\.\d+(?:\.\d+)?)\s*[:-]\s*(.+)",
        re.IGNORECASE,
    )

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue

        match = table_pattern.search(text)
        if match:
            tbl_num = match.group(1)
            tbl_caption = match.group(2).strip()
            figures.append({
                "type": "table",
                "number": tbl_num,
                "caption": tbl_caption,
            })

    # Sort by number
    figures.sort(key=lambda f: _section_tuple(f.get("number", "0")) or (0,))

    return figures


def _find_related_specs(
    docx_path: str,
    query: str,
    max_matches: int = 100,
) -> list[dict[str, Any]]:
    """Find cross-referenced 3GPP specs within a document."""
    parsed = parse_docx(docx_path)
    full_text = parsed["text"]

    try:
        pattern = re.compile(query, re.MULTILINE | re.IGNORECASE)
    except re.error:
        pattern = re.compile(re.escape(query), re.MULTILINE | re.IGNORECASE)

    lines = full_text.split("\n")
    spec_refs: dict[str, dict[str, Any]] = {}

    for i, line in enumerate(lines):
        for match in pattern.finditer(line):
            ref = match.group(1) if match.lastindex else match.group(0)
            # Normalize: ensure it looks like a spec number
            if re.match(r"\d{2}\.\d{3}", ref):
                if ref not in spec_refs:
                    spec_refs[ref] = {
                        "spec_number": ref,
                        "count": 0,
                        "contexts": [],
                    }
                spec_refs[ref]["count"] += 1
                if len(spec_refs[ref]["contexts"]) < 3:
                    start = max(0, i - 1)
                    end = min(len(lines), i + 2)
                    spec_refs[ref]["contexts"].append({
                        "line_number": i + 1,
                        "context": "\n".join(lines[start:end]).strip(),
                    })

    # Sort by frequency
    related = sorted(
        spec_refs.values(),
        key=lambda x: x["count"],
        reverse=True,
    )[:max_matches]

    return related


def main() -> None:
    """Main entry point for the MCP server."""
    initialize_cache()

    logger.info("3GPP MCP Server starting...")
    logger.info("Cache directory: %s", CACHE_DIR)

    from mcp.server.stdio import stdio_server

    async def run() -> None:
        async with stdio_server() as (read_stream, write_stream):
            server = create_server()
            await server.run(
                read_stream,
                write_stream,
                server.create_initialization_options(),
            )

    import asyncio
    asyncio.run(run())


if __name__ == "__main__":
    main()
