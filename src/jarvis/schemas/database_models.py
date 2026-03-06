"""Pydantic models for the three Jarvis Notion databases.

Database names (as configured in Notion):
  - Jarvis: Active Specs
  - Jarvis: Agent Handoff
  - Jarvis: Development Log
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, HttpUrl


# ── Shared enumerations ────────────────────────────────────────────────────────


class SpecStatus(str, Enum):
    DRAFT = "Draft"
    IN_REVIEW = "In Review"
    APPROVED = "Approved"
    IN_PROGRESS = "In Progress"
    IMPLEMENTED = "Implemented"
    FAILED = "Failed"
    ARCHIVED = "Archived"


class Priority(str, Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class Complexity(str, Enum):
    S = "S"
    M = "M"
    L = "L"
    XL = "XL"


class CreatedBy(str, Enum):
    PERPLEXITY_COMPUTER = "Perplexity Computer"
    HUMAN = "Human"
    CUSTOM_AGENT = "Custom Agent"


class HandoffStatus(str, Enum):
    PENDING_PICKUP = "Pending Pickup"
    IN_PROGRESS = "In Progress"
    COMPLETED = "Completed"
    NEEDS_HUMAN_INPUT = "Needs Human Input"
    STALE = "Stale"


class SourceAgent(str, Enum):
    SPEC_VALIDATOR = "Spec Validator"
    STATUS_COMPILER = "Status Compiler"
    HANDOFF_COMPOSER = "Handoff Composer"


class PRStatus(str, Enum):
    NONE = "None"
    OPEN = "Open"
    MERGED = "Merged"
    CLOSED = "Closed"
    CHANGES_REQUESTED = "Changes Requested"


class LogAgent(str, Enum):
    PERPLEXITY_COMPUTER = "Perplexity Computer"
    SPEC_VALIDATOR = "Spec Validator"
    STATUS_COMPILER = "Status Compiler"
    HANDOFF_COMPOSER = "Handoff Composer"
    HUMAN = "Human"


class ActionType(str, Enum):
    RESEARCH = "Research"
    SPEC_CREATED = "Spec Created"
    SPEC_UPDATED = "Spec Updated"
    ISSUE_CREATED = "Issue Created"
    VALIDATION_RUN = "Validation Run"
    STATUS_UPDATE = "Status Update"
    HANDOFF_COMPOSED = "Handoff Composed"
    ERROR = "Error"
    HUMAN_OVERRIDE = "Human Override"


# ── Active Specs database ─────────────────────────────────────────────────────


class AcceptanceCriterion(BaseModel):
    text: str = Field(..., description="The criterion text")
    met: bool = Field(default=False, description="Whether this criterion has been met")


class FileTarget(BaseModel):
    action: str = Field(..., description="CREATE or MODIFY")
    path: str = Field(..., description="File path relative to the repo root")
    description: str = Field(..., description="What this file does or what changes")


class Dependency(BaseModel):
    package: str = Field(..., description="Package name")
    version: str = Field(..., description="Semver version constraint")
    reason: str = Field(..., description="Why this dependency is needed")


class TestRequirement(BaseModel):
    text: str = Field(..., description="Description of what to test and expected behavior")
    met: bool = Field(default=False)


class ActiveSpec(BaseModel):
    """Full representation of a Jarvis 'Active Specs' database entry."""

    # ── Database properties ──────────────────────────────────────────────────
    notion_page_id: Optional[str] = Field(
        default=None, description="Notion page ID (populated after write)"
    )
    title: str = Field(..., max_length=80, description="Concise spec title")
    status: SpecStatus = Field(default=SpecStatus.DRAFT)
    priority: Priority
    target_repo: str = Field(default="repo-skeletor")
    directive: str = Field(..., description="The original high-level development intent")
    cycle_number: int = Field(..., ge=1)
    estimated_complexity: Complexity
    created_by: CreatedBy = Field(default=CreatedBy.PERPLEXITY_COMPUTER)
    linear_issue_id: Optional[str] = Field(default=None)
    linear_issue_url: Optional[HttpUrl] = Field(default=None)
    acceptance_criteria_met: bool = Field(default=False)
    implementation_pr: Optional[HttpUrl] = Field(default=None)
    handoff_entry_id: Optional[str] = Field(default=None)
    development_log_ids: list[str] = Field(default_factory=list)
    created_at: Optional[datetime] = Field(default=None)
    last_edited_at: Optional[datetime] = Field(default=None)

    # ── Page content ──────────────────────────────────────────────────────────
    summary: str = Field(..., description="2-3 sentence summary of what is being built and why")
    architecture_context: str = Field(
        ..., description="How this fits into the existing codebase"
    )
    acceptance_criteria: list[AcceptanceCriterion] = Field(..., min_length=3)
    implementation_notes: str = Field(..., description="Detailed guidance for the code generator")
    test_requirements: list[TestRequirement] = Field(..., min_length=2)
    file_targets: list[FileTarget] = Field(..., min_length=1)
    dependencies: list[Dependency] = Field(default_factory=list)
    risk_factors: list[str] = Field(default_factory=list)
    prior_cycle_context: Optional[str] = Field(default=None)

    def to_notion_properties(self) -> dict:
        """Serialize to Notion database property format."""
        props: dict = {
            "Title": {"title": [{"text": {"content": self.title}}]},
            "Status": {"select": {"name": self.status.value}},
            "Priority": {"select": {"name": self.priority.value}},
            "Target Repo": {"select": {"name": self.target_repo}},
            "Directive": {"rich_text": [{"text": {"content": self.directive}}]},
            "Cycle Number": {"number": self.cycle_number},
            "Estimated Complexity": {"select": {"name": self.estimated_complexity.value}},
            "Created By": {"select": {"name": self.created_by.value}},
            "Acceptance Criteria Met": {"checkbox": self.acceptance_criteria_met},
        }
        if self.linear_issue_id:
            props["Linear Issue ID"] = {
                "rich_text": [{"text": {"content": self.linear_issue_id}}]
            }
        if self.linear_issue_url:
            props["Linear Issue URL"] = {"url": str(self.linear_issue_url)}
        if self.implementation_pr:
            props["Implementation PR"] = {"url": str(self.implementation_pr)}
        return props

    def to_markdown_body(self) -> str:
        """Render the spec page body as Markdown."""
        lines: list[str] = [f"## Spec: {self.title}", "", "### Summary", self.summary, ""]
        lines += ["### Architecture Context", self.architecture_context, ""]
        lines += ["### Acceptance Criteria"]
        for ac in self.acceptance_criteria:
            check = "x" if ac.met else " "
            lines.append(f"- [{check}] {ac.text}")
        lines += ["", "### Implementation Notes", self.implementation_notes, ""]
        lines += ["### Test Requirements"]
        for tr in self.test_requirements:
            check = "x" if tr.met else " "
            lines.append(f"- [{check}] {tr.text}")
        lines += ["", "### File Targets"]
        lines += ["| Action | Path | Description |", "|--------|------|-------------|"]
        for ft in self.file_targets:
            lines.append(f"| {ft.action} | {ft.path} | {ft.description} |")
        if self.dependencies:
            lines += ["", "### Dependencies"]
            lines += ["| Package | Version | Why |", "|---------|---------|-----|"]
            for dep in self.dependencies:
                lines.append(f"| {dep.package} | {dep.version} | {dep.reason} |")
        if self.risk_factors:
            lines += ["", "### Risk Factors"]
            for rf in self.risk_factors:
                lines.append(f"- {rf}")
        if self.prior_cycle_context:
            lines += ["", "### Prior Cycle Context", self.prior_cycle_context]
        return "\n".join(lines)


# ── Agent Handoff database ────────────────────────────────────────────────────


class AcceptanceCriteriaStatusEntry(BaseModel):
    criterion: str
    status: str = Field(..., description="Pass / Fail / Pending")
    notes: str = Field(default="")


class AgentHandoff(BaseModel):
    """Full representation of a Jarvis 'Agent Handoff' database entry."""

    notion_page_id: Optional[str] = Field(default=None)
    title: str = Field(..., description="[Cycle {n}] {summary} format")
    status: HandoffStatus = Field(default=HandoffStatus.PENDING_PICKUP)
    cycle_number: int = Field(..., ge=1)
    source_agent: SourceAgent
    target_repo: str = Field(default="repo-skeletor")
    related_spec_id: Optional[str] = Field(
        default=None, description="Notion page ID of the spec"
    )
    related_linear_issue: Optional[str] = Field(default=None)
    decision_points: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    recommended_next_directive: Optional[str] = Field(default=None)
    acceptance_criteria_status: list[AcceptanceCriteriaStatusEntry] = Field(
        default_factory=list
    )
    pr_status: PRStatus = Field(default=PRStatus.NONE)
    created_at: Optional[datetime] = Field(default=None)
    last_edited_at: Optional[datetime] = Field(default=None)

    # ── Page content ──────────────────────────────────────────────────────────
    previous_cycle_summary: str = Field(default="")
    code_review_summary: str = Field(default="")
    context_for_computer: str = Field(
        default="",
        description="Self-contained context block for Perplexity Computer cold pickup",
    )

    def to_notion_properties(self) -> dict:
        props: dict = {
            "Title": {"title": [{"text": {"content": self.title}}]},
            "Status": {"select": {"name": self.status.value}},
            "Cycle Number": {"number": self.cycle_number},
            "Source Agent": {"select": {"name": self.source_agent.value}},
            "Target Repo": {"select": {"name": self.target_repo}},
            "PR Status": {"select": {"name": self.pr_status.value}},
        }
        if self.related_linear_issue:
            props["Related Linear Issue"] = {
                "rich_text": [{"text": {"content": self.related_linear_issue}}]
            }
        if self.decision_points:
            dp_text = "\n".join(f"- {dp}" for dp in self.decision_points)
            props["Decision Points"] = {"rich_text": [{"text": {"content": dp_text}}]}
        if self.blockers:
            bl_text = "\n".join(f"- {b}" for b in self.blockers)
            props["Blockers"] = {"rich_text": [{"text": {"content": bl_text}}]}
        if self.recommended_next_directive:
            props["Recommended Next Directive"] = {
                "rich_text": [{"text": {"content": self.recommended_next_directive}}]
            }
        return props

    def to_markdown_body(self) -> str:
        lines: list[str] = [
            f"## Handoff Report: Cycle {self.cycle_number}",
            "",
            "### Previous Cycle Summary",
            self.previous_cycle_summary or "_Not yet populated._",
            "",
            "### Acceptance Criteria Status",
            "| Criterion | Status | Notes |",
            "|-----------|--------|-------|",
        ]
        for entry in self.acceptance_criteria_status:
            lines.append(f"| {entry.criterion} | {entry.status} | {entry.notes} |")
        lines += [
            "",
            "### Code Review Summary",
            self.code_review_summary or "_Not yet populated._",
            "",
            "### Blockers",
        ]
        if self.blockers:
            lines.extend(f"- {b}" for b in self.blockers)
        else:
            lines.append("None identified")
        lines += ["", "### Decision Points for Next Cycle"]
        if self.decision_points:
            lines.extend(f"- {dp}" for dp in self.decision_points)
        else:
            lines.append("None identified")
        lines += [
            "",
            "### Recommended Next Directive",
            self.recommended_next_directive or "_Not yet determined._",
            "",
            "### Context for Computer",
            self.context_for_computer or "_Not yet populated._",
        ]
        return "\n".join(lines)


# ── Development Log database ──────────────────────────────────────────────────


class DevelopmentLogEntry(BaseModel):
    """An append-only audit trail entry for the Jarvis Development Log."""

    notion_page_id: Optional[str] = Field(default=None)
    title: str = Field(..., description="[{agent}] {action} format")
    timestamp: Optional[datetime] = Field(default=None)
    agent: LogAgent
    action_type: ActionType
    cycle_number: int = Field(..., ge=1)
    target_repo: str = Field(default="repo-skeletor")
    related_spec_id: Optional[str] = Field(default=None)
    related_handoff_id: Optional[str] = Field(default=None)
    input_summary: Optional[str] = Field(default=None)
    output_summary: Optional[str] = Field(default=None)
    error_details: Optional[str] = Field(default=None)
    duration_seconds: Optional[float] = Field(default=None)

    def to_notion_properties(self) -> dict:
        props: dict = {
            "Title": {"title": [{"text": {"content": self.title}}]},
            "Agent": {"select": {"name": self.agent.value}},
            "Action Type": {"select": {"name": self.action_type.value}},
            "Cycle Number": {"number": self.cycle_number},
            "Target Repo": {"select": {"name": self.target_repo}},
        }
        if self.input_summary:
            props["Input Summary"] = {
                "rich_text": [{"text": {"content": self.input_summary[:2000]}}]
            }
        if self.output_summary:
            props["Output Summary"] = {
                "rich_text": [{"text": {"content": self.output_summary[:2000]}}]
            }
        if self.error_details:
            props["Error Details"] = {
                "rich_text": [{"text": {"content": self.error_details[:2000]}}]
            }
        if self.duration_seconds is not None:
            props["Duration (seconds)"] = {"number": self.duration_seconds}
        return props
