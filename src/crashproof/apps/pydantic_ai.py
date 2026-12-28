"""Pydantic AI inside a DBOS workflow, with the DBOS capability of its harness package.

Recovery as documented: launching DBOS again resumes unfinished workflows. The documentation says
that tools are not wrapped automatically. Setting `step` decorates them, `plain` forgets to.
"""

from __future__ import annotations

from pathlib import Path

from dbos import DBOS, SetWorkflowID
from pydantic_ai import Agent, RunContext
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai_harness.dbos import DBOSDurability

from ..task import DONE, PROMPT, model
from . import guarded
from .dbos_plain import settings


def ids(messages: list[ModelMessage]) -> list[str]:
    return [p.tool_call_id for m in messages if isinstance(m, ModelResponse)
            for p in m.parts if isinstance(p, ToolCallPart)]  # fmt: skip


async def scripted(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    asked = ids(messages)
    answered = {p.tool_call_id for m in messages if isinstance(m, ModelRequest)
                for p in m.parts if isinstance(p, ToolReturnPart)}  # fmt: skip
    calls = model(sum(isinstance(m, ModelResponse) for m in messages),
                  sum(i not in answered for i in asked))  # fmt: skip
    if not calls:
        return ModelResponse([TextPart(DONE)])
    return ModelResponse([ToolCallPart(n, a, tool_call_id=i) for i, n, a in calls])


def main(run: str, folder: Path, setting: str) -> str:
    wrap, _, guard = setting.partition("-")
    act = guarded(run, folder, guard)
    DBOS(config=settings(folder))
    step = DBOS.step() if wrap == "step" else (lambda f: f)

    @step
    async def do(name: str, args: dict, call_id: str, past: list[str]) -> str:
        return act(name, args, call_id, past)

    agent = Agent(FunctionModel(scripted), name="travel", capabilities=[DBOSDurability()])

    @agent.tool
    async def book(ctx: RunContext, what: str) -> str:
        return await do("book", {"what": what}, ctx.tool_call_id, ids(ctx.messages))

    @agent.tool
    async def pay(ctx: RunContext, to: str, amount: int) -> str:
        return await do("pay", {"to": to, "amount": amount}, ctx.tool_call_id, ids(ctx.messages))

    @agent.tool
    async def email(ctx: RunContext, to: str) -> str:
        return await do("email", {"to": to}, ctx.tool_call_id, ids(ctx.messages))

    @DBOS.workflow()
    async def trip(prompt: str) -> str:
        return (await agent.run(prompt)).output

    DBOS.launch()
    known = DBOS.get_workflow_status(run) is not None
    if known:
        return DBOS.retrieve_workflow(run).get_result()
    with SetWorkflowID(run):
        return DBOS.start_workflow(trip, PROMPT).get_result()
