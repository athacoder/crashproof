"""Burr: a small state machine with its SQLite persister.

Recovery as documented: `initialize_from` with `resume_at_next_action=True`.
"""

from __future__ import annotations

from pathlib import Path

from burr.core import ApplicationBuilder, State, action, expr, when
from burr.core.persistence import SQLitePersister

from ..task import DONE, model
from . import guarded


def main(run: str, folder: Path, setting: str) -> str:
    act = guarded(run, folder, setting)

    @action(reads=["turn", "past"], writes=["turn", "todo", "done", "past"])
    def ask(state: State) -> State:
        calls = [list(c) for c in model(state["turn"])]  # Burr stores a tuple as its text
        past = state["past"] + [i for i, _, _ in calls]
        return state.update(turn=state["turn"] + 1, todo=calls, done=not calls, past=past)

    @action(reads=["todo", "past"], writes=["todo"])
    def do(state: State) -> State:
        (call_id, name, args), *rest = state["todo"]
        act(name, args, call_id, state["past"])
        return state.update(todo=rest)

    @action(reads=[], writes=["answer"])
    def finish(state: State) -> State:
        return state.update(answer=DONE)

    store = SQLitePersister(str(folder / "burr.db"), table_name="state")
    store.initialize()
    app = (
        ApplicationBuilder()
        .with_actions(ask=ask, do=do, finish=finish)
        .with_transitions(
            ("ask", "finish", when(done=True)),
            ("ask", "do"),
            ("do", "do", expr("len(todo) > 0")),
            ("do", "ask"),
        )
        .with_identifiers(app_id=run)
        .initialize_from(
            store,
            resume_at_next_action=True,
            default_state={"turn": 0, "todo": [], "done": False, "past": []},
            default_entrypoint="ask",
        )
        .with_state_persister(store)
        .build()
    )
    if app.state.get("answer"):
        return app.state["answer"]
    _, _, state = app.run(halt_after=["finish"])
    return state["answer"]
