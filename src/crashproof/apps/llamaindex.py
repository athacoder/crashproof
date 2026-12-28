"""LlamaIndex Workflows, with the checkpoint loop from its page on durable workflows.

There is no built-in checkpointer. After every finished step the whole context is written to disk,
and a restart loads it.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

from workflows import Context, Workflow, step
from workflows.events import Event, StartEvent, StepState, StepStateChanged, StopEvent

from ..task import DONE, model
from . import guarded


class Ask(Event):
    turn: int
    past: list[str]


class Call(Event):
    call_id: str
    name: str
    args: dict
    of: int
    turn: int
    past: list[str]


class Did(Event):
    of: int
    turn: int
    past: list[str]


def main(run: str, folder: Path, setting: str) -> str:
    act = guarded(run, folder, setting)

    class Trip(Workflow):
        @step
        async def start(self, ev: StartEvent) -> Ask:
            return Ask(turn=0, past=[])

        @step
        async def ask(self, ctx: Context, ev: Ask) -> Call | StopEvent | None:
            calls = model(ev.turn)
            if not calls:
                return StopEvent(result=DONE)
            known = {"of": len(calls), "turn": ev.turn, "past": ev.past + [c[0] for c in calls]}
            for i, name, args in calls:
                ctx.send_event(Call(call_id=i, name=name, args=args, **known))
            return None

        @step(num_workers=1)
        async def do(self, ev: Call) -> Did:
            act(ev.name, ev.args, ev.call_id, ev.past)
            return Did(of=ev.of, turn=ev.turn, past=ev.past)

        @step
        async def gather(self, ctx: Context, ev: Did) -> Ask | None:
            if ctx.collect_events(ev, [Did] * ev.of) is None:
                return None
            return Ask(turn=ev.turn + 1, past=ev.past)

    db = sqlite3.connect(folder / "flow.db")
    db.execute("CREATE TABLE IF NOT EXISTS snapshot (run TEXT PRIMARY KEY, body TEXT, answer TEXT)")

    async def go() -> str:
        flow = Trip(timeout=60)
        row = db.execute("SELECT body, answer FROM snapshot WHERE run = ?", [run]).fetchone()
        if row and row[1]:
            return row[1]
        ctx = Context.from_dict(flow, json.loads(row[0])) if row else None
        handler = flow.run(ctx=ctx) if ctx else flow.run()
        async for ev in handler.stream_events(expose_internal=True):
            if isinstance(ev, StepStateChanged) and ev.step_state == StepState.NOT_RUNNING:
                body = json.dumps(handler.ctx.to_dict())
                db.execute("INSERT OR REPLACE INTO snapshot VALUES (?, ?, NULL)", [run, body])
                db.commit()
        answer = await handler
        db.execute("UPDATE snapshot SET answer = ? WHERE run = ?", [answer, run])
        db.commit()
        return answer

    return asyncio.run(go())
