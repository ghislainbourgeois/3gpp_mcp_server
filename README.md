# 3GPP MCP Server

A local MCP server for 3GPP specification lookup and research. Exposes tools to search, retrieve, and parse 3GPP specs (5GS, NR, core network procedures, etc.) via the Model Context Protocol.

> **Note:** Currently only supports Linux.

## Install

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

## Run

```bash
uv run 3gpp-mcp
```

Or install globally and run directly:

```bash
uv pip install -e .
3gpp-mcp
```