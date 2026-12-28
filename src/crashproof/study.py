"""Every framework, crash and kind of service. One file per combination, so it can resume."""

from __future__ import annotations

import json
import random
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path

from .sweep import KINDS, asdict, one, points, sweep
from .task import EXPECTED, TURNS
from .world import running

# name, app, title, the package whose version counts, how it was recovered
APPS = [
    ("langgraph-sync", "langgraph.sync", "LangGraph, sync", "langgraph",
     "SQLite checkpointer, durability sync, resumed with invoke(None)"),
    ("langgraph-async", "langgraph.async", "LangGraph, async", "langgraph",
     "The same with durability async, which is the default"),
    ("langgraph-exit", "langgraph.exit", "LangGraph, exit", "langgraph",
     "The same with durability exit, which saves only at the end"),
    ("langgraph-next", "langgraph.next", "LangGraph, trusting next", "langgraph",
     "Durability sync, but treats an empty get_state().next as finished"),
    ("pydantic-step", "pydantic_ai.step", "Pydantic AI on DBOS", "pydantic-ai-slim",
     "DBOSDurability, with every tool marked as a DBOS step"),
    ("pydantic-plain", "pydantic_ai.plain", "Pydantic AI on DBOS, tools unmarked",
     "pydantic-ai-slim", "DBOSDurability, but the tools were not marked as steps"),
    ("openai-dbos", "openai_agents.dbos", "OpenAI Agents SDK on DBOS", "openai-agents",
     "DBOSRunner, with every tool marked as a DBOS step"),
    ("openai-session", "openai_agents.session", "OpenAI Agents SDK, session only",
     "openai-agents", "SQLiteSession and a second Runner.run; its docs do not promise recovery"),
    ("dbos", "dbos_plain", "DBOS, loop by hand", "dbos",
     "One workflow; the model and each tool are steps"),
    ("burr", "burr", "Burr", "burr", "SQLite persister, resume_at_next_action"),
    ("llamaindex", "llamaindex", "LlamaIndex Workflows", "llama-index-workflows",
     "The first checkpoint loop of its page on durable workflows"),
    ("own", "own", "Crashproof runtime", "crashproof",
     "Saves the answer, then acts via the guard"),
]  # fmt: skip
SERVICES = ("plain", "key", "find")


def with_guard(app: str, how: str = "guard") -> str:
    return f"{app}-{how}" if "." in app else f"{app}.{how}"


def combinations():
    """(file, app, service): bare frameworks, then the same with the guard."""
    for name, app, *_ in APPS:
        if name == "own":
            for s in SERVICES:
                yield f"own.{s}", app, s
            continue
        yield f"{name}.plain", app, "plain"
        if name == "langgraph-next":
            continue
        yield f"{name}.key", app, "key"
        for s in SERVICES:
            yield f"{name}.guard.{s}", with_guard(app), s
    yield "burr.look.find", with_guard("burr", "look"), "find"


def measure(folder: Path, workers: int = 10, part: int = 0, parts: int = 1) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with running() as world, ThreadPoolExecutor(workers) as pool:
        for i, (file, app, service) in enumerate(combinations()):
            path = folder / f"{file}.json"
            if i % parts != part or path.exists():
                continue
            # LangGraph runs tools and saves on several threads, so the order of events varies.
            out = sweep(app, world, service, pool, repeats=2 if app.startswith("langgraph") else 1)
            path.write_text(json.dumps(out, indent=1, allow_nan=False), encoding="utf-8")
            print(file, len(out["results"]), out["counts"], flush=True)


def twice_dead(folder: Path, workers: int = 10, limit: int = 150) -> None:
    """Crash, restart, and crash again during the recovery."""
    out = {}
    with running() as world, ThreadPoolExecutor(workers) as pool:
        for app, service in [("own", "key"), ("own", "find"), ("own", "plain"),
                             ("langgraph.async-guard", "key"), ("burr.guard", "find")]:  # fmt: skip
            n = len(points(app, world, service))
            pairs = [(a, b) for a in range(1, n + 1) for b in range(1, n + 1)]
            random.Random(7).shuffle(pairs)
            results = pool.map(lambda p, a=app, s=service: one(a, world, s, p), pairs[:limit])
            results = [r for r in results if r.at != "never"]
            out[f"{app}.{service}"] = {
                "tried": len(results),
                "counts": {k: sum(r.kind == k for r in results) for k in KINDS},
                "bad": [asdict(r) for r in results if r.kind not in ("right", "asks")],
            }
            print(app, service, out[f"{app}.{service}"]["counts"], flush=True)
    (folder / "double.json").write_text(json.dumps(out, indent=1, allow_nan=False), "utf-8")


def label(effect: str) -> str:
    tool, args = json.loads(effect)
    return " ".join([tool, *(str(v) for _, v in sorted(args.items()))])


def _row(path: Path) -> dict | None:
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    results = [
        {**r, "twice": [*map(label, r["twice"])], "missing": [*map(label, r["missing"])]}
        for r in raw["results"]
    ]
    return {
        "counts": raw["counts"],
        "tried": len(results),
        "worst": max(len(r["twice"]) for r in results),
        "asked": max(r["asked"] for r in results),
        "first": len(raw["events"]),  # results of the first round; the rest are repeats
        "results": results,
    }


def study(folder: Path) -> dict:
    apps = []
    for name, _, title, package, how in APPS:
        guarded = "own" if name == "own" else f"{name}.guard"
        apps.append({
            "name": name, "title": title, "package": package, "version": version(package),
            "how": how,
            "bare": {} if name == "own" else
                {s: _row(folder / f"{name}.{s}.json") for s in ("plain", "key")},
            "guard": {s: _row(folder / f"{guarded}.{s}.json") for s in SERVICES},
        })  # fmt: skip
    double = folder / "double.json"
    return {
        "job": [[label(json.dumps(c)) for c in turn] for turn in TURNS],
        "actions": sum(EXPECTED.values()),
        "apps": apps,
        "look": _row(folder / "burr.look.find.json"),
        "double": json.loads(double.read_text(encoding="utf-8")) if double.exists() else {},
    }
