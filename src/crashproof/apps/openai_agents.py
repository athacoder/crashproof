"""OpenAI Agents SDK, alone with a SQLite session or inside DBOS.

The SDK's session keeps the conversation; its documentation sends you to a durable execution
integration for restarts. Setting `session` runs the agent again on the same session, which is what
one can do without an integration. Setting `dbos` uses the DBOS one.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from agents import Agent, RunConfig, Runner, SQLiteSession, set_tracing_disabled
from agents.items import ModelResponse
from agents.models.interface import Model
from agents.tool import function_tool
from agents.tool_context import ToolContext
from agents.usage import Usage
from openai.types.responses import (
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
)

from ..task import DONE, PROMPT, model
from . import guarded

set_tracing_disabled(True)


def _kind(item, name: str) -> bool:
    return isinstance(item, dict) and item.get("type") == name


class Scripted(Model):
    async def get_response(self, system_instructions, input, *args, **kwargs) -> ModelResponse:
        items = [] if isinstance(input, str) else input
        asked = [i["call_id"] for i in items if _kind(i, "function_call")]
        answered = {i["call_id"] for i in items if _kind(i, "function_call_output")}
        turn, inside = 0, False
        for i in items:  # calls that belong together are stored one after another
            turn += _kind(i, "function_call") and not inside
            inside = _kind(i, "function_call")
        said_done = any(DONE in json.dumps(i) for i in items)
        calls = [] if said_done else model(turn, sum(c not in answered for c in asked))
        if calls:
            out = [ResponseFunctionToolCall(type="function_call", call_id=i, name=n,
                                            arguments=json.dumps(a))
                   for i, n, a in calls]  # fmt: skip
        else:
            text = ResponseOutputText(type="output_text", text=DONE, annotations=[])
            out = [ResponseOutputMessage(id="m", type="message", role="assistant",
                                         status="completed", content=[text])]  # fmt: skip
        return ModelResponse(output=out, usage=Usage(), response_id=None)

    def stream_response(self, *args, **kwargs):
        raise NotImplementedError


def main(run: str, folder: Path, setting: str) -> str:
    how, _, guard = setting.partition("-")
    act = guarded(run, folder, guard)

    if how == "dbos":
        from dbos import DBOS

        from .dbos_plain import settings

        DBOS(config=settings(folder))
        step = DBOS.step()
    else:

        def step(f):
            return f

    session = SQLiteSession(run, folder / "session.db") if how == "session" else None
    # With DBOS the workflow runs again from the top, so this fills up again after a restart.
    seen: list[str] = []

    @step
    async def do(name: str, args: dict, call_id: str, past: list[str]) -> str:
        return act(name, args, call_id, past)

    async def use(name: str, args: dict, call_id: str) -> str:
        seen.append(call_id)
        kept = await session.get_items() if session else []
        past = [i["call_id"] for i in kept if _kind(i, "function_call")]
        return await do(name, args, call_id, [*past, *seen])

    # By default the SDK turns an exception into a message for the model, which carries on. That
    # would swallow `Unsure`, so with the guard an exception stops the run.
    tool = function_tool(failure_error_function=None) if guard else function_tool

    @tool
    async def book(ctx: ToolContext, what: str) -> str:
        return await use("book", {"what": what}, ctx.tool_call_id)

    @tool
    async def pay(ctx: ToolContext, to: str, amount: int) -> str:
        return await use("pay", {"to": to, "amount": amount}, ctx.tool_call_id)

    @tool
    async def email(ctx: ToolContext, to: str) -> str:
        return await use("email", {"to": to}, ctx.tool_call_id)

    agent = Agent(name="travel", model=Scripted(), tools=[book, pay, email])
    if how == "session":
        config = RunConfig(tracing_disabled=True)
        out = asyncio.run(Runner.run(agent, PROMPT, session=session, run_config=config))
        return out.final_output

    from dbos import SetWorkflowID
    from dbos_openai_agents import DBOSRunner

    @DBOS.workflow()
    async def trip(prompt: str) -> str:
        return (await DBOSRunner.run(agent, prompt)).final_output

    DBOS.launch()
    if DBOS.get_workflow_status(run) is not None:
        return DBOS.retrieve_workflow(run).get_result()
    with SetWorkflowID(run):
        return DBOS.start_workflow(trip, PROMPT).get_result()
