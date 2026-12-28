"""Ends this process at the k-th point that matters.

After a crash only two things are left: what was committed to disk, and what was done to the outside
world. So all crashes between two such events leave the same state behind, and ending the process
just before each event, and after the last one, covers every possible crash.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading

CODE = 137
_lock = threading.Lock()
_count = 0
_WRITE = re.compile(
    r"\s*(?:insert\s+(?:or\s+\w+\s+)?into|update(?:\s+or\s+\w+)?|delete\s+from|replace\s+into|"
    r"create\s+\w+(?:\s+if\s+not\s+exists)?|alter\s+table|drop\s+\w+)\s+[\"'`]?(?:main[\"'`]?\.[\"'`]?)?(\w+)",
    re.I,
)
_END = re.compile(r"\s*(?:commit|end\b|release)", re.I)


def point(label: str) -> None:
    """The next thing that happens is an event called `label`."""
    global _count
    with _lock:
        _count += 1
        if path := os.environ.get("CRASH_LOG"):
            with open(path, "a", encoding="utf-8") as f:
                f.write(label + "\n")
        if _count == int(os.environ.get("CRASH_AT", "0")):
            os._exit(CODE)  # no cleanup, no flushing, no goodbyes


class _Connection(sqlite3.Connection):
    """Reports every commit that changes something, whichever library makes it."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._wrote: list[str] = []
        name = str(args[0]) if args else str(kwargs.get("database", ""))
        if ":memory:" not in name:
            super().set_trace_callback(self._saw)

    def _saw(self, sql: str) -> None:
        if m := _WRITE.match(sql):
            self._wrote.append(m[1])
            if not self.in_transaction:  # commits on its own
                self._report()
        elif _END.match(sql) and self._wrote:
            self._report()
        elif re.match(r"\s*rollback\s*;?\s*$", sql, re.I):
            self._wrote.clear()

    def _report(self) -> None:
        tables = ", ".join(list(dict.fromkeys(self._wrote))[:2])
        self._wrote.clear()
        point(f"save {tables}")


def watch_sqlite() -> None:
    """Call before any library opens a database."""
    plain = sqlite3.connect

    def connect(*args, **kwargs):
        kwargs.setdefault("factory", _Connection)
        return plain(*args, **kwargs)

    sqlite3.connect = connect
    sqlite3.dbapi2.connect = connect
