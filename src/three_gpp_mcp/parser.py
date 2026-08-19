"""Document parsing for 3GPP spec .docx files."""

from __future__ import annotations

import logging
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def parse_docx(pdocx_path: str) -> dict[str, Any]:
    """Parse a .docx file and extract structured text.

    Tries pandoc first for best structured output, falls back to python-docx.

    Args:
        pdocx_path: Path to the .docx file

    Returns:
        Dict with 'text' (full text), 'sections' (list of section dicts),
        and 'metadata' dict.
    """
    pdocx = Path(pdocx_path)
    if not pdocx.exists():
        raise FileNotFoundError(f"Docx file not found: {pdocx_path}")

    # Try pandoc first
    if _has_pandoc():
        try:
            return _parse_with_pandoc(pdocx)
        except Exception as e:
            logger.warning("Pandoc parsing failed: %s. Falling back to python-docx.", e)

    # Fall back to python-docx
    return _parse_with_python_docx(pdocx)


def _has_pandoc() -> bool:
    """Check if pandoc is available on the system."""
    try:
        subprocess.run(
            ["pandoc", "--version"],
            capture_output=True,
            check=True,
        )
        return True
    except (FileNotFoundError, subprocess.CalledProcessError):
        return False


def _parse_with_pandoc(pdocx: Path) -> dict[str, Any]:
    """Parse a .docx file using pandoc.

    Pandoc preserves paragraph styles which helps identify sections.
    """
    # Use pandoc with markdown output to preserve structure
    result = subprocess.run(
        ["pandoc", str(pdocx), "-t", "markdown", "--wrap=none"],
        capture_output=True,
        text=True,
        timeout=120,
    )

    if result.returncode != 0:
        raise RuntimeError(f"pandoc failed: {result.stderr}")

    full_text = result.stdout
    sections = _extract_sections_from_markdown(full_text)

    return {
        "text": full_text,
        "sections": sections,
        "metadata": {"parser": "pandoc"},
    }


def _parse_with_python_docx(pdocx: Path) -> dict[str, Any]:
    """Parse a .docx file using python-docx library."""
    try:
        from docx import Document
    except ImportError as e:
        raise ImportError(
            "python-docx is required for parsing. Install with: pip install python-docx"
        ) from e

    doc = Document(str(pdocx))

    # Build structured content from paragraphs
    paragraphs = []
    current_section: dict[str, Any] | None = None
    sections: list[dict[str, Any]] = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue

        # Try to detect section headings
        style_name = para.style.name if para.style else None
        heading_level = _get_heading_level(style_name)
        section_match = _match_section_number(text)

        if heading_level is not None or section_match:
            # Save previous section
            if current_section is not None:
                sections.append(current_section)

            if section_match:
                section_num = section_match.group(1)
                section_title = section_match.group(2).strip()
            else:
                section_num = None
                section_title = text

            current_section = {
                "number": section_num,
                "title": section_title,
                "level": heading_level,
                "content": [text],
            }
        elif current_section is not None:
            current_section["content"].append(text)
        else:
            paragraphs.append(text)

    # Save last section
    if current_section is not None:
        sections.append(current_section)

    full_text = "\n\n".join(paragraphs)
    if sections:
        full_text += "\n\n---\n\n"
        for section in sections:
            section_text = "\n".join(section["content"])
            if section["number"]:
                full_text += f"## {section['number']} {section['title']}\n\n{section_text}\n"
            else:
                full_text += f"## {section['title']}\n\n{section_text}\n"

    return {
        "text": full_text,
        "sections": sections,
        "metadata": {"parser": "python-docx", "total_paragraphs": len(doc.paragraphs)},
    }


def _get_heading_level(style_name: str | None) -> int | None:
    """Extract heading level from a paragraph style name.

    Returns the heading level (1-9) or None if not a heading.
    """
    if style_name is None:
        return None

    style_lower = style_name.lower()

    # Check for "heading X" pattern
    for i in range(9, 0, -1):
        if f"heading {i}" in style_lower:
            return i

    return None


