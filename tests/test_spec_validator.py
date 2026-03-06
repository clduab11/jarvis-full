"""Tests for the Spec Validator Agent."""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock, call, patch

from jarvis.agents.spec_validator import SpecValidatorAgent, ValidationResult
from jarvis.schemas.database_models import SpecStatus


def _make_valid_body() -> str:
    return """\
## Spec: My Feature

### Summary
This builds the new feature. It integrates with existing modules. It is production-ready.

### Architecture Context
Fits into src/jarvis/core/feature.py.

### Acceptance Criteria
- [ ] Module can be imported without error
- [ ] Unit tests pass with coverage ≥ 80%
- [ ] CLI command --feature works correctly

### Implementation Notes
Create src/jarvis/core/feature.py with a Feature class.
Modify src/jarvis/cli.py to add the new command.
Edge case: empty input should return default.

### Test Requirements
- [ ] Test Feature class constructor
- [ ] Test CLI --feature flag end-to-end

### File Targets
| Action | Path | Description |
|--------|------|-------------|
| CREATE | src/jarvis/core/feature.py | New feature module |
| MODIFY | src/jarvis/cli.py | Add CLI command |

### Dependencies
| Package | Version | Why |
|---------|---------|-----|
| click | 8.1.7 | CLI framework |

### Risk Factors
- Dependency conflict with existing packages; mitigation: pin version in pyproject.toml
"""


def _make_valid_props() -> dict:
    return {
        "Title": True,
        "Status": True,
        "Priority": True,
        "Target Repo": True,
        "Directive": True,
        "Cycle Number": True,
        "Estimated Complexity": True,
        "Created By": True,
    }


def _make_notion_mock():
    notion = MagicMock()
    notion.update_spec_status = MagicMock()
    notion.add_comment_to_page = MagicMock()
    notion.log_entry = MagicMock()
    notion.create_handoff = MagicMock()
    return notion


class TestSpecValidatorChecks:
    def test_valid_spec_passes(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        result = agent._run_checks(_make_valid_body(), _make_valid_props())
        assert result.passed
        assert result.failures == []

    def test_missing_section_fails(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        body = _make_valid_body().replace("### Summary\n", "")
        result = agent._run_checks(body, _make_valid_props())
        assert not result.passed
        assert any("Summary" in f for f in result.failures)

    def test_insufficient_acceptance_criteria_fails(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        body = _make_valid_body()
        # Replace criteria with only 2
        body = body.replace(
            "- [ ] Module can be imported without error\n"
            "- [ ] Unit tests pass with coverage ≥ 80%\n"
            "- [ ] CLI command --feature works correctly",
            "- [ ] Only one criterion\n- [ ] Only two criteria",
        )
        result = agent._run_checks(body, _make_valid_props())
        assert not result.passed
        assert any("Acceptance criteria" in f for f in result.failures)

    def test_missing_db_property_fails(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        props = _make_valid_props()
        props["Priority"] = None
        result = agent._run_checks(_make_valid_body(), props)
        assert not result.passed
        assert any("Priority" in f for f in result.failures)

    def test_insufficient_test_requirements_fails(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        body = _make_valid_body()
        body = body.replace(
            "- [ ] Test Feature class constructor\n- [ ] Test CLI --feature flag end-to-end",
            "- [ ] Only one test",
        )
        result = agent._run_checks(body, _make_valid_props())
        assert not result.passed

    def test_all_required_sections_missing_produces_multiple_failures(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        result = agent._run_checks("", _make_valid_props())
        assert not result.passed
        assert len(result.failures) >= 5


class TestSpecValidatorSideEffects:
    def test_valid_spec_updates_status_to_approved(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        with patch.object(agent, "_run_checks", return_value=ValidationResult(passed=True)):
            agent.validate("page-1", 1, "My Spec", _make_valid_body(), _make_valid_props())
        notion.update_spec_status.assert_called_once_with("page-1", SpecStatus.APPROVED)

    def test_valid_spec_adds_pass_comment(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        with patch.object(agent, "_run_checks", return_value=ValidationResult(passed=True)):
            agent.validate("page-1", 1, "My Spec", _make_valid_body(), _make_valid_props())
        comment_arg = notion.add_comment_to_page.call_args[0][1]
        assert "PASS" in comment_arg

    def test_valid_spec_logs_entry(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        with patch.object(agent, "_run_checks", return_value=ValidationResult(passed=True)):
            agent.validate("page-1", 1, "My Spec", _make_valid_body(), _make_valid_props())
        notion.log_entry.assert_called_once()

    def test_invalid_spec_does_not_change_status(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        with patch.object(
            agent, "_run_checks",
            return_value=ValidationResult(passed=False, failures=["Missing Summary"])
        ):
            agent.validate("page-1", 1, "My Spec", _make_valid_body(), _make_valid_props())
        notion.update_spec_status.assert_not_called()

    def test_invalid_spec_creates_handoff(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        with patch.object(
            agent, "_run_checks",
            return_value=ValidationResult(passed=False, failures=["Missing Summary"])
        ):
            agent.validate("page-1", 1, "My Spec", _make_valid_body(), _make_valid_props())
        notion.create_handoff.assert_called_once()
        handoff_arg = notion.create_handoff.call_args[0][0]
        assert "Jarvis" in handoff_arg.context_for_computer

    def test_handoff_recommended_directive_mentions_remediate(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        with patch.object(
            agent, "_run_checks",
            return_value=ValidationResult(passed=False, failures=["Missing Summary"])
        ):
            agent.validate("page-1", 1, "My Spec", _make_valid_body(), _make_valid_props())
        handoff_arg = notion.create_handoff.call_args[0][0]
        assert "Remediate" in handoff_arg.recommended_next_directive

    def test_no_widget_a_in_comments_or_handoffs(self):
        notion = _make_notion_mock()
        agent = SpecValidatorAgent(notion)
        with patch.object(
            agent, "_run_checks",
            return_value=ValidationResult(passed=False, failures=["Missing Summary"])
        ):
            agent.validate("page-1", 1, "My Spec", _make_valid_body(), _make_valid_props())
        # Check the comment
        comment = notion.add_comment_to_page.call_args[0][1]
        assert "Widget-A" not in comment
        assert "widget-a" not in comment
        # Check the handoff
        handoff = notion.create_handoff.call_args[0][0]
        handoff_body = handoff.to_markdown_body()
        assert "Widget-A" not in handoff_body
        assert "widget-a" not in handoff_body
