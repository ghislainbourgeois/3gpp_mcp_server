"""Tests for parser module."""

import tempfile
from pathlib import Path
from unittest.mock import patch

from three_gpp_mcp.parser import (
    _get_heading_level,
    _get_section_content,
    _match_section_number,
    _section_tuple,
    _sections_in_range,
    get_section_by_number,
    get_section_range,
    get_spec_toc,
    search_in_spec,
)


class TestHeadingLevelDetection:
    """Tests for heading level detection."""

    def test_heading_1(self) -> None:
        assert _get_heading_level("Heading 1") == 1

    def test_heading_3(self) -> None:
        assert _get_heading_level("Heading 3") == 3

    def test_heading_9(self) -> None:
        assert _get_heading_level("Heading 9") == 9

    def test_heading_case_insensitive(self) -> None:
        assert _get_heading_level("heading 2") == 2
        assert _get_heading_level("HEADING 5") == 5

    def test_not_a_heading(self) -> None:
        assert _get_heading_level("Normal Text") is None
        assert _get_heading_level(None) is None
        assert _get_heading_level("Title") is None


class TestSectionNumberMatching:
    """Tests for section number pattern matching."""

    def test_simple_section(self) -> None:
        match = _match_section_number("5.2.1 Some title")
        assert match is not None
        assert match.group(1) == "5.2.1"
        assert match.group(2) == "Some title"

    def test_nested_section(self) -> None:
        match = _match_section_number("6.3.2.1 Subsection")
        assert match is not None
        assert match.group(1) == "6.3.2.1"

    def test_not_a_section(self) -> None:
        assert _match_section_number("This is not a section") is None
        assert _match_section_number("5dot2dot1 no spaces") is None
        assert _match_section_number("") is None


class TestSearchInSpec:
    """Tests for searching within spec text."""

    def test_search_literal(self) -> None:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False
        ) as f:
            f.write("5.2.1 Registration\nThis is the registration procedure.\n\n")
            f.write("5.2.2 Deregistration\nThis is the deregistration procedure.\n")
            f.flush()

            matches = search_in_spec(f.name, "registration", context_lines=1)
            assert len(matches) >= 1
            assert any("Registration" in m["matched_line"] for m in matches)

        Path(f.name).unlink()

    def test_search_regex(self) -> None:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False
        ) as f:
            f.write("5.2.1 AMF registration\n")
            f.write("5.2.2 SMF registration\n")
            f.write("5.3.1 AMF deregistration\n")
            f.flush()

            matches = search_in_spec(f.name, "AMF.*registration", context_lines=0)
            assert len(matches) == 1
            assert "AMF registration" in matches[0]["matched_line"]

        Path(f.name).unlink()

    def test_search_no_match(self) -> None:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False
        ) as f:
            f.write("5.2.1 Registration\n")
            f.flush()

            matches = search_in_spec(f.name, "nonexistent", context_lines=0)
            assert len(matches) == 0

        Path(f.name).unlink()

    def test_search_case_insensitive(self) -> None:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False
        ) as f:
            f.write("5.2.1 AMF Registration\n")
            f.flush()

            matches = search_in_spec(f.name, "amf", context_lines=0)
            assert len(matches) == 1

        Path(f.name).unlink()

    def test_search_file_not_found(self) -> None:
        try:
            search_in_spec("/nonexistent/file.txt", "query")
        except FileNotFoundError:
            pass


class TestSectionTuple:
    """Tests for section number tuple conversion."""

    def test_simple(self) -> None:
        assert _section_tuple("5.2.1") == (5, 2, 1)

    def test_nested(self) -> None:
        assert _section_tuple("6.3.2.1") == (6, 3, 2, 1)

    def test_two_level(self) -> None:
        assert _section_tuple("5.1") == (5, 1)

    def test_none(self) -> None:
        assert _section_tuple(None) is None

    def test_invalid(self) -> None:
        assert _section_tuple("abc") is None


