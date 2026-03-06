# Jarvis: Autonomous Circuitous Development Workflow

> *"Sometimes you gotta run before you can walk."* — Tony Stark

Jarvis is a semi-autonomous, circuitous development loop that chains four
distinct agent layers into a self-reinforcing cycle. The system treats
development specs as first-class data objects, routes them through execution
pipelines, validates outputs, and feeds enriched context back into the next
iteration.

**Author:** Chris Dukes / Parallax Analytics  
**Status:** Active Development  
**Architecture Spec:** v1.0

---

## The Loop in Plain English

```
INTENT → RESEARCH → SPEC → NOTION → LINEAR → COPILOT → VALIDATION → HANDOFF → INTENT
```

Perplexity Computer acts as the *spec engineer*. It takes a high-level
development intent, does deep research across the web, the target repo, and the
Notion workspace, then generates a rigidly structured spec document. That spec
lands in the Notion **Jarvis: Active Specs** database (the state machine). From
there, a Linear issue gets created, which triggers GitHub Copilot via
bi-directional sync. Copilot generates code and opens a PR. Three Notion Custom
Agents monitor the whole pipeline, validate outputs, compile status, and compose
the next-cycle handoff prompt. That handoff becomes the enriched input for
Computer's next run. Loop closes. Repeat.

### Agent Roles

| Agent | Platform | Role | Metaphor |
|---|---|---|---|
| Perplexity Computer | Perplexity Enterprise Max | Spec engineer + research brain | The architect |
| Notion Custom Agents (3×) | Notion Business/Enterprise | Validation, status, handoff | The QA team |
| GitHub Copilot | GitHub | Code generation from specs | The builder |
| Linear | Linear workspace | Execution tracking + GitHub sync | The project manager |

### Architecture Diagram

See [`docs/jarvis-architecture.mermaid`](docs/jarvis-architecture.mermaid) for
the full visual. The two highest-risk handoff points are:

1. **Computer → Notion template compliance** (Step 3 → 4)
2. **Custom Agent → Agent Handoff composition** (Step 7 → 8)

---

## Notion Databases

Three databases power the Jarvis state machine:

| Database | Purpose |
|----------|---------|
| **Jarvis: Active Specs** | Every development spec lives here |
| **Jarvis: Agent Handoff** | Message bus between agents and Computer |
| **Jarvis: Development Log** | Append-only audit trail |

---

## Project Structure

```
src/jarvis/
├── __init__.py
├── cli.py                    # Typer CLI entry-point
├── core/
│   ├── config.py             # Pydantic-settings configuration
│   ├── logging.py            # structlog setup
│   └── workflow.py           # Core Jarvis loop orchestration
├── agents/
│   ├── spec_validator.py     # Validates specs against the template
│   ├── status_compiler.py    # Polls Linear, syncs Notion status
│   └── handoff_composer.py   # Composes Agent Handoff entries
├── integrations/
│   ├── notion_client.py      # Notion REST API wrapper
│   └── linear_client.py      # Linear GraphQL API wrapper
├── prompts/
│   └── templates.py          # Jinja2 prompt templates for all 4 phases
└── schemas/
    └── database_models.py    # Pydantic models for all 3 Notion databases
```

---

## Quick Start

### 1. Install

```bash
pip install -e ".[dev]"
```

### 2. Configure

```bash
cp .env.example .env
# Fill in your Notion, Linear, Anthropic, and GitHub credentials
```

### 3. Use the CLI

```bash
# Build the Research Phase prompt for a new directive
jarvis research --intent "Generate a comprehensive README for repo-skeletor" --cycle 1

# Run the Status Compiler (polls Linear, syncs Notion)
jarvis status

# Run the daily Handoff Composer sweep
jarvis sweep

# Evaluate the latest Agent Handoff and print the next-cycle decision
jarvis loop
```

### 4. Run tests

```bash
pytest
```

---

## The Four Prompt Phases

| Phase | When | Template |
|-------|------|---------|
| **1. Research** | Before writing a spec | `render_research_phase()` |
| **2. Spec Generation** | After research is complete | `render_spec_generation()` |
| **3. Linear Issue** | After spec is approved | `render_linear_issue()` |
| **4. Loop Closure** | At cycle start | `render_loop_closure()` |

