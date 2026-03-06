"""Jarvis CLI entry-point.

Usage examples:
  jarvis research --intent "Build CLI argument parser" --cycle 1
  jarvis validate --page-id <notion-page-id> --cycle 1 --title "My Spec"
  jarvis status
  jarvis sweep
  jarvis loop
"""

from __future__ import annotations

import typer
from rich.console import Console

app = typer.Typer(
    name="jarvis",
    help="Jarvis: Autonomous Circuitous Development Workflow CLI",
    add_completion=False,
)
console = Console()


@app.command("research")
def research(
    intent: str = typer.Option(..., "--intent", "-i", help="High-level development directive"),
    cycle: int = typer.Option(1, "--cycle", "-c", help="Cycle number"),
    handoff: str = typer.Option("", "--handoff", help="Prior handoff content (optional)"),
) -> None:
    """Print the Research Phase prompt for Perplexity Computer."""
    from jarvis.core.config import get_settings
    from jarvis.core.workflow import JarvisWorkflow
    from jarvis.integrations.linear_client import LinearClient
    from jarvis.integrations.notion_client import NotionClient

    s = get_settings()
    with (
        NotionClient(
            api_key=s.notion_api_key.get_secret_value(),
            active_specs_db_id=s.notion_active_specs_db_id,
            agent_handoff_db_id=s.notion_agent_handoff_db_id,
            development_log_db_id=s.notion_development_log_db_id,
        ) as notion,
        LinearClient(
            api_key=s.linear_api_key.get_secret_value(),
            team_id=s.linear_team_id,
            project_id=s.linear_project_id,
        ) as linear,
    ):
        workflow = JarvisWorkflow(notion, linear, target_repo=s.target_repo)
        prompt = workflow.build_research_prompt(intent, handoff, cycle)
        console.print(prompt)


@app.command("status")
def status(
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    """Run the Status Compiler Agent pass (polls Linear, syncs Notion)."""
    from jarvis.agents.status_compiler import StatusCompilerAgent
    from jarvis.core.config import get_settings
    from jarvis.integrations.linear_client import LinearClient
    from jarvis.integrations.notion_client import NotionClient

    s = get_settings()
    with (
        NotionClient(
            api_key=s.notion_api_key.get_secret_value(),
            active_specs_db_id=s.notion_active_specs_db_id,
            agent_handoff_db_id=s.notion_agent_handoff_db_id,
            development_log_db_id=s.notion_development_log_db_id,
        ) as notion,
        LinearClient(
            api_key=s.linear_api_key.get_secret_value(),
            team_id=s.linear_team_id,
            project_id=s.linear_project_id,
        ) as linear,
    ):
        agent = StatusCompilerAgent(notion, linear, s.stall_threshold_hours)
        processed = agent.run()
        console.print(f"[green]Status Compiler processed {len(processed)} spec(s).[/green]")


@app.command("sweep")
def sweep() -> None:
    """Run the Handoff Composer daily sweep (compose handoffs for any missed specs)."""
    from jarvis.agents.handoff_composer import HandoffComposerAgent
    from jarvis.core.config import get_settings
    from jarvis.integrations.linear_client import LinearClient
    from jarvis.integrations.notion_client import NotionClient

    s = get_settings()
    with (
        NotionClient(
            api_key=s.notion_api_key.get_secret_value(),
            active_specs_db_id=s.notion_active_specs_db_id,
            agent_handoff_db_id=s.notion_agent_handoff_db_id,
            development_log_db_id=s.notion_development_log_db_id,
        ) as notion,
        LinearClient(
            api_key=s.linear_api_key.get_secret_value(),
            team_id=s.linear_team_id,
            project_id=s.linear_project_id,
        ) as linear,
    ):
        agent = HandoffComposerAgent(notion, linear)
        handoffs = agent.sweep()
        console.print(f"[green]Sweep complete. Composed {len(handoffs)} handoff(s).[/green]")


@app.command("loop")
def loop() -> None:
    """Evaluate the latest Agent Handoff and print the next-cycle decision."""
    from jarvis.core.config import get_settings
    from jarvis.core.workflow import JarvisWorkflow
    from jarvis.integrations.linear_client import LinearClient
    from jarvis.integrations.notion_client import NotionClient

    s = get_settings()
    with (
        NotionClient(
            api_key=s.notion_api_key.get_secret_value(),
            active_specs_db_id=s.notion_active_specs_db_id,
            agent_handoff_db_id=s.notion_agent_handoff_db_id,
            development_log_db_id=s.notion_development_log_db_id,
        ) as notion,
        LinearClient(
            api_key=s.linear_api_key.get_secret_value(),
            team_id=s.linear_team_id,
            project_id=s.linear_project_id,
        ) as linear,
    ):
        workflow = JarvisWorkflow(notion, linear, target_repo=s.target_repo)
        evaluation = workflow.evaluate_handoff()
        console.print(f"[bold]Decision:[/bold] {evaluation.decision.value}")
        console.print(f"[bold]Rationale:[/bold] {evaluation.rationale}")
        if evaluation.next_directive:
            console.print(f"[bold]Next Directive:[/bold] {evaluation.next_directive}")
        prompt = workflow.build_loop_closure_prompt()
        console.print("\n[dim]--- Loop Closure Prompt ---[/dim]")
        console.print(prompt)


if __name__ == "__main__":
    app()
