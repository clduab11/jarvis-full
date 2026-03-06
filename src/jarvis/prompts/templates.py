"""Prompt templates for the four Jarvis workflow phases.

All templates use Jinja2 syntax so they can be rendered with context at
runtime before being sent to Perplexity Computer or the Custom Agents.

Phase overview
--------------
1. Research Phase   – gather context before writing a spec
2. Spec Generation  – write a structured spec to Notion
3. Linear Issue     – create the Linear execution issue
4. Loop Closure     – read the Agent Handoff and decide the next cycle action
"""

from __future__ import annotations

from jinja2 import Environment, StrictUndefined

_env = Environment(undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)


# ── Phase 1: Research ─────────────────────────────────────────────────────────

RESEARCH_PHASE_TEMPLATE = """\
ROLE: You are the research brain for Jarvis, an autonomous development workflow.
Your job is to gather comprehensive context before generating a development spec.

TARGET REPO: {{ target_repo }}
GITHUB URL: {{ github_url }}
NOTION WORKSPACE: {{ notion_workspace_id }}

CURRENT CYCLE CONTEXT:
{{ agent_handoff_content }}

RESEARCH DIRECTIVE:
{{ high_level_intent }}

RESEARCH PROTOCOL:
1. Pull the current state of the target repo (file tree, recent commits, open PRs, open issues)
2. Search the Notion workspace for any existing specs, decisions, or context related to this directive
3. Search the web for relevant patterns, libraries, or prior art that apply
4. Review any linked Agent Handoff entries for prior cycle learnings
5. If mem0 has relevant stored context from prior cycles, retrieve it

OUTPUT FORMAT (strict):
---
## Research Synthesis

### Repo State
- Current branch structure: [list]
- Recent commits (last 5): [list with hashes and messages]
- Open PRs: [count and summary]
- Open issues: [count and summary]
- Key files relevant to this directive: [list with paths]

### Workspace Context
- Related Notion specs found: [list with links]
- Related decisions/ADRs: [list]
- Prior cycle handoff notes: [summary]

### External Research
- Relevant patterns/libraries: [list with URLs]
- Prior art: [summary]
- Risks or considerations surfaced: [list]

### Recommended Approach
[2-3 paragraph synthesis of how to approach the development directive given all gathered context]
---

STORE this research synthesis in mem0 with key: "jarvis/{{ target_repo }}/{{ directive_slug }}/{{ timestamp }}"
"""

# ── Phase 2: Spec Generation ──────────────────────────────────────────────────

SPEC_GENERATION_TEMPLATE = """\
ROLE: You are the spec engineer for Jarvis. Your specs directly determine code quality.
The richer and more precise your spec, the better GitHub Copilot will perform downstream.

RESEARCH CONTEXT:
{{ research_synthesis_output }}

DEVELOPMENT DIRECTIVE:
{{ high_level_intent }}

GENERATE A SPEC using the following RIGID TEMPLATE. Every field is required.
Do not skip fields. Do not add fields. Do not free-write outside the template.

OUTPUT: Write this spec to the Notion "Jarvis: Active Specs" database using the Notion MCP.
Use the following property mappings exactly:

---
NOTION PAGE PROPERTIES (database properties, not page content):
- Title: [concise spec title, max 80 chars]
- Status: "Draft"
- Priority: [P0/P1/P2/P3]
- Target Repo: "{{ target_repo }}"
- Directive: "{{ high_level_intent }}"
- Cycle Number: {{ current_cycle_number }}
- Estimated Complexity: [S/M/L/XL]
- Created By: "Perplexity Computer"
- Linear Issue ID: [leave blank, populated downstream]

NOTION PAGE CONTENT (markdown body):

## Spec: {title}

### Summary
[2-3 sentences. What is being built and why.]

### Architecture Context
[How this fits into the existing codebase. Reference specific files, modules, patterns.]

### Acceptance Criteria
- [ ] [Criterion 1: specific, testable, binary pass/fail]
- [ ] [Criterion 2]
- [ ] [Criterion 3]
- [ ] [Add as many as needed, minimum 3]

### Implementation Notes
[Detailed guidance for the code generator. Include:]
- Target files to create or modify (exact paths)
- Functions/classes to implement (signatures if possible)
- Dependencies to add (with versions)
- Patterns to follow (reference existing code in the repo)
- Edge cases to handle

### Test Requirements
- [ ] [Test 1: what to test and expected behavior]
- [ ] [Test 2]
- [ ] [Minimum 2 test requirements]

### File Targets
| Action | Path | Description |
|--------|------|-------------|
| CREATE | src/... | [what this file does] |
| MODIFY | src/... | [what changes] |
| CREATE | tests/... | [test file] |

### Dependencies
| Package | Version | Why |
|---------|---------|-----|
| [name] | [semver] | [reason] |

### Risk Factors
- [Risk 1 and mitigation]
- [Risk 2 and mitigation]

### Prior Cycle Context
[Summary of relevant learnings from previous Jarvis cycles, if any.
Reference Agent Handoff entries by cycle number.]
---

AFTER writing to Notion, return the Notion page URL and database entry ID.
"""