def _match_section_number(text: str) -> re.Match[str] | None:
    """Try to match a section number at the start of text.

    Matches patterns like:
    - "5.2.1 Some title"
    - "5.2.1.1 Subsection"
    - "6.3.2.1 Deeply nested"
    """
    pattern = r"^(\d+(?:\.\d+)+)\s+(.+)"
    match = re.match(pattern, text)
    return match


def _extract_sections_from_markdown(text: str) -> list[dict[str, Any]]:
    """Extract sections from pandoc markdown output.

    Looks for level-2 and level-3 headings (##, ###) as section markers.
    """
    sections: list[dict[str, Any]] = []
    lines = text.split("\n")
    current_section: dict[str, Any] | None = None

    for line in lines:
        # Match ## or ### headings
        heading_match = re.match(r"^(#{2,3})\s+(.+)$", line)
        if heading_match:
            # Save previous section
            if current_section is not None:
                sections.append(current_section)

            level = len(heading_match.group(1))
            title = heading_match.group(2).strip()

            # Try to extract section number from title
            section_match = re.match(r"(\d+(?:\.\d+)*)\s+(.+)", title)
            if section_match:
                section_num = section_match.group(1)
                section_title = section_match.group(2)
            else:
                section_num = None
                section_title = title

            current_section = {
                "number": section_num,
                "title": section_title,
                "level": level,
                "content": [],
            }
        elif current_section is not None:
            current_section["content"].append(line)

    # Save last section
    if current_section is not None:
        sections.append(current_section)

    return sections


def search_in_spec(
    docx_path: str,
    query: str,
    context_lines: int = 5,
) -> list[dict[str, Any]]:
    """Search for a query within a spec's extracted text.

    Args:
        docx_path: Path to the .docx file
        query: Search query (supports regex)
        context_lines: Number of context lines to include around matches

    Returns:
        List of match dicts with 'section', 'content', 'line_number'
    """
    docx = Path(docx_path)
    if not docx.exists():
        raise FileNotFoundError(f"Docx file not found: {docx_path}")

    parsed = parse_docx(str(docx))
    full_text = parsed["text"]

    try:
        pattern = re.compile(query, re.MULTILINE | re.IGNORECASE)
    except re.error:
        # Fall back to literal search
        pattern = re.compile(re.escape(query), re.MULTILINE | re.IGNORECASE)

    matches: list[dict[str, Any]] = []
    lines = full_text.split("\n")

    for i, line in enumerate(lines):
        if pattern.search(line):
            # Get context
            start = max(0, i - context_lines)
            end = min(len(lines), i + context_lines + 1)
            context = "\n".join(lines[start:end])

            matches.append({
                "line_number": i + 1,
                "matched_line": line.strip(),
                "context": context,
            })

    return matches


def _section_tuple(section_num: str | None) -> tuple[int, ...] | None:
    """Convert a section number string to a tuple of ints for comparison.

    Args:
        section_num: e.g. "5.2.1" or None

    Returns:
        Tuple of ints like (5, 2, 1) or None
    """
    if section_num is None:
        return None
    try:
        return tuple(int(x) for x in section_num.split("."))
    except ValueError:
        return None


def _sections_in_range(
    sections: list[dict[str, Any]],
    start_num: str,
    end_num: str,
) -> list[dict[str, Any]]:
    """Return sections whose numbers fall within [start_num, end_num].

    Handles hierarchical section numbers. A section is included if its
    number is >= start and < end (end is exclusive) or == end.

    Args:
        sections: List of section dicts from parse_docx
        start_num: Start section number, e.g. "5.1"
        end_num: End section number, e.g. "5.5"

    Returns:
        List of section dicts within the range
    """
    start = _section_tuple(start_num)
    end = _section_tuple(end_num)

    if start is None or end is None:
        return []

    # Compute end_exclusive: increment the last component of end
    end_exclusive_list = list(end)
    end_exclusive_list[-1] += 1
    end_exclusive: tuple[int, ...] = tuple(end_exclusive_list)

    result: list[dict[str, Any]] = []
    for section in sections:
        sec_num = _section_tuple(section.get("number"))
        if sec_num is None:
            continue
        if start <= sec_num < end_exclusive:
            result.append(section)

    return result


