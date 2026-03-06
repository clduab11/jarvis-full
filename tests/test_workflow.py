"""Tests for the Jarvis core workflow."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from jarvis.core.workflow import JarvisWorkflow, LoopDecision
from jarvis.schemas.database_models import (
    AcceptanceCriterion,
    ActiveSpec,
    Complexity,
    FileTarget,
    HandoffStatus,
    Priority,
    SpecStatus,
    TestRequirement,
)


def _make_workflow() -> tuple[JarvisWorkflow, MagicMock, MagicMock]:
    notion = MagicMock()
    linear = MagicMock()
    workflow = JarvisWorkflow(
        notion=notion,
        linear=linear,
        target_repo="repo-skeletor",
        github_url="https://github.com/clduab11/repo-skeletor",
        notion_workspace_id="workspace-abc",
    )
    return workflow, notion, linear


def _make_spec(**kwargs) -> ActiveSpec:
    defaults = dict(
        title="Build CLI Parser",
        priority=Priority.P1,
        directive="Build the CLI argument parser",
        cycle_number=1,
        estimated_complexity=Complexity.M,
        summary="This builds the CLI parser. It handles all flags. It is tested.",
        architecture_context="Extends src/jarvis/cli.py.",
        acceptance_criteria=[
            AcceptanceCriterion(text="--help flag works"),
            AcceptanceCriterion(text="--intent flag accepts strings"),
            AcceptanceCriterion(text="Invalid flags print error"),
        ],
        implementation_notes="Modify src/jarvis/cli.py.",
        test_requirements=[
            TestRequirement(text="Test --help output"),
            TestRequirement(text="Test --intent parsing"),
        ],
        file_targets=[FileTarget(action="MODIFY", path="src/jarvis/cli.py",
                                 description="Add argument parsing")],
    )
    defaults.update(kwargs)
    return ActiveSpec(**defaults)


class TestResearchPromptBuilder:
    def test_returns_non_empty_string(self):
        workflow, _, _ = _make_workflow()
        prompt = workflow.build_research_prompt("Build CLI parser", cycle_number=1)
        assert isinstance(prompt, str) and len(prompt) > 50

    def test_contains_jarvis_branding(self):
        workflow, _, _ = _make_workflow()
        prompt = workflow.build_research_prompt("Build CLI parser")
        assert "Jarvis" in prompt

    def test_no_widget_a_references(self):
        workflow, _, _ = _make_workflow()
        prompt = workflow.build_research_prompt("Build CLI parser")
        assert "Widget-A" not in prompt
        assert "widget-a" not in prompt

    def test_contains_target_repo(self):
        workflow, _, _ = _make_workflow()
        prompt = workflow.build_research_prompt("Build CLI parser")
        assert "repo-skeletor" in prompt

    def test_uses_jarvis_mem0_key_prefix(self):
        workflow, _, _ = _make_workflow()
        prompt = workflow.build_research_prompt("Build CLI parser")
        assert "jarvis/" in prompt
        assert "widget-a/" not in prompt


class TestSpecPromptBuilder:
    def test_returns_non_empty_string(self):
        workflow, _, _ = _make_workflow()
        prompt = workflow.build_spec_prompt("Build CLI parser", "## Research\n...", 1)
        assert isinstance(prompt, str) and len(prompt) > 50

    def test_contains_jarvis_database_name(self):
        workflow, _, _ = _make_workflow()
        prompt = workflow.build_spec_prompt("Build CLI parser", "## Research\n...", 1)
        assert "Jarvis: Active Specs" in prompt

    def test_no_widget_a_references(self):
        workflow, _, _ = _make_workflow()
        prompt = workflow.build_spec_prompt("Build CLI parser", "## Research\n...", 1)
        assert "Widget-A" not in prompt
        assert "widget-a" not in prompt


class TestLinearIssuePromptBuilder:
    def test_returns_non_empty_string(self):
        workflow, _, _ = _make_workflow()
        spec = _make_spec(notion_page_id="page-1")
        prompt = workflow.build_linear_issue_prompt(spec, "https://notion.so/page-1")
        assert isinstance(prompt, str) and len(prompt) > 50

    def test_title_uses_jarvis_tag(self):
        workflow, _, _ = _make_workflow()
        spec = _make_spec(notion_page_id="page-1")
        prompt = workflow.build_linear_issue_prompt(spec, "https://notion.so/page-1")
        assert "[Jarvis]" in prompt

    def test_no_widget_a_references(self):
        workflow, _, _ = _make_workflow()
        spec = _make_spec(notion_page_id="page-1")
        prompt = workflow.build_linear_issue_prompt(spec, "https://notion.so/page-1")
        assert "Widget-A" not in prompt
        assert "widget-a" not in prompt


class TestCreateLinearIssue:
    def test_creates_issue_and_backlinks_notion(self):
        workflow, notion, linear = _make_workflow()
        linear.create_issue.return_value = {
            "id": "issue-xyz",
            "url": "https://linear.app/team/SKEL-1",
            "identifier": "SKEL-1",
        }
        spec = _make_spec(notion_page_id="page-1")
        issue = workflow.create_linear_issue(spec, "https://notion.so/page-1")
        assert issue["id"] == "issue-xyz"
        notion.update_spec_linear_issue.assert_called_once_with(
            "page-1", "issue-xyz", "https://linear.app/team/SKEL-1"
        )
        assert spec.linear_issue_id == "issue-xyz"

    def test_raises_if_no_notion_page_id(self):
        workflow, _, _ = _make_workflow()
        spec = _make_spec()  # no notion_page_id
        with pytest.raises(ValueError, match="notion_page_id"):
            workflow.create_linear_issue(spec, "https://notion.so/page-1")


class TestLoopEvaluateHandoff:
    def test_no_pending_handoff_returns_human_input(self):
        workflow, notion, _ = _make_workflow()
        notion.get_latest_pending_handoff.return_value = None
        eval_ = workflow.evaluate_handoff()
        assert eval_.decision == LoopDecision.NEEDS_HUMAN_INPUT

    def test_blockers_present_returns_human_input(self):
        workflow, notion, _ = _make_workflow()
        notion.get_latest_pending_handoff.return_value = {
            "id": "handoff-1",
            "properties": {
                "Blockers": {"rich_text": [{"plain_text": "API key missing"}]},
                "Recommended Next Directive": {"rich_text": []},
                "Related Spec": {"relation": []},
            },
        }
        eval_ = workflow.evaluate_handoff()
        assert eval_.decision == LoopDecision.NEEDS_HUMAN_INPUT
        assert "API key missing" in eval_.rationale

    def test_implemented_spec_proceeds_research(self):
        workflow, notion, _ = _make_workflow()
        notion.get_latest_pending_handoff.return_value = {
            "id": "handoff-1",
            "properties": {
                "Blockers": {"rich_text": []},
                "Recommended Next Directive": {"rich_text": [{"plain_text": "Build next"}]},
                "Related Spec": {"relation": [{"id": "spec-1"}]},
            },
        }
        notion.get_page.return_value = {
            "id": "spec-1",
            "properties": {
                "Status": {"select": {"name": SpecStatus.IMPLEMENTED.value}},
            },
        }
        eval_ = workflow.evaluate_handoff()
        assert eval_.decision == LoopDecision.PROCEED_RESEARCH

    def test_failed_spec_triggers_remediation(self):
        workflow, notion, _ = _make_workflow()
        notion.get_latest_pending_handoff.return_value = {
            "id": "handoff-1",
            "properties": {
                "Blockers": {"rich_text": []},
                "Recommended Next Directive": {"rich_text": []},
                "Related Spec": {"relation": [{"id": "spec-1"}]},
            },
        }
        notion.get_page.return_value = {
            "id": "spec-1",
            "properties": {
                "Status": {"select": {"name": SpecStatus.FAILED.value}},
            },
        }
        eval_ = workflow.evaluate_handoff()
        assert eval_.decision == LoopDecision.REMEDIATION_SPEC

    def test_handoff_status_updated_to_in_progress(self):
        workflow, notion, _ = _make_workflow()
        notion.get_latest_pending_handoff.return_value = {
            "id": "handoff-1",
            "properties": {
                "Blockers": {"rich_text": []},
                "Recommended Next Directive": {"rich_text": []},
                "Related Spec": {"relation": []},
            },
        }
        workflow.evaluate_handoff()
        notion.update_handoff_status.assert_called_once_with(
            "handoff-1", HandoffStatus.IN_PROGRESS
        )