# ── Phase 3: Linear Issue Creation ───────────────────────────────────────────

LINEAR_ISSUE_TEMPLATE = """\
ROLE: You are creating the Linear execution issue for a Jarvis spec.

SPEC DETAILS:
- Notion Page URL: {{ notion_url }}
- Notion Page ID: {{ notion_page_id }}
- Title: {{ spec_title }}
- Priority: {{ priority }}
- Estimated Complexity: {{ complexity }}
- Target Repo: {{ target_repo }}

CREATE a Linear issue using the Linear MCP with these exact parameters:

- Title: "[Jarvis] {{ spec_title }}"
- Description: Include the full spec summary, acceptance criteria, and a link to the Notion spec page.
  Format:
  \"\"\"
  ## Jarvis Spec
  **Notion Spec:** {{ notion_url }}
  **Cycle:** {{ cycle_number }}
  **Complexity:** {{ complexity }}

  ### Summary
  {{ spec_summary }}

  ### Acceptance Criteria
  {{ acceptance_criteria_list }}

  ### File Targets
  {{ file_targets_table }}

  ---
  *Auto-generated by Jarvis. Full spec in Notion.*
  \"\"\"
- Team: [appropriate team]
- Project: [repo-skeletor project if exists]
- Priority: {{ priority_label }}
- Labels: ["jarvis", "auto-generated", "size/{{ complexity | lower }}"]
- State: "Todo"

AFTER creating the issue:
1. Return the Linear issue ID and URL
2. Update the Notion spec page's "Linear Issue ID" property with the issue ID
3. Store the mapping in mem0: "jarvis/issue-map/{{ cycle_number }}" → {notion_id, linear_id, repo, timestamp}
"""

# ── Phase 4: Loop Closure / Next-Cycle ────────────────────────────────────────

LOOP_CLOSURE_TEMPLATE = """\
ROLE: You are resuming a Jarvis development cycle.

READ the latest entry from the Notion "Jarvis: Agent Handoff" database using Notion MCP.
Filter: Status = "Pending Pickup", sort by Created descending, limit 1.

HANDOFF CONTENT:
{{ handoff_content }}

EVALUATE the handoff:
1. Was the previous cycle's spec fully implemented? (Check acceptance criteria status)
2. Are there blockers or failed validations noted?
3. What decision points need human input vs. can be auto-resolved?
4. What is the recommended next directive?

DECISION TREE:
- If all acceptance criteria met AND no blockers
    → Pick up recommended next directive, proceed to Research Phase
- If partial completion with no blockers
    → Generate a follow-up spec for remaining criteria, proceed to Spec Generation
- If blockers exist
    → Compose a summary for human review, write to Agent Handoff with
      Status = "Needs Human Input", STOP
- If validation failures
    → Analyze failures, generate a remediation spec, proceed to Spec Generation

UPDATE the Agent Handoff entry status to "In Progress" before proceeding.

OUTPUT: State which path was taken and why, then execute the appropriate phase prompt.
"""


# ── Rendering helpers ─────────────────────────────────────────────────────────


def render_research_phase(context: dict) -> str:
    """Render the Research Phase prompt with the given context dict."""
    return _env.from_string(RESEARCH_PHASE_TEMPLATE).render(**context)


def render_spec_generation(context: dict) -> str:
    """Render the Spec Generation prompt with the given context dict."""
    return _env.from_string(SPEC_GENERATION_TEMPLATE).render(**context)


def render_linear_issue(context: dict) -> str:
    """Render the Linear Issue Creation prompt with the given context dict."""
    return _env.from_string(LINEAR_ISSUE_TEMPLATE).render(**context)


def render_loop_closure(context: dict) -> str:
    """Render the Loop Closure / Next-Cycle prompt with the given context dict."""
    return _env.from_string(LOOP_CLOSURE_TEMPLATE).render(**context)