def _get_section_content(
    sections: list[dict[str, Any]],
    section_num: str,
    full_text: str,
) -> dict[str, Any] | None:
    """Get the content of a specific section by number.

    Uses line numbers from the full text to extract the exact content.

    Args:
        sections: List of section dicts from parse_docx
        section_num: Section number to find, e.g. "5.2.1"
        full_text: Full extracted text of the spec

    Returns:
        Dict with section info and content, or None if not found
    """
    target = _section_tuple(section_num)
    if target is None:
        return None

    # Find the section entry
    target_section = None
    for section in sections:
        sec_num = _section_tuple(section.get("number"))
        if sec_num == target:
            target_section = section
            break

    if target_section is None:
        return None

    # Find all sections that belong to this section (subsections)
    target_len = len(target)
    subsections: list[dict[str, Any]] = []
    for section in sections:
        sec_num = _section_tuple(section.get("number"))
        if sec_num is None:
            continue
        # A subsection has the same prefix and is one level deeper
        if (len(sec_num) == target_len + 1
                and sec_num[:target_len] == target):
            subsections.append(section)

    # Build content: find section headings in full text
    lines = full_text.split("\n")
    section_lines: list[int] = []

    for section in [target_section] + subsections:
        sec_num = section.get("number", "")
        sec_title = section.get("title", "")
        # Search for the section heading in full text
        heading_pattern = re.compile(
            rf"^(#{2,3})\s+{re.escape(sec_num)}\s+{re.escape(sec_title)}",
            re.MULTILINE,
        )
        for i, line in enumerate(lines):
            if heading_pattern.search(line):
                section_lines.append(i)
                break

    if not section_lines:
        # Fallback: return the section content from parsed data
        return {
            "section_number": section_num,
            "title": target_section.get("title", ""),
            "content": "\n".join(target_section.get("content", [])),
        }

    # Extract content between this section's heading and the next
    content_lines: list[str] = []
    for idx, start_line in enumerate(section_lines):
        if idx == len(section_lines) - 1:
            # Last section - content goes to end of file or next unrelated heading
            content_lines.extend(lines[start_line + 1:])
        else:
            # Content goes from this heading to the next heading
            next_line = section_lines[idx + 1]
            content_lines.extend(lines[start_line + 1:next_line])

    return {
        "section_number": section_num,
        "title": target_section.get("title", ""),
        "content": "\n".join(content_lines).strip(),
    }


def get_section_by_number(
    docx_path: str,
    section_number: str,
) -> dict[str, Any]:
    """Get a specific section by its number.

    Args:
        docx_path: Path to the .docx file
        section_number: Section number, e.g. "5.2.1"

    Returns:
        Dict with 'section_number', 'title', 'content', and 'found' flag
    """
    docx = Path(docx_path)
    if not docx.exists():
        raise FileNotFoundError(f"Docx file not found: {docx_path}")

    parsed = parse_docx(str(docx))
    full_text = parsed["text"]
    sections = parsed.get("sections", [])

    result = _get_section_content(sections, section_number, full_text)

    if result is None:
        return {
            "section_number": section_number,
            "found": False,
            "message": f"Section {section_number} not found",
        }

    result["found"] = True
    return result


def get_section_range(
    docx_path: str,
    start_section: str,
    end_section: str,
) -> dict[str, Any]:
    """Get a range of sections.

    Args:
        docx_path: Path to the .docx file
        start_section: Start section number, e.g. "5.1"
        end_section: End section number (inclusive), e.g. "5.5"

    Returns:
        Dict with 'start_section', 'end_section', 'sections' list, and 'count'
    """
    docx = Path(docx_path)
    if not docx.exists():
        raise FileNotFoundError(f"Docx file not found: {docx_path}")

    parsed = parse_docx(str(docx))
    full_text = parsed["text"]
    sections = parsed.get("sections", [])

    matching = _sections_in_range(sections, start_section, end_section)

    # Build content for each section using full text
    results: list[dict[str, Any]] = []
    for section in matching:
        sec_num = section.get("number", "")
        if sec_num:
            content = _get_section_content(sections, sec_num, full_text)
            if content and content.get("found"):
                results.append({
                    "section_number": content["section_number"],
                    "title": content["title"],
                    "content": content["content"],
                })
            else:
                results.append({
                    "section_number": sec_num,
                    "title": section.get("title", ""),
                    "content": "\n".join(section.get("content", [])),
                })
        else:
            results.append({
                "section_number": None,
                "title": section.get("title", ""),
                "content": "\n".join(section.get("content", [])),
            })

    return {
        "start_section": start_section,
        "end_section": end_section,
        "sections": results,
        "count": len(results),
    }


