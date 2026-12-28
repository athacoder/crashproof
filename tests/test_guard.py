import pickle
from concurrent.futures import ThreadPoolExecutor

import pytest

from crashproof.guard import Guard, Service, Unsure

PAY = ("pay", {"to": "agency", "amount": 500})


class Shop:
    """A service in memory. `dies` makes the caller crash after the effect."""

    def __init__(self):
        self.done = []

    def do(self, key):
        self.done.append(key)
        return f"receipt {len(self.done)}"

    def do_and_die(self, key):
        self.do(key)
        raise KeyboardInterrupt

    def die_first(self, key):
        raise KeyboardInterrupt


def test_a_finished_call_is_not_repeated(tmp_path):
    shop = Shop()
    for _ in range(2):  # the second time in a new process
        guard = Guard(tmp_path / "g.db", "run", Service())
        assert guard.once("a", *PAY, shop.do, ["a"]) == "receipt 1"
    assert shop.done == ["a"]


def test_two_equal_payments_are_two_payments(tmp_path):
    shop = Shop()
    guard = Guard(tmp_path / "g.db", "run", Service())
    guard.once("a", *PAY, shop.do, ["a"])
    guard.once("b", *PAY, shop.do, ["a", "b"])
    guard = Guard(tmp_path / "g.db", "run", Service())
    guard.once("c", *PAY, shop.do, ["a", "b", "c"])  # the history knows a and b: this is new
    assert shop.done == ["a", "b", "c"]


def test_a_lost_call_comes_back_under_a_new_id(tmp_path):
    shop = Shop()
    guard = Guard(tmp_path / "g.db", "run", Service())
    guard.once("a", *PAY, shop.do, ["a"])
    guard.once("b", *PAY, shop.do, ["a", "b"])
    guard = Guard(tmp_path / "g.db", "run", Service())
    # The framework forgot everything, asked the model again, and got new ids.
    assert guard.once("x", *PAY, shop.do, ["x"]) == "receipt 1"
    assert guard.once("y", *PAY, shop.do, ["x", "y"]) == "receipt 2"
    assert shop.done == ["a", "b"]
    guard.once("z", *PAY, shop.do, ["x", "y", "z"])
    assert shop.done == ["a", "b", "z"]


def test_without_help_it_asks_and_a_person_can_answer_either_way(tmp_path):
    for happened, attempt, expected in [(True, "do_and_die", 1), (False, "die_first", 1)]:
        shop, path = Shop(), tmp_path / f"{happened}.db"
        with pytest.raises(KeyboardInterrupt):
            Guard(path, "run", Service()).once("a", *PAY, getattr(shop, attempt), ["a"])
        guard = Guard(path, "run", Service())
        for _ in range(2):  # it keeps asking until someone has looked
            with pytest.raises(Unsure) as e:
                guard.once("a", *PAY, shop.do, ["a"])
        guard.settle(e.value.call_id, happened)
        guard.once("a", *PAY, shop.do, ["a"])
        assert len(shop.done) == expected


def test_a_key_stays_the_same_when_the_id_changes(tmp_path):
    shop = Shop()
    with pytest.raises(KeyboardInterrupt):
        Guard(tmp_path / "g.db", "run", Service(True)).once("a", *PAY, shop.do_and_die, ["a"])
    Guard(tmp_path / "g.db", "run", Service(True)).once("x", *PAY, shop.do, ["x"])
    assert shop.done == ["a", "a"]  # the service sees the same key twice and acts once


def test_looking_is_only_trusted_when_the_delay_is_known(tmp_path):
    shop = Shop()
    with pytest.raises(KeyboardInterrupt):
        Guard(tmp_path / "g.db", "run", Service()).once("a", *PAY, shop.die_first, ["a"])
    look = shop.done.__contains__
    guard = Guard(tmp_path / "g.db", "run", Service(find=look))
    with pytest.raises(Unsure):  # not there now, but it could still arrive
        guard.once("a", *PAY, shop.do, ["a"])
    guard = Guard(tmp_path / "g.db", "run", Service(find=look, lands_within=0))
    guard.once("a", *PAY, shop.do, ["a"])
    assert shop.done == ["a"]


def test_parallel_tools_can_share_a_guard(tmp_path):
    shop, guard = Shop(), Guard(tmp_path / "g.db", "run", Service())
    ids = [str(i) for i in range(60)]
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(lambda i: guard.once(i, "book", {"n": i}, shop.do, ids), ids))
    assert sorted(shop.done) == sorted(ids)


def test_runs_do_not_see_each_other(tmp_path):
    shop = Shop()
    for run in ("one", "two"):
        Guard(tmp_path / "g.db", run, Service()).once("a", *PAY, shop.do, ["a"])
    assert len(shop.done) == 2


def test_unsure_survives_pickling():
    e = pickle.loads(pickle.dumps(Unsure("a", *PAY)))
    assert e.call_id == "a" and "500" in str(e)


def test_an_incomplete_history_is_refused(tmp_path):
    guard = Guard(tmp_path / "g.db", "run", Service())
    with pytest.raises(ValueError):
        guard.once("a", *PAY, Shop().do, [])
