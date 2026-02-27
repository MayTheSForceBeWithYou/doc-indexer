"""CLI entry points: build, update, query, pack, stats."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(
    name="doc-indexer",
    help="Local indexing and data preparation for AI-assisted SDK development.",
    no_args_is_help=True,
)
console = Console()


def _load(config_path: str, verbose: bool = False):
    from doc_indexer.config import load_config
    from doc_indexer.utils.log import setup_logging

    setup_logging("DEBUG" if verbose else "INFO")
    return load_config(config_path)


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------

@app.command()
def build(
    config: str = typer.Option("configs/ado_rest.yaml", "--config", "-c", help="Path to YAML config file."),
    verbose: bool = typer.Option(False, "--verbose", "-v", is_flag=True, help="Enable verbose logging."),
) -> None:
    """Build all indexes from scratch."""
    from doc_indexer.pipeline import build as _build

    cfg = _load(config, verbose)
    stats = _build(cfg)

    console.print("\n[bold green]Build complete.[/bold green]")
    table = Table("Metric", "Value", show_header=True)
    for k, v in stats.items():
        if not isinstance(v, (list, dict)):
            table.add_row(str(k), str(v))
    console.print(table)


# ---------------------------------------------------------------------------
# update
# ---------------------------------------------------------------------------

@app.command()
def update(
    config: str = typer.Option("configs/ado_rest.yaml", "--config", "-c", help="Path to YAML config file."),
    verbose: bool = typer.Option(False, "--verbose", "-v", is_flag=True, help="Enable verbose logging."),
) -> None:
    """Incremental update: reprocess only changed files (hash-based)."""
    from doc_indexer.pipeline import update as _update

    cfg = _load(config, verbose)
    result = _update(cfg)

    console.print("\n[bold green]Update complete.[/bold green]")
    if result:
        table = Table("Metric", "Value")
        for k, v in result.items():
            if not isinstance(v, (list, dict)):
                table.add_row(str(k), str(v))
        console.print(table)


# ---------------------------------------------------------------------------
# query
# ---------------------------------------------------------------------------

@app.command()
def query(
    terms: str = typer.Argument(..., help="Search terms."),
    top: int = typer.Option(8, "--top", "-n", help="Number of results to return."),
    area: Optional[str] = typer.Option(None, "--area", "-a", help="Filter by service area (e.g. git, wit)."),
    config: str = typer.Option("configs/ado_rest.yaml", "--config", "-c", help="Path to YAML config file."),
    verbose: bool = typer.Option(False, "--verbose", "-v", is_flag=True, help="Enable verbose logging."),
) -> None:
    """Search the corpus and print the top hits."""
    from doc_indexer.query.retriever import retrieve

    cfg = _load(config, verbose)
    hits = retrieve(terms, cfg, top_k=top, service_area=area)

    if not hits:
        console.print("[yellow]No results found.[/yellow]")
        raise typer.Exit(1)

    console.print(f"\n[bold]Top {len(hits)} results for:[/bold] [cyan]{terms}[/cyan]\n")
    for i, hit in enumerate(hits, start=1):
        title = hit.get("title", "Untitled")
        area_name = hit.get("service_area", "")
        heading = hit.get("heading_path", "")
        url = hit.get("url", "")
        body_preview = (hit.get("body", "")[:200]).replace("\n", " ")

        console.print(f"[bold]{i}.[/bold] [green]{title}[/green]  [[cyan]{area_name}[/cyan]]")
        if heading:
            console.print(f"   [dim]{heading}[/dim]")
        if url:
            console.print(f"   {url}")
        console.print(f"   {body_preview}…\n")


# ---------------------------------------------------------------------------
# pack
# ---------------------------------------------------------------------------

@app.command()
def pack(
    prompt: str = typer.Argument(..., help="Task description to build a context pack for."),
    top: int = typer.Option(12, "--top", "-n", help="Number of chunks to include."),
    out: Optional[str] = typer.Option(None, "--out", "-o", help="Output directory (default: docs_prepped/packs/query/)."),
    area: Optional[str] = typer.Option(None, "--area", "-a", help="Filter by service area."),
    config: str = typer.Option("configs/ado_rest.yaml", "--config", "-c", help="Path to YAML config file."),
    verbose: bool = typer.Option(False, "--verbose", "-v", is_flag=True, help="Enable verbose logging."),
) -> None:
    """Generate a curated Markdown context pack for pasting into Claude/Cursor."""
    from doc_indexer.query.render_pack import render_pack
    from doc_indexer.query.retriever import retrieve

    cfg = _load(config, verbose)
    hits = retrieve(prompt, cfg, top_k=top, service_area=area)

    if not hits:
        console.print("[yellow]No results found for this prompt.[/yellow]")
        raise typer.Exit(1)

    out_dir = Path(out) if out else cfg.packs_dir / "query"
    if not out_dir.is_absolute():
        out_dir = Path.cwd() / out_dir

    pack_path = render_pack(prompt, hits, cfg.packs, out_dir)
    console.print(f"\n[bold green]Context pack written to:[/bold green] {pack_path}")
    console.print(f"  Chunks included: {len(hits)}")
    console.print(f"  File size: {pack_path.stat().st_size:,} bytes")


# ---------------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------------

@app.command()
def stats(
    config: str = typer.Option("configs/ado_rest.yaml", "--config", "-c", help="Path to YAML config file."),
) -> None:
    """Show index statistics."""
    cfg = _load(config)
    output_root = Path.cwd() / cfg.output_dir if not cfg.output_dir.is_absolute() else cfg.output_dir
    stats_path = output_root / "reports" / "stats.json"

    if not stats_path.exists():
        console.print("[red]No stats found. Run `build` first.[/red]")
        raise typer.Exit(1)

    data = json.loads(stats_path.read_text())
    table = Table("Metric", "Value", title="Index Statistics")
    for k, v in data.items():
        if not isinstance(v, (list, dict)):
            table.add_row(k, str(v))
    console.print(table)

    if "service_areas" in data:
        sa_table = Table("Service Area", "Pages", title="Coverage by Service Area")
        for row in data["service_areas"]:
            sa_table.add_row(row["service_area"], str(row["n"]))
        console.print(sa_table)


if __name__ == "__main__":
    app()
