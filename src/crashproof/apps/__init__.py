"""One small agent, written for each framework the way its documentation says."""

import os
from pathlib import Path

from ..guard import Guard, Service
from ..task import act, find


def service() -> Service:
    """What the outside world offers in this case: a key, a way to look, or nothing."""
    kind = os.environ.get("CONTRACT")
    if kind == "key":
        return Service(takes_key=True)
    if kind == "find":
        return Service(find=find, lands_within=0.05)
    return Service()


class LookOnce(Guard):
    """The obvious shortcut, kept to show why the guard does not take it."""

    def _safe_to_repeat(self, key: str) -> bool:
        return not self.service.find(key)


def guarded(run: str, folder: Path, how: str):
    """How a tool acts on the outside world: directly (""), or through a "guard" or "look"."""
    if not how:
        return lambda name, args, call_id, remembered: act(name, args, call_id)
    kind = LookOnce if how == "look" else Guard
    guard = kind(folder / "guard.db", run, service())

    def through(name: str, args: dict, call_id: str, remembered) -> str:
        return guard.once(
            call_id, name, args, lambda key: act(name, args, key, ref=key), remembered
        )

    return through