def get_spec_toc(
    docx_path: str,
) -> dict[str, Any]:
    """Get the table of contents / section outline.

    Args:
        docx_path: Path to the .docx file

    Returns:
        Dict with 'sections' list (number, title, level) and 'count'
    """
    docx = Path(docx_path)
    if not docx.exists():
        raise FileNotFoundError(f"Docx file not found: {docx_path}")

    parsed = parse_docx(str(docx))
    sections = parsed.get("sections", [])

    toc = []
    for section in sections:
        toc.append({
            "section_number": section.get("number"),
            "title": section.get("title", ""),
            "level": section.get("level"),
        })

    return {
        "sections": toc,
        "count": len(toc),
    }


def _compile_query(query: str) -> re.Pattern[str]:
    """Compile a search query into a regex pattern.

    Falls back to literal search if regex is invalid.
    """
    try:
        return re.compile(query, re.MULTILINE | re.IGNORECASE)
    except re.error:
        return re.compile(re.escape(query), re.MULTILINE | re.IGNORECASE)


def _search_sections_by_match(
    sections: list[dict[str, Any]],
    pattern: re.Pattern[str],
    max_matches: int = 5,
) -> list[dict[str, Any]]:
    """Search sections for matches, returning matched sections with excerpts.

    For each matching section, returns the section info and a brief excerpt
    showing the match context.

    Args:
        sections: List of section dicts from parse_docx
        pattern: Compiled regex pattern
        max_matches: Maximum number of matching sections to return

    Returns:
        List of dicts with 'section_number', 'title', 'match_excerpts'
    """
    results: list[dict[str, Any]] = []

    for section in sections:
        sec_num = section.get("number")
        sec_title = section.get("title", "")
        content = "\n".join(section.get("content", []))

        # Search in section number, title, and content
        searchable = f"{sec_num} {sec_title} {content}" if sec_num else f"{sec_title} {content}"

        match_excerpts: list[str] = []
        for line in searchable.split("\n"):
            if pattern.search(line):
                # Extract a brief excerpt around the match
                match = pattern.search(line)
                if match:
                    start = max(0, match.start() - 40)
                    end = min(len(line), match.end() + 40)
                    excerpt = line[start:end]
                    if start > 0:
                        excerpt = "..." + excerpt
                    if end < len(line):
                        excerpt = excerpt + "..."
                    match_excerpts.append(excerpt)
                if len(match_excerpts) >= 2:
                    break

        if match_excerpts:
            results.append({
                "section_number": sec_num,
                "title": sec_title,
                "match_excerpts": match_excerpts[:max_matches],
            })

        if len(results) >= max_matches:
            break

    return results


