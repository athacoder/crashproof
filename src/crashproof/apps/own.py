"""The runtime of this project."""

from pathlib import Path

from ..runtime import run as run_agent
from ..task import DONE, act, model
from . import service


def main(run: str, folder: Path, setting: str) -> str:
    def ask(history: list) -> tuple[str, list]:
        calls = model(len(history))
        return ("" if calls else DONE), calls

    tools = {
        name: (lambda args, key, name=name: act(name, args, key, ref=key))
        for name in ("book", "pay", "email")
    }
    return run_agent(folder / "run.db", run, ask, tools, service())
