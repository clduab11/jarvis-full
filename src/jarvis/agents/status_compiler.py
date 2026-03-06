"""Status Compiler Agent for Jarvis.

Runs on a schedule (every 2 hours during business hours) to poll Linear for
issue state changes and sync them back to the Jarvis Notion databases.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

from jarvis.integrations.linear_client import LinearClient
from jarvis.integrations.notion_client import NotionClient
from jarvis.schemas.database_models import (
    ActionType,
    DevelopmentLogEntry,
    LogAgent,
    SpecStatus,
)


class StatusCompilerAgent:
    """Monitors Linear issue state and syncs status back to Jarvis Notion databases.

    Model: Claude Opus 4.5
    Trigger: Scheduled (every 2 hours) or on proxy events.
    """

    AGENT_NAME = "Status Compiler"

    # Linear states that mean "done".
    _DONE_STATES = frozenset({"Done", "Merged", "Completed"})
    # Linear states that mean "cancelled".
    _CANCELLED_STATES = frozenset({"Cancelled", "Duplicate"})

    def __init__(
        self,
        notion: NotionClient,
        linear: LinearClient,
        stall_threshold_hours: int = 24,
    ) -> None:
        self._notion = notion
        self._linear = linear
        self._stall_hours = stall_threshold_hours

    # ── Public entry-point ────────────────────────────────────────────────────

    def run(self) -> list[str]:
        """Execute one full Status Compiler pass.

        Returns a list of Notion page IDs that were processed.
        """
        in_progress_pages = self._notion.query_specs_by_status(SpecStatus.IN_PROGRESS)
        processed: list[str] = []

        for page in in_progress_pages:
            page_id: str = page["id"]
            props = page.get("properties", {})
            linear_issue_id = self._extract_rich_text(props, "Linear Issue ID")
            spec_title = self._extract_title(props)
            cycle_number = self._extract_number(props, "Cycle Number") or 0

            if not linear_issue_id:
                continue  # No Linear issue linked yet; skip.

            try:
                self._process_spec(page_id, spec_title, cycle_number, linear_issue_id)
            except Exception as exc:  # noqa: BLE001
                self._log_error(page_id, cycle_number, spec_title, str(exc))
            finally:
                processed.append(page_id)
                time.sleep(0.4)  # rate-limit spacing

        return processed

    # ── Per-spec logic ────────────────────────────────────────────────────────

    def _process_spec(self, page_id: str, spec_title: str, cycle_number: int,
                      linear_issue_id: str) -> None:
        issue = self._linear.get_issue(linear_issue_id)
        state_name: str = (issue.get("state") or {}).get("name", "")
        updated_at_raw: str = issue.get("updatedAt", "")

        if state_name in self._DONE_STATES:
            # Look for a PR URL in attachments.
            pr_url = self._extract_pr_url(issue)
            if pr_url:
                self._notion.update_spec_pr(page_id, pr_url)
            self._notion.update_spec_status(page_id, SpecStatus.IMPLEMENTED)
            self._log_state_change(page_id, cycle_number, spec_title, state_name,
                                   f"Linear issue moved to '{state_name}'. "
                                   + (f"PR: {pr_url}" if pr_url else "No PR URL found."))

        elif state_name in self._CANCELLED_STATES:
            self._notion.update_spec_status(page_id, SpecStatus.ARCHIVED)
            self._log_state_change(page_id, cycle_number, spec_title, state_name,
                                   f"Linear issue moved to '{state_name}'. Spec archived.")

        else:
            # Check for stall.
            if updated_at_raw:
                try:
                    updated_at = datetime.fromisoformat(
                        updated_at_raw.replace("Z", "+00:00")
                    )
                    hours_idle = (
                        datetime.now(timezone.utc) - updated_at
                    ).total_seconds() / 3600
                    if hours_idle >= self._stall_hours:
                        stall_msg = (
                            f"⚠️ Jarvis Status Compiler: Linear issue "
                            f"'{issue.get('identifier', linear_issue_id)}' has been "
                            f"idle for {hours_idle:.1f}h (threshold: {self._stall_hours}h). "
                            "Please verify progress or re-trigger Copilot."
                        )
                        self._notion.add_comment_to_page(page_id, stall_msg)
                        self._log_stall(page_id, cycle_number, spec_title, hours_idle)
                except ValueError:
                    pass  # Unparseable timestamp — skip stall check.

    # ── Logging helpers ───────────────────────────────────────────────────────

    def _log_state_change(self, page_id: str, cycle_number: int, spec_title: str,
                          new_state: str, summary: str) -> None:
        entry = DevelopmentLogEntry(
            title=f"[{self.AGENT_NAME}] State → {new_state}: {spec_title}",
            agent=LogAgent.STATUS_COMPILER,
            action_type=ActionType.STATUS_UPDATE,
            cycle_number=cycle_number,
            related_spec_id=page_id,
            output_summary=summary,
        )
        self._notion.log_entry(entry)

    def _log_stall(self, page_id: str, cycle_number: int, spec_title: str,
                   hours_idle: float) -> None:
        entry = DevelopmentLogEntry(
            title=f"[{self.AGENT_NAME}] STALL detected: {spec_title}",
            agent=LogAgent.STATUS_COMPILER,
            action_type=ActionType.STATUS_UPDATE,
            cycle_number=cycle_number,
            related_spec_id=page_id,
            output_summary=f"Issue idle for {hours_idle:.1f}h — stall threshold exceeded.",
        )
        self._notion.log_entry(entry)

    def _log_error(self, page_id: str, cycle_number: int, spec_title: str,
                   error: str) -> None:
        entry = DevelopmentLogEntry(
            title=f"[{self.AGENT_NAME}] ERROR processing: {spec_title}",
            agent=LogAgent.STATUS_COMPILER,
            action_type=ActionType.ERROR,
            cycle_number=cycle_number,
            related_spec_id=page_id,
            error_details=error,
        )
        self._notion.log_entry(entry)

    # ── Notion property extractors ────────────────────────────────────────────

    @staticmethod
    def _extract_rich_text(props: dict, key: str) -> str:
        rich_text = props.get(key, {}).get("rich_text", [])
        return "".join(rt.get("plain_text", "") for rt in rich_text)

    @staticmethod
    def _extract_title(props: dict) -> str:
        title_list = props.get("Title", {}).get("title", [])
        return "".join(t.get("plain_text", "") for t in title_list)

    @staticmethod
    def _extract_number(props: dict, key: str) -> int | None:
        val = props.get(key, {}).get("number")
        return int(val) if val is not None else None

    @staticmethod
    def _extract_pr_url(issue: dict) -> str:
        """Extract a GitHub PR URL from Linear issue attachments if present."""
        from urllib.parse import urlparse
        for node in (issue.get("attachments") or {}).get("nodes", []):
            url: str = node.get("url", "")
            try:
                parsed = urlparse(url)
                if parsed.hostname == "github.com" and "/pull/" in parsed.path:
                    return url
            except Exception:  # noqa: BLE001
                continue
        return ""
