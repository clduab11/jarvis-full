"""Tests for the Status Compiler Agent."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from jarvis.agents.status_compiler import StatusCompilerAgent
from jarvis.schemas.database_models import SpecStatus


def _make_notion_mock():
    notion = MagicMock()
    notion.query_specs_by_status = MagicMock(return_value=[])
    notion.update_spec_status = MagicMock()
    notion.update_spec_pr = MagicMock()
    notion.add_comment_to_page = MagicMock()
    notion.log_entry = MagicMock()
    return notion


def _make_linear_mock(state: str = "In Progress", updated_minutes_ago: int = 60,
                      pr_url: str = "") -> MagicMock:
    linear = MagicMock()
    updated_at = (
        datetime.now(timezone.utc) - timedelta(minutes=updated_minutes_ago)
    ).isoformat().replace("+00:00", "Z")
    nodes = [{"url": pr_url}] if pr_url else []
    linear.get_issue = MagicMock(return_value={
        "id": "issue-abc",
        "identifier": "SKEL-1",
        "state": {"name": state},
        "url": "https://linear.app/issue/SKEL-1",
        "updatedAt": updated_at,
        "attachments": {"nodes": nodes},
    })
    return linear


def _make_spec_page(page_id: str = "page-1", linear_issue_id: str = "issue-abc",
                    title: str = "My Spec", cycle: int = 1) -> dict:
    return {
        "id": page_id,
        "properties": {
            "Title": {"title": [{"plain_text": title}]},
            "Linear Issue ID": {"rich_text": [{"plain_text": linear_issue_id}]},
            "Cycle Number": {"number": cycle},
        },
    }


class TestStatusCompilerAgent:
    def test_empty_run_returns_empty_list(self):
        notion = _make_notion_mock()
        linear = _make_linear_mock()
        agent = StatusCompilerAgent(notion, linear)
        result = agent.run()
        assert result == []

    def test_done_state_updates_spec_to_implemented(self):
        notion = _make_notion_mock()
        notion.query_specs_by_status.return_value = [_make_spec_page()]
        linear = _make_linear_mock(state="Done")
        agent = StatusCompilerAgent(notion, linear)
        agent.run()
        notion.update_spec_status.assert_called_once_with("page-1", SpecStatus.IMPLEMENTED)

    def test_done_state_with_pr_updates_pr_url(self):
        notion = _make_notion_mock()
        notion.query_specs_by_status.return_value = [_make_spec_page()]
        pr = "https://github.com/clduab11/repo-skeletor/pull/42"
        linear = _make_linear_mock(state="Done", pr_url=pr)
        agent = StatusCompilerAgent(notion, linear)
        agent.run()
        notion.update_spec_pr.assert_called_once_with("page-1", pr)

    def test_cancelled_state_archives_spec(self):
        notion = _make_notion_mock()
        notion.query_specs_by_status.return_value = [_make_spec_page()]
        linear = _make_linear_mock(state="Cancelled")
        agent = StatusCompilerAgent(notion, linear)
        agent.run()
        notion.update_spec_status.assert_called_once_with("page-1", SpecStatus.ARCHIVED)

    def test_stall_detection_adds_comment(self):
        notion = _make_notion_mock()
        notion.query_specs_by_status.return_value = [_make_spec_page()]
        # Updated 30 hours ago — exceeds the default 24h threshold
        linear = _make_linear_mock(state="In Progress", updated_minutes_ago=30 * 60)
        agent = StatusCompilerAgent(notion, linear, stall_threshold_hours=24)
        agent.run()
        notion.add_comment_to_page.assert_called_once()
        comment = notion.add_comment_to_page.call_args[0][1]
        assert "idle" in comment.lower() or "stall" in comment.lower()

    def test_no_stall_when_recently_updated(self):
        notion = _make_notion_mock()
        notion.query_specs_by_status.return_value = [_make_spec_page()]
        # Updated 1 hour ago — within threshold
        linear = _make_linear_mock(state="In Progress", updated_minutes_ago=60)
        agent = StatusCompilerAgent(notion, linear, stall_threshold_hours=24)
        agent.run()
        notion.add_comment_to_page.assert_not_called()

    def test_missing_linear_issue_id_skips_page(self):
        notion = _make_notion_mock()
        page = {
            "id": "page-no-linear",
            "properties": {
                "Title": {"title": [{"plain_text": "No Linear"}]},
                "Linear Issue ID": {"rich_text": []},
                "Cycle Number": {"number": 1},
            },
        }
        notion.query_specs_by_status.return_value = [page]
        linear = _make_linear_mock()
        agent = StatusCompilerAgent(notion, linear)
        agent.run()
        linear.get_issue.assert_not_called()

    def test_stall_comment_references_jarvis_not_widget_a(self):
        notion = _make_notion_mock()
        notion.query_specs_by_status.return_value = [_make_spec_page()]
        linear = _make_linear_mock(state="In Progress", updated_minutes_ago=30 * 60)
        agent = StatusCompilerAgent(notion, linear, stall_threshold_hours=24)
        agent.run()
        comment = notion.add_comment_to_page.call_args[0][1]
        assert "Jarvis" in comment
        assert "Widget-A" not in comment
        assert "widget-a" not in comment

    def test_processes_multiple_specs(self):
        notion = _make_notion_mock()
        pages = [
            _make_spec_page("p1", "issue-1", "Spec A", 1),
            _make_spec_page("p2", "issue-2", "Spec B", 2),
        ]
        notion.query_specs_by_status.return_value = pages
        linear = _make_linear_mock(state="Done")
        agent = StatusCompilerAgent(notion, linear)
        result = agent.run()
        assert len(result) == 2
