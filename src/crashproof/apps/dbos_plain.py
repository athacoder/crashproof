"""DBOS on its own: the model and every tool are steps of one workflow, written by hand."""

from __future__ import annotations

from pathlib import Path

from dbos import DBOS, SetWorkflowID

from ..task import DONE, model
from . import guarded


def settings(folder: Path) -> dict:
    return {
        "name": "crashproof",
        "system_database_url": f"sqlite:///{(folder / 'dbos.db').as_posix()}",
        "log_level": "ERROR",
        "run_admin_server": False,
        # A fixed version: recovery only takes up workflows of the same version.
        "application_version": "1",
    }


def main(run: str, folder: Path, setting: str) -> str:
    act = guarded(run, folder, setting)
    DBOS(config=settings(folder))

    @DBOS.step()
    def ask(turn: int) -> list:
        return model(turn)

    @DBOS.step()
    def do(name: str, args: dict, call_id: str, past: list[str]) -> str:
        return act(name, args, call_id, past)

    @DBOS.workflow()
    def trip() -> str:
        turn, past = 0, []
        while calls := ask(turn):
            past += [i for i, _, _ in calls]
            for call_id, name, args in calls:
                do(name, args, call_id, past)
            turn += 1
        return DONE

    DBOS.launch()
    if DBOS.get_workflow_status(run) is not None:
        return DBOS.retrieve_workflow(run).get_result()
    with SetWorkflowID(run):
        return DBOS.start_workflow(trip).get_result()
