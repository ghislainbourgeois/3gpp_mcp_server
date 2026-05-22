# 3GPP MCP Server

## Setup & Commands

```
uv sync          # install deps (requires uv)
uv run pytest    # run tests
uv run ruff check .  # lint + format
uv run mypy src/     # typecheck
```

Python 3.11+ required. Lockfile is `uv.lock`.

## Architecture

MCP server exposing 6 tools over stdio. Entry: `src/three_gpp_mcp/server.py`.

| Module | Responsibility |
|---|---|
| `server.py` | MCP tool definitions + request dispatch |
| `fetcher.py` | URL construction, HTTP discovery, download with retries |
| `parser.py` | `.docx` parsing (pandoc preferred, python-docx fallback) |
| `cache.py` | SQLite cache at `~/.cache/3gpp-specs/` |
| `releases.py` | Frozen/open release lists + known version mappings |
| `models.py` | Pydantic data models + URL helpers |

Spec files are downloaded as `.zip` from `https://www.3gpp.org/ftp/Specs/`, extracted to a temp dir, and the `.docx` inside is parsed. Cache lives under `~/.cache/3gpp-specs/` (SQLite DB + downloaded files).

## Version Encoding

3GPP uses base-36 encoded version strings (e.g. `ic0` = Release 18, tech version 12, rev 0). See `models.VersionEncoding`. The first character encodes the release number.

## Testing

Tests use `unittest.mock` + `tempfile.TemporaryDirectory` for DB isolation (see `test_fetcher.py:44-56`). Tests do not require network access — all HTTP is mocked.

## Gotchas

- `parser.py` tries `pandoc` first for structured output; if pandoc is missing it falls back to `python-docx` (less structured). Install `pandoc` for best results.
- `fetcher.resolve_spec()` falls back through earlier frozen releases when a spec isn't found in the requested release.
- Default release for all tools is the latest frozen release (Release 18).
- `get_spec` truncates text at 100,000 chars. `search_spec` caps matches at 50.
- The `.venv/` and `uv.lock` are committed; do not recreate the venv with pip.