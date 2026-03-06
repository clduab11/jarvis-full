"""Tests for Jarvis database schema models."""

from __future__ import annotations

import pytest

from jarvis.schemas.database_models import (
    AcceptanceCriterion,
    ActionType,
    ActiveSpec,
    AgentHandoff,
    Complexity,
    DevelopmentLogEntry,
    FileTarget,
    HandoffStatus,
    LogAgent,
    Priority,
    SourceAgent,
    SpecStatus,
    TestRequirement,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _minimal_spec(**kwargs) -> ActiveSpec:
    defaults = dict(
        title="Test Spec Title",
        priority=Priority.P1,
        directive="Build the test module",
        cycle_number=1,
        estimated_complexity=Complexity.S,
        summary="This is the first sentence. This is the second sentence.",
        architecture_context="Fits into src/jarvis/core.",
        acceptance_criteria=[
            AcceptanceCriterion(text="Unit tests pass"),
            AcceptanceCriterion(text="Linter passes"),
            AcceptanceCriterion(text="Module importable"),
        ],
        implementation_notes="Create src/jarvis/core/new_module.py.",
        test_requirements=[
            TestRequirement(text="Test that module imports without error"),
            TestRequirement(text="Test main function returns correct value"),
        ],
        file_targets=[FileTarget(action="CREATE", path="src/jarvis/core/new_module.py",
                                 description="New module")],
    )
    defaults.update(kwargs)
    return ActiveSpec(**defaults)


# ── ActiveSpec ─────────────────────────────────────────────────────────────────

class TestActiveSpec:
    def test_create_minimal_spec(self):
        spec = _minimal_spec()
        assert spec.title == "Test Spec Title"
        assert spec.status == SpecStatus.DRAFT
        assert spec.cycle_number == 1

    def test_title_max_length(self):
        with pytest.raises(Exception):
            _minimal_spec(title="x" * 81)

    def test_acceptance_criteria_minimum(self):
        with pytest.raises(Exception):
            _minimal_spec(
                acceptance_criteria=[
                    AcceptanceCriterion(text="Only one criterion"),
                    AcceptanceCriterion(text="Two criteria"),
                ]
            )

    def test_test_requirements_minimum(self):
        with pytest.raises(Exception):
            _minimal_spec(
                test_requirements=[TestRequirement(text="Only one test")]
            )

    def test_to_notion_properties_has_required_keys(self):
        spec = _minimal_spec()
        props = spec.to_notion_properties()
        for key in ("Title", "Status", "Priority", "Target Repo", "Directive",
                    "Cycle Number", "Estimated Complexity", "Created By"):
            assert key in props, f"Missing property: {key}"

    def test_to_notion_properties_linear_optional(self):
        spec = _minimal_spec()
        props = spec.to_notion_properties()
        assert "Linear Issue ID" not in props
        assert "Linear Issue URL" not in props

    def test_to_notion_properties_linear_present_when_set(self):
        spec = _minimal_spec(linear_issue_id="LIN-123")
        props = spec.to_notion_properties()
        assert "Linear Issue ID" in props

    def test_to_markdown_body_contains_all_sections(self):
        spec = _minimal_spec()
        body = spec.to_markdown_body()
        for section in ("### Summary", "### Architecture Context",
                        "### Acceptance Criteria", "### Implementation Notes",
                        "### Test Requirements", "### File Targets"):
            assert section in body, f"Missing section: {section}"

    def test_to_markdown_body_contains_title(self):
        spec = _minimal_spec()
        body = spec.to_markdown_body()
        assert "## Spec: Test Spec Title" in body

    def test_to_markdown_body_acceptance_criteria_unchecked(self):
        spec = _minimal_spec()
        body = spec.to_markdown_body()
        assert "- [ ] Unit tests pass" in body

    def test_to_markdown_body_acceptance_criteria_checked_when_met(self):
        spec = _minimal_spec(
            acceptance_criteria=[
                AcceptanceCriterion(text="Done criterion", met=True),
                AcceptanceCriterion(text="Undone criterion", met=False),
                AcceptanceCriterion(text="Another undone"),
            ]
        )
        body = spec.to_markdown_body()
        assert "- [x] Done criterion" in body
        assert "- [ ] Undone criterion" in body

    def test_no_widget_a_references_in_notion_properties(self):
        """Ensure all Notion property values are Jarvis-branded, not Widget-A."""
        spec = _minimal_spec()
        props = spec.to_notion_properties()
        all_values = str(props)
        assert "widget-a" not in all_values.lower()
        assert "Widget-A" not in all_values


# ── AgentHandoff ──────────────────────────────────────────────────────────────

class TestAgentHandoff:
    def _minimal_handoff(self, **kwargs) -> AgentHandoff:
        defaults = dict(
            title="[Cycle 1] Test handoff",
            cycle_number=1,
            source_agent=SourceAgent.HANDOFF_COMPOSER,
        )
        defaults.update(kwargs)
        return AgentHandoff(**defaults)

    def test_create_minimal_handoff(self):
        h = self._minimal_handoff()
        assert h.status == HandoffStatus.PENDING_PICKUP
        assert h.source_agent == SourceAgent.HANDOFF_COMPOSER

    def test_to_notion_properties_has_required_keys(self):
        h = self._minimal_handoff()
        props = h.to_notion_properties()
        for key in ("Title", "Status", "Cycle Number", "Source Agent", "Target Repo"):
            assert key in props, f"Missing: {key}"

    def test_to_markdown_body_has_all_sections(self):
        h = self._minimal_handoff()
        body = h.to_markdown_body()
        for section in (
            "## Handoff Report",
            "### Previous Cycle Summary",
            "### Acceptance Criteria Status",
            "### Code Review Summary",
            "### Blockers",
            "### Decision Points",
            "### Recommended Next Directive",
            "### Context for Computer",
        ):
            assert section in body, f"Missing: {section}"

    def test_blockers_rendered_in_body(self):
        h = self._minimal_handoff(blockers=["API key missing", "DB schema mismatch"])
        body = h.to_markdown_body()
        assert "API key missing" in body
        assert "DB schema mismatch" in body

    def test_no_blockers_shows_none_identified(self):
        h = self._minimal_handoff()
        body = h.to_markdown_body()
        assert "None identified" in body

    def test_no_widget_a_in_notion_properties(self):
        h = self._minimal_handoff()
        all_values = str(h.to_notion_properties())
        assert "widget-a" not in all_values.lower()
        assert "Widget-A" not in all_values


# ── DevelopmentLogEntry ───────────────────────────────────────────────────────

class TestDevelopmentLogEntry:
    def test_create_log_entry(self):
        entry = DevelopmentLogEntry(
            title="[Spec Validator] Validated spec: My Spec",
            agent=LogAgent.SPEC_VALIDATOR,
            action_type=ActionType.VALIDATION_RUN,
            cycle_number=1,
        )
        assert entry.cycle_number == 1
        assert entry.agent == LogAgent.SPEC_VALIDATOR

    def test_to_notion_properties(self):
        entry = DevelopmentLogEntry(
            title="[Status Compiler] State → Done: My Spec",
            agent=LogAgent.STATUS_COMPILER,
            action_type=ActionType.STATUS_UPDATE,
            cycle_number=2,
            output_summary="Moved to Done.",
            duration_seconds=1.5,
        )
        props = entry.to_notion_properties()
        assert props["Duration (seconds)"]["number"] == 1.5
        assert "Output Summary" in props

    def test_input_summary_truncated_at_2000(self):
        long_text = "x" * 3000
        entry = DevelopmentLogEntry(
            title="[Handoff Composer] Long log",
            agent=LogAgent.HANDOFF_COMPOSER,
            action_type=ActionType.HANDOFF_COMPOSED,
            cycle_number=1,
            input_summary=long_text,
        )
        props = entry.to_notion_properties()
        rich_text = props["Input Summary"]["rich_text"][0]["text"]["content"]
        assert len(rich_text) <= 2000

    def test_no_widget_a_references(self):
        entry = DevelopmentLogEntry(
            title="[Spec Validator] Validated spec: My Spec",
            agent=LogAgent.SPEC_VALIDATOR,
            action_type=ActionType.VALIDATION_RUN,
            cycle_number=1,
        )
        all_values = str(entry.to_notion_properties())
        assert "widget-a" not in all_values.lower()
        assert "Widget-A" not in all_values
