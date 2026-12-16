"""Configuration loaded from environment variables.

Every setting has a safe default so the server runs with zero setup for a
local demo, and can be tightened for a shared deployment without code
changes. See .env.example for the full list.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

_PACKAGE_DIR = Path(__file__).resolve().parent
_DEFAULT_DATA = _PACKAGE_DIR.parents[1] / "data" / "documents.json"


def _split_csv(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    return tuple(part.strip() for part in value.split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the document search MCP server."""

    server_name: str = "flood-docs-mcp"
    data_path: Path = _DEFAULT_DATA
    log_level: str = "INFO"
    max_results: int = 10
    # Scoping: when non-empty, only these topics are visible to callers.
    # Empty means the full sample dataset is in scope.
    topic_allowlist: tuple[str, ...] = field(default_factory=tuple)
    # Access note: stdio transport is local-trust (the client process is
    # already running as the user). For a remote (HTTP) deployment this
    # token is the minimum bar: callers must present it, and it is checked
    # by the transport layer, not per tool. See README "Auth and scoping".
    access_token: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        max_results_raw = os.environ.get("MCP_MAX_RESULTS", "10")
        try:
            max_results = int(max_results_raw)
        except ValueError:
            max_results = 10
        if max_results < 1:
            max_results = 1
        if max_results > 50:
            max_results = 50

        data_path_raw = os.environ.get("MCP_DATA_PATH")
        return cls(
            server_name=os.environ.get("MCP_SERVER_NAME", "flood-docs-mcp"),
            data_path=Path(data_path_raw).expanduser() if data_path_raw else _DEFAULT_DATA,
            log_level=os.environ.get("MCP_LOG_LEVEL", "INFO").upper(),
            max_results=max_results,
            topic_allowlist=_split_csv(os.environ.get("MCP_TOPIC_ALLOWLIST")),
            access_token=os.environ.get("MCP_ACCESS_TOKEN") or None,
        )