class TestSectionsInRange:
    """Tests for section range filtering."""

    def test_exact_range(self) -> None:
        sections = [
            {"number": "5.1", "title": "A", "content": [], "level": 2},
            {"number": "5.2", "title": "B", "content": [], "level": 2},
            {"number": "5.3", "title": "C", "content": [], "level": 2},
            {"number": "5.4", "title": "D", "content": [], "level": 2},
        ]
        result = _sections_in_range(sections, "5.2", "5.3")
        assert len(result) == 2
        assert result[0]["number"] == "5.2"
        assert result[1]["number"] == "5.3"

    def test_nested_sections(self) -> None:
        sections = [
            {"number": "5.1", "title": "A", "content": [], "level": 2},
            {"number": "5.1.1", "title": "A.1", "content": [], "level": 3},
            {"number": "5.1.2", "title": "A.2", "content": [], "level": 3},
            {"number": "5.2", "title": "B", "content": [], "level": 2},
        ]
        result = _sections_in_range(sections, "5.1", "5.1")
        assert len(result) == 3
        assert result[0]["number"] == "5.1"
        assert result[1]["number"] == "5.1.1"
        assert result[2]["number"] == "5.1.2"

    def test_no_match(self) -> None:
        sections = [
            {"number": "5.1", "title": "A", "content": [], "level": 2},
            {"number": "5.2", "title": "B", "content": [], "level": 2},
        ]
        result = _sections_in_range(sections, "6.1", "6.2")
        assert len(result) == 0

    def test_single_section(self) -> None:
        sections = [
            {"number": "5.2.1", "title": "A", "content": [], "level": 3},
        ]
        result = _sections_in_range(sections, "5.2.1", "5.2.1")
        assert len(result) == 1
        assert result[0]["number"] == "5.2.1"


class TestGetSectionContent:
    """Tests for section content extraction."""

    def test_find_section(self) -> None:
        sections = [
            {"number": "5.1", "title": "Overview", "content": ["para1"], "level": 2},
            {"number": "5.2", "title": "Procedure", "content": ["para2"], "level": 2},
        ]
        full_text = "## 5.1 Overview\n\npara1\n\n## 5.2 Procedure\n\npara2\n"
        result = _get_section_content(sections, "5.2", full_text)
        assert result is not None
        assert result["section_number"] == "5.2"
        assert result["title"] == "Procedure"

    def test_section_not_found(self) -> None:
        sections = [
            {"number": "5.1", "title": "A", "content": [], "level": 2},
        ]
        result = _get_section_content(sections, "5.99", "")
        assert result is None


class TestGetSectionByNumber:
    """Tests for get_section_by_number."""

    def test_section_not_found(self) -> None:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False
        ) as f:
            f.write("5.1 Overview\nSome content\n")
            f.flush()

            result = get_section_by_number(f.name, "5.99")
            assert result["found"] is False
            assert "not found" in result["message"]

        Path(f.name).unlink()

    def test_file_not_found(self) -> None:
        try:
            get_section_by_number("/nonexistent/file.docx", "5.1")
        except FileNotFoundError:
            pass


class TestGetSectionRange:
    """Tests for get_section_range."""

    def test_file_not_found(self) -> None:
        try:
            get_section_range("/nonexistent/file.docx", "5.1", "5.5")
        except FileNotFoundError:
            pass


class TestGetSpecToc:
    """Tests for get_spec_toc."""

    def test_file_not_found(self) -> None:
        try:
            get_spec_toc("/nonexistent/file.docx")
        except FileNotFoundError:
            pass

    def test_returns_toc_structure(self) -> None:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".docx", delete=False
        ) as f:
            f.write("")
            f.flush()

            mock_sections = [
                {"number": "5.1", "title": "Overview", "level": 2, "content": []},
                {"number": "5.1.1", "title": "Sub", "level": 3, "content": []},
                {"number": "5.2", "title": "Procedure", "level": 2, "content": []},
            ]

            with patch("three_gpp_mcp.parser.parse_docx", return_value={
                "text": "",
                "sections": mock_sections,
                "metadata": {"parser": "test"},
            }):
                result = get_spec_toc(f.name)

            assert result["count"] == 3
            assert result["sections"][0]["section_number"] == "5.1"
            assert result["sections"][1]["section_number"] == "5.1.1"
            assert result["sections"][2]["section_number"] == "5.2"

        Path(f.name).unlink()
