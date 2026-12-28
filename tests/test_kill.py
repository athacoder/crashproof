import json
import os
import sqlite3
import subprocess
import sys
from collections import Counter

import pytest

from crashproof.kill import CODE
from crashproof.sweep import grade, one, points
from crashproof.task import EXPECTED
from crashproof.world import call, running

WRITES = """
import sqlite3, sys
from crashproof.kill import watch_sqlite
watch_sqlite()
db = sqlite3.connect(sys.argv[1])
db.execute("CREATE TABLE t (n INTEGER)"); db.commit()
db.execute("INSERT INTO t VALUES (1)"); db.execute("INSERT INTO t VALUES (2)"); db.commit()
db.execute("SELECT * FROM t").fetchall(); db.commit()
db.execute("INSERT INTO t VALUES (3)"); db.rollback()
db.isolation_level = None
db.execute("INSERT INTO t VALUES (4)")
"""


@pytest.fixture(scope="module")
def world():
    with running() as address:
        yield address


def test_it_dies_before_the_commit_and_only_commits_count(tmp_path):
    kept = []
    for k in (0, 1, 2, 3):
        db, log = tmp_path / f"{k}.db", tmp_path / f"{k}.log"
        env = {**os.environ, "CRASH_AT": str(k), "CRASH_LOG": str(log)}
        code = subprocess.run([sys.executable, "-c", WRITES, str(db)], env=env).returncode
        assert code == (CODE if k else 0)
        con = sqlite3.connect(db)
        made = con.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]
        kept.append([r[0] for r in con.execute("SELECT n FROM t")] if made else None)
        con.close()
        if k == 0:
            assert log.read_text().split("\n")[:-1] == ["save t"] * 3
    assert kept == [[1, 2, 4], None, [], [1, 2]]


def test_the_service_delivers_late_requests_once_and_honours_keys(world):
    do = {"tool": "pay", "args": {}, "key": "k"}
    call(world, "POST", "/a/send", do)
    assert call(world, "POST", "/a/find", {"ref": "r"}) == {"found": False}
    assert len(call(world, "GET", "/a")["ledger"]) == 1
    assert call(world, "POST", "/a/do", do) == {"new": False}
    call(world, "POST", "/a/do", {"tool": "pay", "args": {}})
    call(world, "POST", "/a/do", {"tool": "pay", "args": {}})
    assert len(call(world, "GET", "/a")["ledger"]) == 3


def test_the_grader_tells_the_failures_apart(world):
    jobs = [json.loads(e) for e in EXPECTED.elements()]

    def after(case, effects, finished=True, said=""):
        for tool, args in effects:
            call(world, "POST", f"/{case}/do", {"tool": tool, "args": args})
        return grade("", world, case, finished, said or "x").kind

    assert after("ok", jobs) == "right"
    assert after("less", jobs[1:]) == "missing"
    assert after("more", jobs + jobs[:1]) == "twice"
    assert after("ask", jobs[:2], False, "Unsure: pay") == "asks"
    assert after("die", jobs[:2], False) == "stuck"
    assert sum(Counter(EXPECTED).values()) == 5


@pytest.mark.parametrize("service", ["plain", "key", "find"])
def test_own_runtime_at_every_point(world, service):
    n = len(points("own", world, service))
    kinds = Counter(one("own", world, service, (k,)).kind for k in range(1, n + 1))
    if service == "plain":
        assert set(kinds) == {"right", "asks"}
    else:
        assert kinds == {"right": n}


def test_frameworks_repeat_the_call_that_was_under_way(world):
    events = points("burr", world, "plain")
    k = events.index("after pay agency") + 1
    result = one("burr", world, "plain", (k,))
    assert result.kind == "twice" and len(result.twice) == 1
    assert one("burr", world, "key", (k,)).kind == "right"


def test_an_empty_next_does_not_mean_finished(world):
    """LangGraph saves an answer first and the checkpoint after it. Between the two, `next` is
    empty although nothing has been done yet."""
    events = points("langgraph.next", world, "plain")
    early = range(1, min(i for i, e in enumerate(events) if e.startswith("before")) + 1)
    trusting = [one("langgraph.next", world, "plain", (k,)).kind for k in early]
    resuming = [one("langgraph.sync", world, "plain", (k,)).kind for k in early]
    assert "stuck" in trusting and set(resuming) == {"right"}


def test_an_agent_from_a_file(world, tmp_path):
    """One that remembers nothing does everything again."""
    path = tmp_path / "agent.py"
    path.write_text(
        "from crashproof.task import DONE, act, model\n"
        "def main(run, folder, setting):\n"
        "    for turn in range(9):\n"
        "        for i, name, args in model(turn):\n"
        "            act(name, args, i)\n"
        "    return DONE\n"
    )
    events = points(str(path), world, "key")
    result = one(str(path), world, "key", (len(events),))
    assert result.kind == "twice" and len(result.twice) == 5
