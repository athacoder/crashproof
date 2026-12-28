"""The outside world: a service that books, charges and emails, and writes down what it did.

It runs in its own process, so it outlives the agent. Each case has its own ledger.
"""

from __future__ import annotations

import json
import threading
from collections import defaultdict
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse


class World(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128

    def __init__(self, port: int = 0):
        super().__init__(("127.0.0.1", port), Handler)
        self.lock = threading.Lock()
        self.ledger: dict[str, list[dict]] = defaultdict(list)
        self.flying: dict[str, list[dict]] = defaultdict(list)  # sent, but not yet landed
        self.asked: dict[str, int] = defaultdict(int)  # calls to the model

    def handle_error(self, request, client_address) -> None:
        pass  # agents die in the middle of a request; that is the point

    def land(self, case: str) -> None:
        for effect in self.flying.pop(case, []):
            self.commit(case, effect)

    def commit(self, case: str, effect: dict) -> bool:
        """Write the effect down, unless the caller gave a key that was used before."""
        key = effect.get("key")
        if key and any(e.get("key") == key for e in self.ledger[case]):
            return False
        self.ledger[case].append(effect)
        return True


class Handler(BaseHTTPRequestHandler):
    server: World
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:
        pass

    def answer(self, body) -> None:
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        w = self.server
        _, case, verb = self.path.split("/")
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with w.lock:
            if verb == "model":
                w.asked[case] += 1
                out = {"n": w.asked[case]}
            elif verb == "send":  # on its way: lands when the caller waits for it, or later
                w.flying[case].append(body)
                out = {}
            elif verb == "land":
                w.land(case)
                out = {}
            elif verb == "find":
                found = any(e.get("ref") == body["ref"] for e in w.ledger[case])
                out = {"found": found}
                w.land(case)  # whatever was still on its way arrives just after the look
            elif verb == "do":
                out = {"new": w.commit(case, body)}
                w.land(case)  # an older request arrives after this one
            else:
                raise ValueError(verb)
        self.answer(out)

    def do_GET(self) -> None:
        case = self.path.strip("/")
        with self.server.lock:
            self.server.land(case)
            body = {"ledger": self.server.ledger[case], "asked": self.server.asked[case]}
        self.answer(body)


def call(address: str, method: str, path: str, body=None):
    url = urlparse(address)
    con = HTTPConnection(url.hostname, url.port, timeout=20)
    try:
        con.request(method, path, None if body is None else json.dumps(body))
        return json.loads(con.getresponse().read())
    finally:
        con.close()


@contextmanager
def running():
    """The world on a thread of this process. The agents run in processes of their own."""
    world = World()
    threading.Thread(target=world.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{world.server_port}"
    finally:
        world.shutdown()
        world.server_close()
