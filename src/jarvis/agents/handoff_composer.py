"""Handoff Composer Agent for Jarvis.

Triggered when a spec's Status changes to "Implemented" or "Failed".
Also runs on a daily schedule as a sweep for any missed events.

Compiles a self-contained Agent Handoff entry so Perplexity Computer
can resume the next cycle cold.
"""

from __future__ import annotations

import time
from typing import Any

from jarvis.integrations.linear_client import LinearClient
from jarvis.integrations.notion_client import NotionClient
from jarvis.schemas.database_models import (
    AcceptanceCriteriaStatusEntry,
    ActionType,
    AgentHandoff,
    DevelopmentLogEntry,
    HandoffStatus,
    LogAgent,
    PRStatus,
    SourceAgent,
    SpecStatus,
)


class HandoffComposerAgent:
    """Closes the Jarvis loop by writing an Agent Handoff entry.

    Model: Claude Opus 4.5
    Trigger: Spec Status → "Implemented" or "Failed" database event.
             Also: daily sweep.
    """

    AGENT_NAME = "Handoff Composer"

    def __init__(self, notion: NotionClient, linear: LinearClient) -> None:
        self._notion = notion
        self._linear = linear

    # ── Public entry-point ────────────────────────────────────────────────────

    def compose(self, spec_page_id: str) -> str:
        """Compose and write a Handoff entry for the given spec. Returns handoff page ID."""
        start = time.monotonic()

        spec_page = self._notion.get_page(spec_page_id)
        props = spec_page.get("properties", {})

        spec_title = self._extract_title(props)
        cycle_number = self._extract_number(props, "Cycle Number") or 1
        spec_status_raw = (props.get("Status") or {}).get("select", {}).get("name", "")
        linear_issue_id = self._extract_rich_text(props, "Linear Issue ID")
        directive = self._extract_rich_text(props, "Directive")
        target_repo = (
            (props.get("Target Repo") or {}).get("select", {}).get("name", "repo-skeletor")
        )
        failed = spec_status_raw == SpecStatus.FAILED.value

        # Gather dev-log context.
        log_entries = self._notion.get_log_entries_for_cycle(cycle_number)
        log_summary = self._summarise_log_entries(log_entries)

        # Gather Linear / PR context.
        pr_status = PRStatus.NONE
        pr_url = ""
        code_review_summary = "No Linear issue linked."
        if linear_issue_id:
            issue = self._linear.get_issue(linear_issue_id)
            pr_url = self._extract_pr_url_from_issue(issue)
            state_name: str = (issue.get("state") or {}).get("name", "")
            pr_status = self._map_pr_status(state_name)
            code_review_summary = (
                f"Linear issue: {issue.get('identifier', linear_issue_id)} "
                f"— state: {state_name}.\n"
                + (f"PR: {pr_url}" if pr_url else "No PR URL found in attachments.")
            )

        # Build acceptance criteria status table from spec body.
        ac_status = self._build_ac_status(spec_page)

        # Compose the recommended next directive.
        if failed:
            next_directive = (
                f"Remediate failed spec: '{spec_title}'. "
                f"Review error details in Dev Log entries for cycle {cycle_number} "
                "and generate a corrected spec."
            )
        else:
            next_directive = (
                f"All acceptance criteria met for '{spec_title}' (cycle {cycle_number}). "
                "Proceed with the next planned directive for repo-skeletor, "
                "or escalate to human review if no directive is queued."
            )

        context_for_computer = (
            f"## Jarvis Cycle {cycle_number} Context\n\n"
            f"**Spec:** {spec_title}\n"
            f"**Directive:** {directive}\n"
            f"**Target Repo:** {target_repo}\n"
            f"**Final Status:** {spec_status_raw}\n"
            f"**PR:** {pr_url or 'Not available'}\n\n"
            f"### Development Log Summary\n{log_summary}\n\n"
            f"### Code Review\n{code_review_summary}\n\n"
            "### Instructions for Cold Pickup\n"
            "This context is self-contained. Assume no memory of previous cycles.\n"
            "1. Read the Recommended Next Directive below.\n"
            "2. Run the Research Phase prompt to gather fresh context.\n"
            "3. Proceed to Spec Generation.\n"
        )

        title = (
            f"[Cycle {cycle_number}] "
            + ("FAILED: " if failed else "Completed: ")
            + spec_title[:50]
        )

        handoff = AgentHandoff(
            title=title,
            status=HandoffStatus.PENDING_PICKUP,
            cycle_number=cycle_number,
            source_agent=SourceAgent.HANDOFF_COMPOSER,
            target_repo=target_repo,
            related_spec_id=spec_page_id,
            related_linear_issue=linear_issue_id,
            pr_status=pr_status,
            acceptance_criteria_status=ac_status,
            recommended_next_directive=next_directive,
            previous_cycle_summary=(
                f"Cycle {cycle_number} directive: '{directive}'. "
                f"Spec: '{spec_title}'. Final status: {spec_status_raw}."
            ),
            code_review_summary=code_review_summary,
            context_for_computer=context_for_computer,
        )

        handoff_page_id = self._notion.create_handoff(handoff)

        duration = round(time.monotonic() - start, 2)
        log_entry = DevelopmentLogEntry(
            title=f"[{self.AGENT_NAME}] Composed handoff for cycle {cycle_number}",
            agent=LogAgent.HANDOFF_COMPOSER,
            action_type=ActionType.HANDOFF_COMPOSED,
            cycle_number=cycle_number,
            related_spec_id=spec_page_id,
            related_handoff_id=handoff_page_id,
            output_summary=f"Handoff page created: {handoff_page_id}. Status: Pending Pickup.",
            duration_seconds=duration,
        )
        self._notion.log_entry(log_entry)

        return handoff_page_id

    def sweep(self) -> list[str]:
        """Daily sweep: compose handoffs for any Implemented/Failed specs without one."""
        composed: list[str] = []
        for status in (SpecStatus.IMPLEMENTED, SpecStatus.FAILED):
            pages = self._notion.query_specs_by_status(status)
            for page in pages:
                page_id: str = page["id"]
                props = page.get("properties", {})
                # Skip if a Handoff Entry relation is already set.
                if props.get("Handoff Entry", {}).get("relation"):
                    continue
                try:
                    handoff_id = self.compose(page_id)
                    composed.append(handoff_id)
                except Exception as exc:  # noqa: BLE001
                    cycle_number = self._extract_number(props, "Cycle Number") or 0
                    err_entry = DevelopmentLogEntry(
                        title=f"[{self.AGENT_NAME}] ERROR in sweep",
                        agent=LogAgent.HANDOFF_COMPOSER,
                        action_type=ActionType.ERROR,
                        cycle_number=cycle_number,
                        related_spec_id=page_id,
                        error_details=str(exc),
                    )
                    self._notion.log_entry(err_entry)
                finally:
                    time.sleep(0.4)
        return composed

    # ── Helper methods ────────────────────────────────────────────────────────

    @staticmethod
    def _summarise_log_entries(entries: list[dict]) -> str:
        if not entries:
            return "No development log entries found for this cycle."
        lines = []
        for e in entries:
            props = e.get("properties", {})
            title_list = props.get("Title", {}).get("title", [])
            title = "".join(t.get("plain_text", "") for t in title_list)
            lines.append(f"- {title}")
        return "\n".join(lines)

    @staticmethod
    def _extract_pr_url_from_issue(issue: dict) -> str:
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

    @staticmethod
    def _map_pr_status(linear_state: str) -> PRStatus:
        mapping = {
            "Done": PRStatus.MERGED,
            "Merged": PRStatus.MERGED,
            "Cancelled": PRStatus.CLOSED,
            "In Review": PRStatus.OPEN,
            "In Progress": PRStatus.OPEN,
        }
        return mapping.get(linear_state, PRStatus.NONE)

    @staticmethod
    def _build_ac_status(spec_page: dict) -> list[AcceptanceCriteriaStatusEntry]:
        """Parse acceptance criteria from spec page body blocks."""
        entries: list[AcceptanceCriteriaStatusEntry] = []
        blocks: list[dict] = spec_page.get("children", [])
        in_ac_section = False
        for block in blocks:
            block_type: str = block.get("type", "")
            if block_type == "paragraph":
                rich_text = block.get("paragraph", {}).get("rich_text", [])
                text = "".join(rt.get("plain_text", "") for rt in rich_text)
                if "### Acceptance Criteria" in text:
                    in_ac_section = True
                    continue
                if in_ac_section and text.startswith("###"):
                    in_ac_section = False
                if in_ac_section and (text.startswith("- [") or text.startswith("* [")):
                    met = "- [x]" in text.lower() or "* [x]" in text.lower()
                    criterion_text = text.lstrip("-* [x] ").lstrip("[x] ").strip()
                    entries.append(AcceptanceCriteriaStatusEntry(
                        criterion=criterion_text,
                        status="Pass" if met else "Pending",
                    ))
        return entries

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
