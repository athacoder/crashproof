"""Command line."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import typer

from . import study as s
from .sweep import sweep
from .world import running

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.command()
def test(
    agent: str = typer.Argument(help="A name such as langgraph.sync, or the path of a .py file."),
    service: str = typer.Option("plain", help="What the service offers: plain, key or find."),
    workers: int = 6,
) -> None:
    """Kill one agent at every point and report what it did twice or not at all."""
    if service not in s.SERVICES:
        raise typer.BadParameter(f"service must be one of {', '.join(s.SERVICES)}")
    with running() as world, ThreadPoolExecutor(workers) as pool:
        out = sweep(agent, world, service, pool)
    for r in out["results"]:
        if r["kind"] != "right":
            what = ", ".join(s.label(x) for x in r["twice"] or r["missing"])
            typer.echo(f"{r['kind']:8} killed at: {r['at']:44} {what}")
    counts = out["counts"]
    typer.echo(
        f"\n{len(out['results'])} crashes: " + ", ".join(f"{v} {k}" for k, v in counts.items())
    )
    raise typer.Exit(1 if counts["twice"] or counts["missing"] or counts["stuck"] else 0)


@app.command()
def measure(folder: Path = Path("results/runs"), workers: int = 10) -> None:
    """Every framework, crash and service. Skips what is already there."""
    s.measure(folder, workers)
    s.twice_dead(folder, workers)


@app.command()
def study(folder: Path = Path("results/runs"), out: Path = Path("web/public/study.json")) -> None:
    """Write what the site shows."""
    out.write_text(json.dumps(s.study(folder), allow_nan=False), encoding="utf-8")
    typer.echo(f"wrote {out}")


@app.command()
def serve(port: int = 8807) -> None:
    """Show the site."""
    import functools
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    site = Path(__file__).parents[2] / "web" / "dist"
    typer.echo(f"http://localhost:{port}")
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(site))
    ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()


if __name__ == "__main__":
    app()
