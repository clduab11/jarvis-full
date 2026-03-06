"""Core Jarvis workflow loop engine.

Orchestrates the four phases:
  1. Research Phase       – builds a context prompt for Perplexity Computer
  2. Spec Generation      – builds the spec prompt and writes to Notion
  3. Linear Issue         – creates the execution issue in Linear
  4. Loop Closure         – reads the Agent Handoff and decides the next action

In a production deployment the "computer" steps are executed by Perplexity
Computer via its MCP integrations. This module provides the scaffolding:
prompt rendering, Notion writes, Linear issue creation, and loop evaluation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from jarvis.integrations.linear_client import LinearClient
from jarvis.integrations.notion_client import NotionClient
from jarvis.prompts.templates import (
    render_linear_issue,
    render_loop_closure,
    render_research_phase,
    render_spec_generation,
)
from jarvis.schemas.database_models import (
    ActiveSpec,
    Complexity,
    HandoffStatus,
    Priority,
    SpecStatus,
)


class LoopDecision(str, Enum):
    """Outcome of evaluating an Agent Handoff entry."""
    PROCEED_RESEARCH = "proceed_research"
    PROCEED_SPEC_GEN = "proceed_spec_gen"
    NEEDS_HUMAN_INPUT = "needs_human_input"
    REMEDIATION_SPEC = "remediation_spec"


@dataclass
class LoopEvaluation:
    decision: LoopDecision
    rationale: str
    next_directive: Optional[str] = None
    handoff_page_id: Optional[str] = None


class JarvisWorkflow:
    """Orchestrates the Jarvis autonomous circuitous development loop."""

    def __init__(
        self,
        notion: NotionClient,
        linear: LinearClient,
        target_repo: str = "repo-skeletor",
        github_url: str = "",
        notion_workspace_id: str = "",
    ) -> None:
        self._notion = notion
        self._linear = linear
        self.target_repo = target_repo
        self.github_url = github_url
        self.notion_workspace_id = notion_workspace_id

    # ── Phase 1: Research ─────────────────────────────────────────────────────

    def build_research_prompt(
        self,
        high_level_intent: str,
        agent_handoff_content: str = "",
        cycle_number: int = 1,
    ) -> str:
        """Build the Research Phase prompt for Perplexity Computer."""
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        slug = high_level_intent[:40].lower().replace(" ", "-").replace("/", "-")
        return render_research_phase({
            "target_repo": self.target_repo,
            "github_url": self.github_url or f"https://github.com/clduab11/{self.target_repo}",
            "notion_workspace_id": self.notion_workspace_id,
            "agent_handoff_content": agent_handoff_content or "(No prior handoff — first cycle)",
            "high_level_intent": high_level_intent,
            "directive_slug": slug,
            "timestamp": timestamp,
        })

    # ── Phase 2: Spec Generation ──────────────────────────────────────────────

    def build_spec_prompt(
        self,
        high_level_intent: str,
        research_synthesis: str,
        cycle_number: int,
    ) -> str:
        """Build the Spec Generation prompt for Perplexity Computer."""
        return render_spec_generation({
            "research_synthesis_output": research_synthesis,
            "high_level_intent": high_level_intent,
            "target_repo": self.target_repo,
            "current_cycle_number": cycle_number,
        })

    def write_spec_to_notion(self, spec: ActiveSpec) -> str:
        """Write a validated spec to Notion. Returns the Notion page ID."""
        return self._notion.create_spec(spec)

    # ── Phase 3: Linear Issue ─────────────────────────────────────────────────

    def build_linear_issue_prompt(self, spec: ActiveSpec, notion_url: str) -> str:
        """Build the Linear Issue Creation prompt."""
        ac_md = "\n".join(
            f"- [{'x' if ac.met else ' '}] {ac.text}" for ac in spec.acceptance_criteria
        )
        ft_rows = "\n".join(
            f"| {ft.action} | {ft.path} | {ft.description} |"
            for ft in spec.file_targets
        )
        ft_md = "| Action | Path | Description |\n|--------|------|-------------|\n" + ft_rows

        priority_label = {
            Priority.P0: "Urgent",
            Priority.P1: "High",
            Priority.P2: "Medium",
            Priority.P3: "Low",
        }.get(spec.priority, "Medium")

        return render_linear_issue({
            "notion_url": notion_url,
            "notion_page_id": spec.notion_page_id or "",
            "spec_title": spec.title,
            "priority": spec.priority.value,
            "priority_label": priority_label,
            "complexity": spec.estimated_complexity.value,
            "target_repo": spec.target_repo,
            "cycle_number": spec.cycle_number,
            "spec_summary": spec.summary,
            "acceptance_criteria_list": ac_md,
            "file_targets_table": ft_md,
        })

    def create_linear_issue(self, spec: ActiveSpec, notion_url: str) -> dict:
        """Create a Jarvis Linear issue and back-link it on the Notion spec page."""
        if not spec.notion_page_id:
            raise ValueError("spec.notion_page_id must be set before creating a Linear issue")

        ac_md = "\n".join(
            f"- [{'x' if ac.met else ' '}] {ac.text}" for ac in spec.acceptance_criteria
        )
        ft_rows = "\n".join(
            f"| {ft.action} | {ft.path} | {ft.description} |"
            for ft in spec.file_targets
        )
        ft_md = "| Action | Path | Description |\n|--------|------|-------------|\n" + ft_rows

        issue = self._linear.create_issue(
            spec_title=spec.title,
            description="",  # description is built inside LinearClient
            priority=spec.priority,
            complexity=spec.estimated_complexity,
            notion_url=notion_url,
            cycle_number=spec.cycle_number,
            spec_summary=spec.summary,
            acceptance_criteria_md=ac_md,
            file_targets_md=ft_md,
        )

        # Back-link the Notion spec with the Linear issue ID.
        self._notion.update_spec_linear_issue(
            spec.notion_page_id, issue["id"], issue["url"]
        )
        spec.linear_issue_id = issue["id"]
        spec.linear_issue_url = issue["url"]

        return issue

    # ── Phase 4: Loop Closure ─────────────────────────────────────────────────

    def build_loop_closure_prompt(self, handoff_content: str = "") -> str:
        """Build the Loop Closure / Next-Cycle prompt."""
        return render_loop_closure({"handoff_content": handoff_content})

    def evaluate_handoff(self) -> LoopEvaluation:
        """Read the latest Pending Pickup handoff and decide the next action."""
        handoff_page = self._notion.get_latest_pending_handoff()
        if not handoff_page:
            return LoopEvaluation(
                decision=LoopDecision.NEEDS_HUMAN_INPUT,
                rationale="No pending handoff entries found. Human input required.",
            )

        page_id: str = handoff_page["id"]
        props = handoff_page.get("properties", {})

        blockers_text = "".join(
            rt.get("plain_text", "")
            for rt in props.get("Blockers", {}).get("rich_text", [])
        )
        next_directive = "".join(
            rt.get("plain_text", "")
            for rt in props.get("Recommended Next Directive", {}).get("rich_text", [])
        )

        # Mark as In Progress before proceeding.
        self._notion.update_handoff_status(page_id, HandoffStatus.IN_PROGRESS)

        if blockers_text.strip():
            return LoopEvaluation(
                decision=LoopDecision.NEEDS_HUMAN_INPUT,
                rationale=f"Blockers detected: {blockers_text[:200]}",
                next_directive=next_directive,
                handoff_page_id=page_id,
            )

        # Check if all acceptance criteria are met via the spec status.
        related_spec_relation = props.get("Related Spec", {}).get("relation", [])
        if related_spec_relation:
            spec_page_id = related_spec_relation[0].get("id", "")
            spec_page = self._notion.get_page(spec_page_id)
            spec_status = (
                spec_page.get("properties", {})
                .get("Status", {})
                .get("select", {})
                .get("name", "")
            )
            if spec_status == SpecStatus.FAILED.value:
                return LoopEvaluation(
                    decision=LoopDecision.REMEDIATION_SPEC,
                    rationale=f"Spec status is '{spec_status}'. Generating remediation spec.",
                    next_directive=next_directive,
                    handoff_page_id=page_id,
                )
            if spec_status == SpecStatus.IMPLEMENTED.value:
                return LoopEvaluation(
                    decision=LoopDecision.PROCEED_RESEARCH,
                    rationale="Previous spec fully implemented. Proceeding to Research Phase.",
                    next_directive=next_directive,
                    handoff_page_id=page_id,
                )

        # Partial completion.
        return LoopEvaluation(
            decision=LoopDecision.PROCEED_SPEC_GEN,
            rationale="Partial completion detected. Generating follow-up spec.",
            next_directive=next_directive,
            handoff_page_id=page_id,
        )