---

## Custom Agents

### Spec Validator Agent
- **Trigger:** Notion DB event — new page in *Jarvis: Active Specs*
- **Model:** Claude Opus 4.5
- **Does:** Checks template compliance + quality; approves or rejects the spec

### Status Compiler Agent
- **Trigger:** Scheduled every 2 hours during business hours
- **Model:** Claude Opus 4.5
- **Does:** Polls Linear for state changes; syncs status back to Notion

### Handoff Composer Agent
- **Trigger:** Spec status → *Implemented* or *Failed*; also daily sweep
- **Model:** Claude Opus 4.5
- **Does:** Compiles a self-contained handoff document so Computer can resume cold

---

## Failure Modes & Graceful Degradation

| Failure | Detection | Degradation |
|---------|-----------|-------------|
| Non-compliant spec | Spec Validator template check | Stays *Draft*; handoff with remediation directive |
| Notion MCP unreachable | API error | Retry ×2; write to mem0; flag for human |
| Linear issue creation fails | API error | Log error; create *Needs Human Input* handoff |
| Copilot generates bad code / CI fails | Status Compiler sees *Changes Requested* | Handoff Composer creates remediation cycle |
| Copilot doesn't pick up issue | Status Compiler detects >24 h idle | Stall comment added; re-trigger directive |
| Notion rate limit (180 req/min) | HTTP 429 | Exponential back-off via `tenacity` |
| mem0 unavailable | API error | Non-critical; Computer operates without cross-session context |

---

## Linear Configuration

- **Project:** `Jarvis Pipeline`
- **Labels:** `jarvis`, `auto-generated`, `size/S`, `size/M`, `size/L`, `size/XL`, `needs-remediation`
- **Status workflow:** `Triage → Todo → In Progress → In Review → Done`

---

## MCP Integration Map

| Stage | Agent | MCP / Tool |
|-------|-------|-----------|
| Research | Computer | GitHub connector, Notion MCP, mem0 |
| Spec Gen | Computer | Notion MCP |
| Issue Creation | Computer | Linear MCP, Notion MCP |
| Code Gen | Copilot | GitHub (native) |
| Validation | Spec Validator | Notion MCP |
| Status | Status Compiler | Linear MCP, Notion MCP |
| Handoff | Handoff Composer | Notion MCP, Linear MCP, mem0 |
| Loop Pickup | Computer | Notion MCP |

---

## Implementation Roadmap

### Phase 0 — Foundation
- [ ] Create Notion databases with exact schemas
- [ ] Configure database templates and set up relations
- [ ] Verify Linear MCP and Notion MCP connectivity from Perplexity Computer
- [ ] Create *Jarvis Pipeline* project in Linear and add labels
- [ ] Verify GitHub bi-directional sync for repo-skeletor

### Phase 1 — Manual Loop
- [ ] Run Research Phase prompt manually with a real directive
- [ ] Run Spec Generation prompt; verify Notion write with all properties
- [ ] Run Linear Issue Creation prompt; verify issue appears with correct labels
- [ ] Confirm Copilot picks up the issue and opens a PR

### Phase 2 — Agent Layer
- [ ] Deploy Spec Validator Agent
- [ ] Deploy Status Compiler Agent
- [ ] Deploy Handoff Composer Agent

### Phase 3 — Close the Loop
- [ ] Run full end-to-end loop with a real directive
- [ ] Run 3 consecutive cycles; measure spec quality and handoff completeness

### Phase 4 — Expand
- [ ] Add a second repo (codex-synaptic or docket-ai)
- [ ] Layer in Exa/Tavily for richer research
- [ ] Add mem0 cross-session persistence
- [ ] Evaluate Redis pub/sub for handoff latency

---

## First Test Directives for repo-skeletor

| # | Complexity | Directive |
|---|-----------|-----------|
| 1 | S | Generate a comprehensive README.md |
| 2 | M | Build the CLI entry point with argument parsing |
| 3 | L | Implement the template engine core |
| 4 | XL | Design and implement the plugin architecture |

Start with **#1 (S)** to validate loop mechanics before escalating complexity.

---

*Jarvis Architecture Spec v1.0 | Parallax Analytics | March 2026*