def search_in_series(
    series: str,
    query: str,
    release: str | None = None,
    max_matches_per_spec: int = 3,
    max_specs: int = 20,
) -> dict[str, Any]:
    """Search across all cached specs in a series for a query.

    Downloads and searches each cached spec in the series.
    Returns compact results showing which specs and sections match.

    Args:
        series: Series to search, e.g. '23_series'
        query: Search query (supports regex)
        release: Optional release filter
        max_matches_per_spec: Max matching sections per spec
        max_specs: Max specs to search/return

    Returns:
        Dict with 'series', 'release', 'query', 'total_specs_searched',
        'total_matches', 'results' (list of spec results)
    """
    from .cache import get_cache_file_path as _get_cache_file_path
    from .cache import list_cached_specs

    cached = list_cached_specs(series=series, release=release)[:max_specs]

    pattern = _compile_query(query)
    results: list[dict[str, Any]] = []
    total_matches = 0
    specs_searched = 0

    for entry in cached:
        try:
            zip_path = _get_cache_file_path(
                entry.spec_number, entry.release, entry.version_encoded
            )
            if not zip_path.exists():
                # Try to download
                from .fetcher import download_and_resolve
                cache_entry = download_and_resolve(entry.spec_number, entry.release)
                zip_path = _get_cache_file_path(
                    cache_entry.spec_number,
                    cache_entry.release,
                    cache_entry.version_encoded,
                )

            with tempfile.TemporaryDirectory() as tmpdir:
                extract_dir = Path(tmpdir) / "spec"
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(extract_dir)

                docx_files = list(extract_dir.glob("*.docx"))
                if not docx_files:
                    docx_files = list(extract_dir.glob("*.dotx"))
                if not docx_files:
                    continue

                parsed = parse_docx(str(docx_files[0]))
                sections = parsed.get("sections", [])

                matched = _search_sections_by_match(
                    sections, pattern, max_matches_per_spec
                )

                if matched:
                    total_matches += len(matched)
                    results.append({
                        "spec_number": entry.spec_number,
                        "release": entry.release,
                        "version": entry.version_encoded,
                        "matching_sections": matched,
                    })

                specs_searched += 1

                if len(results) >= max_specs:
                    break

        except Exception as e:
            logger.debug("Error searching %s: %s", entry.spec_number, e)
            specs_searched += 1
            continue

    return {
        "series": series,
        "release_filter": release,
        "query": query,
        "total_specs_searched": specs_searched,
        "total_matching_specs": len(results),
        "total_matches": total_matches,
        "results": results,
    }


def search_cached_specs(
    query: str,
    series: str | None = None,
    release: str | None = None,
    max_matches_per_spec: int = 3,
    max_specs: int = 30,
) -> dict[str, Any]:
    """Search across all cached specs for a query.

    Searches only locally cached specs (no network downloads).
    Returns compact results showing which specs and sections match.

    Args:
        query: Search query (supports regex)
        series: Optional series filter
        release: Optional release filter
        max_matches_per_spec: Max matching sections per spec
        max_specs: Max specs to search

    Returns:
        Dict with 'query', 'filters', 'total_specs_searched',
        'total_matches', 'results' (list of spec results)
    """
    from .cache import get_cache_file_path as _get_cache_file_path
    from .cache import list_cached_specs

    cached = list_cached_specs(series=series, release=release)

    # Limit to max_specs
    cached = cached[:max_specs]

    pattern = _compile_query(query)
    results: list[dict[str, Any]] = []
    total_matches = 0

    for entry in cached:
        try:
            zip_path = _get_cache_file_path(
                entry.spec_number, entry.release, entry.version_encoded
            )
            if not zip_path.exists():
                continue

            with tempfile.TemporaryDirectory() as tmpdir:
                extract_dir = Path(tmpdir) / "spec"
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(extract_dir)

                docx_files = list(extract_dir.glob("*.docx"))
                if not docx_files:
                    docx_files = list(extract_dir.glob("*.dotx"))
                if not docx_files:
                    continue

                parsed = parse_docx(str(docx_files[0]))
                sections = parsed.get("sections", [])

                matched = _search_sections_by_match(
                    sections, pattern, max_matches_per_spec
                )

                if matched:
                    total_matches += len(matched)
                    results.append({
                        "spec_number": entry.spec_number,
                        "series": entry.series,
                        "release": entry.release,
                        "version": entry.version_encoded,
                        "matching_sections": matched,
                    })

        except Exception as e:
            logger.debug("Error searching %s: %s", entry.spec_number, e)
            continue

    return {
        "query": query,
        "series_filter": series,
        "release_filter": release,
        "total_specs_searched": len(cached),
        "total_matching_specs": len(results),
        "total_matches": total_matches,
        "results": results,
    }
