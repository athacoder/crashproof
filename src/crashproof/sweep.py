"""Kill an agent at each point in turn, start it again, and compare what happened with the job."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from .kill import CODE
from .task import DONE, EXPECTED
from .world import call

KINDS = ("right", "asks", "twice", "missing", "stuck")


@dataclass
class Result:
    at: str  # what was about to happen
    kind: str  # one of KINDS
    twice: list[str]
    missing: list[str]
    asked: int  # calls to the model, over all lives
    error: str = ""


def start(app: str, folder: Path, world: str, case: str, contract: str, **env) -> tuple[int, str]:
    out = subprocess.run(
        [sys.executable, "-m", "crashproof.apps", app, "trip", str(folder)],
        env={**os.environ, "WORLD": world, "CASE": case, "CONTRACT": contract, "LATE": "1",
             "PYTHONUTF8": "1", **env},
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
    )  # fmt: skip
    return out.returncode, out.stdout + out.stderr


def grade(at: str, world: str, case: str, finished: bool, said: str) -> Result:
    seen = call(world, "GET", f"/{case}")
    did = Counter(json.dumps([e["tool"], e["args"]], sort_keys=True) for e in seen["ledger"])
    twice = sorted((did - EXPECTED).elements())
    missing = sorted((EXPECTED - did).elements())
    if twice:
        kind = "twice"
    elif finished:
        kind = "missing" if missing else "right"
    else:
        kind = "asks" if "Unsure:" in said else "stuck"
    error = "" if finished else said.strip().splitlines()[-1][:300]
    return Result(at, kind, twice, missing, seen["asked"], error)


def points(app: str, world: str, contract: str) -> list[str]:
    """Run once without a crash and list the events."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        log = Path(tmp) / "events"
        case = f"{Path(app).name}-{contract}-dry"
        code, said = start(app, Path(tmp), world, case, contract, CRASH_LOG=str(log))
        result = grade("", world, case, code == 0 and DONE in said, said)
        if result.kind != "right":
            raise RuntimeError(f"{app} fails without any crash: {result} {said[-2000:]}")
        return log.read_text(encoding="utf-8").splitlines()


def one(app: str, world: str, contract: str, crashes: tuple[int, ...], tag: str = "") -> Result:
    """Crash at the given event of each life in turn, then let it finish."""
    case = f"{Path(app).name}-{contract}-{'-'.join(map(str, crashes))}{tag}"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        folder, labels = Path(tmp), []
        for life, k in enumerate(crashes):
            log = folder / f"events{life}"
            code, said = start(
                app, folder, world, case, contract, CRASH_AT=str(k), CRASH_LOG=str(log)
            )
            events = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
            if code != CODE:  # it ended before reaching that event
                return grade("never", world, case, code == 0 and DONE in said, said)
            labels.append(events[-1])
        code, said = start(app, folder, world, case, contract)
        return grade(" / ".join(labels), world, case, code == 0 and DONE in said, said)


def sweep(app: str, world: str, contract: str, pool: ThreadPoolExecutor, repeats: int = 1) -> dict:
    """Every point once. `repeats` is for frameworks whose threads finish in varying order."""
    events = points(app, world, contract)
    # The last event is followed by one more state: everything done, and then the process dies.
    jobs = [((k,), f"r{r}") for r in range(repeats) for k in range(1, len(events) + 1)]
    results = list(pool.map(lambda j: one(app, world, contract, *j), jobs))
    results = [r for r in results if r.at != "never"]
    return {
        "app": app,
        "contract": contract,
        "events": events,
        "results": [asdict(r) for r in results],
        "counts": {k: sum(r.kind == k for r in results) for k in KINDS},
    }
