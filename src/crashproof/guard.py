"""Makes a tool act once, across crashes, or say plainly that it cannot know.

Before acting, the intention is written to disk. After acting, the result is. So a restart finds one
of three things: nothing (never tried), a result (done), or an intention without a result. The last
one is the hard case, and only the receiving service can settle it:

- it accepts a key: send the same request again with the same key;
- it can be asked: look whether it was done;
- neither: nobody can know, so a person has to look. `Unsure` is raised, and nothing is repeated.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Collection
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


class Unsure(Exception):
    """This may or may not have happened. Look, then call `Guard.settle`."""

    def __init__(self, call_id: str, tool: str, args: dict):
        super().__init__(call_id, tool, args)  # all three, so that it survives pickling
        self.call_id, self.tool, self.arguments = call_id, tool, args

    def __str__(self) -> str:
        return f"Unsure: {self.tool} {json.dumps(self.arguments)} may or may not have happened"


@dataclass(frozen=True)
class Service:
    """What the receiving side offers. Without either, a crash at the wrong moment needs a person.

    `lands_within` is how many seconds a request can still be on its way after its sender died. A
    look that finds nothing proves nothing before that. If it is not known, a person decides.
    """

    takes_key: bool = False
    find: Callable[[str], bool] | None = None
    lands_within: float | None = None


class Guard:
    def __init__(self, path: Path, run: str, service: Service):
        self.run, self.service = run, service
        self.life = uuid.uuid4().hex  # this process
        self.lock = threading.Lock()  # frameworks run tools in parallel
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=20)
        self.db.execute("PRAGMA synchronous = FULL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS effects (run TEXT, call TEXT, key TEXT, tool TEXT, "
            "args TEXT, life TEXT, result TEXT, PRIMARY KEY (run, call))"
        )

    def once(
        self,
        call_id: str,
        tool: str,
        args: dict,
        do: Callable[[str], str],
        remembered: Collection[str],
    ) -> str:
        """Run `do(key)` unless this call has already been done.

        `remembered` are all call ids in the history as it is now, this one included. Frameworks can
        lose the newest part of it. The model is then asked again and gives the same call a new id.
        A call from an earlier life that the history does not know is that lost call. One it does
        know was finished, so an equal call now is a new one, such as a second instalment.
        """
        if call_id not in remembered:
            # With an incomplete history a second, equal payment would look like the first one.
            raise ValueError("`remembered` must hold every call id in the history, this one too")
        text = json.dumps(args, sort_keys=True)
        with self._transaction():
            row = self.db.execute(
                "SELECT key, life, result FROM effects WHERE run = ? AND call = ?",
                [self.run, call_id],
            ).fetchone() or self._adopt(call_id, tool, text, set(remembered))
            if row is None:
                key, life, result = call_id, self.life, None
                self.db.execute(
                    "INSERT INTO effects VALUES (?, ?, ?, ?, ?, ?, NULL)",
                    [self.run, call_id, key, tool, text, life],
                )
                row = (key, None, None)
        key, life, result = row
        if result is not None:
            return json.loads(result)
        if life is not None and not self._safe_to_repeat(key):
            if self.service.find and self.service.find(key):
                return self._done(call_id, "done before the crash")
            raise Unsure(call_id, tool, args)
        return self._done(call_id, do(key))

    def settle(self, call_id: str, happened: bool) -> None:
        """A person has looked. If it did not happen, the next try does it."""
        if happened:
            self._done(call_id, "confirmed by a person")
        else:
            with self.lock:
                self.db.execute(
                    "DELETE FROM effects WHERE run = ? AND call = ? AND result IS NULL",
                    [self.run, call_id],
                )

    def _adopt(self, call_id: str, tool: str, args: str, remembered: set[str]):
        lost = self.db.execute(
            "SELECT call, key, life, result FROM effects WHERE run = ? AND tool = ? AND args = ? "
            "AND life <> ? ORDER BY rowid",
            [self.run, tool, args, self.life],
        ).fetchall()
        for old, key, life, result in lost:
            if old not in remembered:
                self.db.execute(
                    "UPDATE effects SET call = ?, life = ? WHERE run = ? AND call = ?",
                    [call_id, self.life, self.run, old],
                )
                return key, life, result
        return None

    def _safe_to_repeat(self, key: str) -> bool:
        s = self.service
        if s.takes_key:
            return True
        if s.find is None or s.lands_within is None or s.find(key):
            return False
        time.sleep(s.lands_within)
        return not s.find(key)

    def _done(self, call_id: str, result: str) -> str:
        with self.lock:
            self.db.execute(
                "UPDATE effects SET result = ? WHERE run = ? AND call = ?",
                [json.dumps(result), self.run, call_id],
            )
        return result

    @contextmanager
    def _transaction(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            self.db.execute("COMMIT")
