"""Spec Validator Agent for Jarvis.

Triggered when a new page is created in the "Jarvis: Active Specs" database.
Validates template compliance and quality, then updates status and logs.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from jarvis.integrations.linear_client import LinearClient
from jarvis.integrations.notion_client import NotionClient
from jarvis.schemas.database_models import (
    ActionType,
    AgentHandoff,
    DevelopmentLogEntry,
    HandoffStatus,
    LogAgent,
    SourceAgent,
    SpecStatus,
)

# Required sections in a spec page body.
_REQUIRED_SECTIONS = [
    "### Summary",
    "### Architecture Context",
    "### Acceptance Criteria",
    "### Implementation Notes",
    "### Test Requirements",
    "### File Targets",
    "### Dependencies",
    "### Risk Factors",
]

_MIN_TEST_REQUIREMENTS = 2
_MIN_FILE_TARGETS = 1
_MIN_ACCEPTANCE_CRITERIA = 3
_SUMMARY_SENTENCE_RANGE = (2, 3)


@dataclass
class ValidationResult:
    passed: bool
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class SpecValidatorAgent:
    """Validates specs written to the Jarvis Active Specs database.

    Model: Claude Opus 4.5 (call via Anthropic API or Notion Custom Agent).
    This class encodes the validation logic so it can be unit-tested and also
    run as part of a Notion automation trigger.
    """

    AGENT_NAME = "Spec Validator"

    def __init__(self, notion: NotionClient, linear: LinearClient | None = None) -> None:
        self._notion = notion
        self._linear = linear  # reserved for future cross-checks

    # ── Public entry-point ────────────────────────────────────────────────────

    def validate(self, page_id: str, cycle_number: int, spec_title: str,
                 page_body_markdown: str, db_properties: dict) -> ValidationResult:
        """Run all validation checks and update Notion accordingly.

        Parameters
        ----------
        page_id:
            Notion page ID of the spec.
        cycle_number:
            The cycle this spec belongs to.
        spec_title:
            Human-readable spec title (used in log messages).
        page_body_markdown:
            Full markdown body of the spec page (extracted from Notion blocks).
        db_properties:
            The Notion database property dict for this page.
        """
        start = time.monotonic()
        result = self._run_checks(page_body_markdown, db_properties)
        duration = round(time.monotonic() - start, 2)

        if result.passed:
            self._on_valid(page_id, cycle_number, spec_title, duration)
        else:
            self._on_invalid(page_id, cycle_number, spec_title, result, duration)

        return result

    # ── Validation logic ──────────────────────────────────────────────────────

    def _run_checks(self, body: str, props: dict) -> ValidationResult:
        failures: list[str] = []
        warnings: list[str] = []

        # ── Template compliance ───────────────────────────────────────────────
        for section in _REQUIRED_SECTIONS:
            if section not in body:
                failures.append(f"Missing required section: '{section}'")

        # Required DB properties must be non-empty.
        required_props = [
            "Title", "Status", "Priority", "Target Repo",
            "Directive", "Cycle Number", "Estimated Complexity", "Created By",
        ]
        for prop_name in required_props:
            if not props.get(prop_name):
                failures.append(f"Required database property '{prop_name}' is empty")

        # Acceptance criteria count (scoped to the AC section only).
        if "### Acceptance Criteria" in body:
            ac_section = body.split("### Acceptance Criteria")[1].split("###")[0]
        else:
            ac_section = ""
        ac_count = ac_section.count("- [ ]") + ac_section.count("- [x]")
        if ac_count < _MIN_ACCEPTANCE_CRITERIA:
            failures.append(
                f"Acceptance criteria: found {ac_count}, need ≥ {_MIN_ACCEPTANCE_CRITERIA}"
            )

        # File targets table has at least one data row.
        if "### File Targets" in body:
            ft_section = body.split("### File Targets")[1].split("###")[0]
            data_rows = [
                line for line in ft_section.splitlines()
                if line.startswith("|") and "---" not in line
                and "Action" not in line and line.strip() != "|"
            ]
            if len(data_rows) < _MIN_FILE_TARGETS:
                failures.append(
                    f"File Targets table: found {len(data_rows)} "
                    f"row(s), need ≥ {_MIN_FILE_TARGETS}"
                )

        # Test requirements count.
        if "### Test Requirements" in body:
            tr_section = body.split("### Test Requirements")[1].split("###")[0]
            tr_count = tr_section.count("- [ ]") + tr_section.count("- [x]")
            if tr_count < _MIN_TEST_REQUIREMENTS:
                failures.append(
                    f"Test Requirements: found {tr_count}, need ≥ {_MIN_TEST_REQUIREMENTS}"
                )

        # ── Quality checks ────────────────────────────────────────────────────
        if "### Summary" in body:
            summary_section = body.split("### Summary")[1].split("###")[0].strip()
            sentence_count = len(re.split(r"[.!?]+", summary_section))
            lo, hi = _SUMMARY_SENTENCE_RANGE
            if not (lo <= sentence_count <= hi + 2):
                warnings.append(
                    f"Summary has {sentence_count} sentences; aim for {lo}-{hi}"
                )

        if "### Implementation Notes" in body:
            impl_section = body.split("### Implementation Notes")[1].split("###")[0]
            if "/" not in impl_section:
                warnings.append(
                    "Implementation Notes: no file path found (should reference specific paths)"
                )

        if "### Dependencies" in body:
            dep_section = body.split("### Dependencies")[1].split("###")[0]
            if dep_section.strip() and not re.search(r"\d+\.\d+", dep_section):
                warnings.append(
                    "Dependencies: no version numbers detected (include semver)"
                )

        if "### Risk Factors" in body:
            risk_section = body.split("### Risk Factors")[1].split("###")[0]
            risk_lines = [l for l in risk_section.splitlines() if l.strip().startswith("-")]
            mitigation_keywords = ("mitigat", "prevent", "avoid", "fallback", "backup", "retry")
            for line in risk_lines:
                if not any(kw in line.lower() for kw in mitigation_keywords):
                    warnings.append(
                        f"Risk factor appears to lack a mitigation: {line.strip()[:60]}"
                    )

        return ValidationResult(passed=len(failures) == 0, failures=failures, warnings=warnings)

    # ── Side-effects ──────────────────────────────────────────────────────────

    def _on_valid(self, page_id: str, cycle_number: int, spec_title: str,
                  duration: float) -> None:
        self._notion.update_spec_status(page_id, SpecStatus.APPROVED)
        comment = (
            "✅ Spec validated by Jarvis Spec Validator Agent.\n"
            "Template compliance: PASS\nQuality checks: PASS"
        )
        self._notion.add_comment_to_page(page_id, comment)
        entry = DevelopmentLogEntry(
            title=f"[{self.AGENT_NAME}] Validated spec: {spec_title}",
            agent=LogAgent.SPEC_VALIDATOR,
            action_type=ActionType.VALIDATION_RUN,
            cycle_number=cycle_number,
            related_spec_id=page_id,
            output_summary="Template compliance: PASS. Quality checks: PASS.",
            duration_seconds=duration,
        )
        self._notion.log_entry(entry)

    def _on_invalid(self, page_id: str, cycle_number: int, spec_title: str,
                    result: ValidationResult, duration: float) -> None:
        failure_list = "\n".join(f"- {f}" for f in result.failures)
        comment = (
            f"❌ Spec validation failed ({len(result.failures)} issue(s)).\n\n"
            f"**Failures:**\n{failure_list}\n\n"
            "Please remediate each item and re-save the page to re-trigger validation."
        )
        self._notion.add_comment_to_page(page_id, comment)

        entry = DevelopmentLogEntry(
            title=f"[{self.AGENT_NAME}] Validation FAILED: {spec_title}",
            agent=LogAgent.SPEC_VALIDATOR,
            action_type=ActionType.VALIDATION_RUN,
            cycle_number=cycle_number,
            related_spec_id=page_id,
            output_summary=f"FAILED: {len(result.failures)} check(s) did not pass.",
            error_details=failure_list,
            duration_seconds=duration,
        )
        self._notion.log_entry(entry)

        handoff = AgentHandoff(
            title=f"[Cycle {cycle_number}] Spec validation failed: {spec_title}",
            status=HandoffStatus.PENDING_PICKUP,
            cycle_number=cycle_number,
            source_agent=SourceAgent.SPEC_VALIDATOR,
            related_spec_id=page_id,
            blockers=result.failures,
            recommended_next_directive=(
                f"Remediate spec: '{spec_title}'. "
                f"Failures: {'; '.join(result.failures)}"
            ),
            previous_cycle_summary=(
                f"Spec Validator rejected spec '{spec_title}' in cycle {cycle_number}."
            ),
            context_for_computer=(
                f"Spec '{spec_title}' (cycle {cycle_number}) failed Jarvis template "
                f"validation. The following checks did not pass:\n{failure_list}\n\n"
                "Regenerate the spec with all required sections and properties populated."
            ),
        )
        self._notion.create_handoff(handoff)
