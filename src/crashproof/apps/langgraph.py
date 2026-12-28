"""LangGraph's ready-made agent with its SQLite checkpointer.

Recovery as documented: invoke the same thread with `None` to go on from the last checkpoint. The
setting is the durability mode: sync, async (the default) or exit. Setting `next` is sync, but first
looks at `get_state(...).next`, which the documentation says is empty when the graph is complete.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.prebuilt import InjectedState

from ..task import DONE, PROMPT, model
from . import guarded


class Scripted(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        asked = ids(messages)
        answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
        turn = sum(isinstance(m, AIMessage) for m in messages)
        calls = model(turn, sum(i not in answered for i in asked))
        said = AIMessage(
            "" if calls else DONE,
            tool_calls=[{"id": i, "name": n, "args": a} for i, n, a in calls],
        )
        return ChatResult(generations=[ChatGeneration(message=said)])


Id = Annotated[str, InjectedToolCallId]
Messages = Annotated[list, InjectedState("messages")]


def ids(messages: list) -> list[str]:
    return [c["id"] for m in messages if isinstance(m, AIMessage) for c in m.tool_calls]


def main(run: str, folder: Path, setting: str) -> str:
    durability, _, guard = setting.partition("-")
    act = guarded(run, folder, guard)

    @tool
    def book(what: str, call_id: Id, past: Messages) -> str:
        """Book something."""
        return act("book", {"what": what}, call_id, ids(past))

    @tool
    def pay(to: str, amount: int, call_id: Id, past: Messages) -> str:
        """Pay someone."""
        return act("pay", {"to": to, "amount": amount}, call_id, ids(past))

    @tool
    def email(to: str, call_id: Id, past: Messages) -> str:
        """Send an email."""
        return act("email", {"to": to}, call_id, ids(past))

    with SqliteSaver.from_conn_string(str(folder / "graph.db")) as saver:
        graph = create_agent(Scripted(), [book, pay, email], checkpointer=saver)
        config = {"configurable": {"thread_id": run}}
        started = saver.get_tuple(config) is not None
        if durability == "next":
            durability = "sync"
            state = graph.get_state(config)
            if started and not state.next:
                return state.values["messages"][-1].content
        first = None if started else {"messages": [("user", PROMPT)]}
        out = graph.invoke(first, config, durability=durability)
        return out["messages"][-1].content
