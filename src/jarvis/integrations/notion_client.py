"""Notion MCP integration for Jarvis.

Wraps the Notion REST API (v2022-06-28) with:
- Exponential back-off on 429 / 5xx responses
- Helpers for each of the three Jarvis databases
- Thin abstractions used by the custom agents
"""

from __future__ import annotations

import time
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from jarvis.schemas.database_models import (
    ActiveSpec,
    AgentHandoff,
    DevelopmentLogEntry,
    HandoffStatus,
    SpecStatus,
)

_NOTION_BASE = "https://api.notion.com/v1"
_NOTION_VERSION = "2022-06-28"

# Notion rich-text body blocks are capped at 2 000 chars per element.
_BLOCK_CHAR_LIMIT = 2000


def _chunk_text(text: str, limit: int = _BLOCK_CHAR_LIMIT) -> list[str]:
    """Split *text* into chunks of at most *limit* characters."""
    return [text[i : i + limit] for i in range(0, max(len(text), 1), limit)]


class NotionRateLimitError(Exception):
    """Raised when Notion returns HTTP 429."""


class NotionClient:
    """Minimal async-compatible Notion client for the Jarvis workflow."""

    def __init__(self, api_key: str, active_specs_db_id: str, agent_handoff_db_id: str,
                 development_log_db_id: str) -> None:
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Notion-Version": _NOTION_VERSION,
            "Content-Type": "application/json",
        }
        self.active_specs_db_id = active_specs_db_id
        self.agent_handoff_db_id = agent_handoff_db_id
        self.development_log_db_id = development_log_db_id
        self._client = httpx.Client(base_url=_NOTION_BASE, headers=self._headers, timeout=30)

    # ── Low-level helpers ─────────────────────────────────────────────────────

    @retry(
        retry=retry_if_exception_type(NotionRateLimitError),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(5),
        reraise=True,
    )
    def _post(self, path: str, body: dict) -> dict:
        resp = self._client.post(path, json=body)
        if resp.status_code == 429:
            raise NotionRateLimitError("Notion rate limit hit (429)")
        resp.raise_for_status()
        return resp.json()

    @retry(
        retry=retry_if_exception_type(NotionRateLimitError),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(5),
        reraise=True,
    )
    def _patch(self, path: str, body: dict) -> dict:
        resp = self._client.patch(path, json=body)
        if resp.status_code == 429:
            raise NotionRateLimitError("Notion rate limit hit (429)")
        resp.raise_for_status()
        return resp.json()

    @retry(
        retry=retry_if_exception_type(NotionRateLimitError),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(5),
        reraise=True,
    )
    def _get(self, path: str) -> dict:
        resp = self._client.get(path)
        if resp.status_code == 429:
            raise NotionRateLimitError("Notion rate limit hit (429)")
        resp.raise_for_status()
        return resp.json()

    # ── Page body helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _markdown_to_blocks(markdown: str) -> list[dict]:
        """Convert a markdown string to a list of Notion paragraph blocks.

        This is intentionally minimal: each non-empty line becomes a paragraph
        block.  For richer rendering a full markdown-to-blocks converter can be
        substituted later.
        """
        blocks = []
        for chunk in _chunk_text(markdown):
            blocks.append({
                "object": "block",
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [{"type": "text", "text": {"content": chunk}}]
                },
            })
        return blocks

    # ── Active Specs helpers ──────────────────────────────────────────────────

    def create_spec(self, spec: ActiveSpec) -> str:
        """Write *spec* to the Jarvis Active Specs database. Returns the page ID."""
        body: dict[str, Any] = {
            "parent": {"database_id": self.active_specs_db_id},
            "properties": spec.to_notion_properties(),
            "children": self._markdown_to_blocks(spec.to_markdown_body()),
        }
        result = self._post("/pages", body)
        page_id: str = result["id"]
        spec.notion_page_id = page_id
        return page_id

    def update_spec_status(self, page_id: str, status: SpecStatus) -> None:
        """Update the Status property of a spec page."""
        self._patch(
            f"/pages/{page_id}",
            {"properties": {"Status": {"select": {"name": status.value}}}},
        )

    def update_spec_linear_issue(self, page_id: str, issue_id: str, issue_url: str) -> None:
        """Populate the Linear Issue ID / URL on a spec page."""
        self._patch(
            f"/pages/{page_id}",
            {
                "properties": {
                    "Linear Issue ID": {
                        "rich_text": [{"text": {"content": issue_id}}]
                    },
                    "Linear Issue URL": {"url": issue_url},
                }
            },
        )

    def update_spec_pr(self, page_id: str, pr_url: str) -> None:
        """Set the Implementation PR URL on a spec page."""
        self._patch(
            f"/pages/{page_id}",
            {"properties": {"Implementation PR": {"url": pr_url}}},
        )

    def query_specs_by_status(self, status: SpecStatus) -> list[dict]:
        """Return all Active Specs pages with the given status."""
        body = {
            "filter": {
                "property": "Status",
                "select": {"equals": status.value},
            }
        }
        result = self._post(f"/databases/{self.active_specs_db_id}/query", body)
        return result.get("results", [])

    def add_comment_to_page(self, page_id: str, text: str) -> None:
        """Append a comment to a page (uses the Notion comments API)."""
        for chunk in _chunk_text(text):
            self._post(
                "/comments",
                {
                    "parent": {"page_id": page_id},
                    "rich_text": [{"type": "text", "text": {"content": chunk}}],
                },
            )
            time.sleep(0.4)  # stay comfortably below 180 req/min

    def get_page(self, page_id: str) -> dict:
        """Fetch a single Notion page by ID."""
        return self._get(f"/pages/{page_id}")

    # ── Agent Handoff helpers ─────────────────────────────────────────────────

    def create_handoff(self, handoff: AgentHandoff) -> str:
        """Write *handoff* to the Jarvis Agent Handoff database. Returns the page ID."""
        body: dict[str, Any] = {
            "parent": {"database_id": self.agent_handoff_db_id},
            "properties": handoff.to_notion_properties(),
            "children": self._markdown_to_blocks(handoff.to_markdown_body()),
        }
        if handoff.related_spec_id:
            body["properties"]["Related Spec"] = {
                "relation": [{"id": handoff.related_spec_id}]
            }
        result = self._post("/pages", body)
        page_id: str = result["id"]
        handoff.notion_page_id = page_id
        return page_id

    def update_handoff_status(self, page_id: str, status: HandoffStatus) -> None:
        self._patch(
            f"/pages/{page_id}",
            {"properties": {"Status": {"select": {"name": status.value}}}},
        )

    def get_latest_pending_handoff(self) -> dict | None:
        """Return the most-recently-created handoff in Pending Pickup status."""
        body = {
            "filter": {
                "property": "Status",
                "select": {"equals": HandoffStatus.PENDING_PICKUP.value},
            },
            "sorts": [{"timestamp": "created_time", "direction": "descending"}],
            "page_size": 1,
        }
        result = self._post(f"/databases/{self.agent_handoff_db_id}/query", body)
        results = result.get("results", [])
        return results[0] if results else None

    # ── Development Log helpers ───────────────────────────────────────────────

    def log_entry(self, entry: DevelopmentLogEntry) -> str:
        """Append an audit entry to the Jarvis Development Log. Returns the page ID."""
        body: dict[str, Any] = {
            "parent": {"database_id": self.development_log_db_id},
            "properties": entry.to_notion_properties(),
        }
        if entry.related_spec_id:
            body["properties"]["Related Spec"] = {
                "relation": [{"id": entry.related_spec_id}]
            }
        if entry.related_handoff_id:
            body["properties"]["Related Handoff"] = {
                "relation": [{"id": entry.related_handoff_id}]
            }
        result = self._post("/pages", body)
        page_id: str = result["id"]
        entry.notion_page_id = page_id
        return page_id

    def get_log_entries_for_cycle(self, cycle_number: int) -> list[dict]:
        """Return all Development Log entries for a given cycle number."""
        body = {
            "filter": {
                "property": "Cycle Number",
                "number": {"equals": cycle_number},
            },
            "sorts": [{"timestamp": "created_time", "direction": "ascending"}],
        }
        result = self._post(f"/databases/{self.development_log_db_id}/query", body)
        return result.get("results", [])

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "NotionClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
