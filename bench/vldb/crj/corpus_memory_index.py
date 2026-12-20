"""Private, read-only, bounded prefix queries over four stored orders."""
from collections import Counter
from contextlib import contextmanager
from functools import lru_cache
import hashlib
import os
import signal
import subprocess
import time

from corpus_pack import digest, require, uint

ORDERS = {"spo": (0, 1, 2), "osp": (2, 0, 1), "pso": (1, 0, 2), "pos": (1, 2, 0)}
MAX_CALLS = 60_000
RSS_KIB = 2 * 1024 * 1024
WALL_SECONDS = 90


def prefix(atom, variable=None):
    """All fixed terms must come first. A seek binds the next column."""
    fixed = sum(isinstance(t, int) for t in atom)
    require(fixed > 0, "no unanchored probe")
    for name, order in ORDERS.items():
        key = tuple(atom[i] for i in order[:fixed])
        if all(isinstance(t, int) for t in key):
            if variable is None or (fixed < 3 and atom[order[fixed]] == variable):
                return name, key
    return None


class Index:
    def __init__(self, exchange):
        self.calls = Counter()
        self.transcript = hashlib.sha256()

        @lru_cache(maxsize=8192)
        def ask(command, *args):
            require(self.calls.total() < MAX_CALLS, "global probe budget")
            self.calls[command] += 1
            request = " ".join(map(str, (command, *args)))
            require("\n" not in request and len(request.encode()) < 16384, "invalid probe line")
            value = exchange(command, *args)
            require(uint(value) or (value is None and command != "count"), "invalid probe reply")
            self.transcript.update(f"{request}\n{value}\n".encode())
            return value

        self.ask = ask

    def resolve(self, iri):
        value = self.ask("iri", iri)
        return -1 if value is None else value

    def count(self, atom):
        if -1 in atom:
            return 0
        name, key = prefix(atom)
        return self.ask("count", name, *key)

    def seek(self, atom, var, target):
        if -1 in atom:
            return None
        name, key = prefix(atom, var)
        candidate = self.ask("seek", name, *key, target)
        require(candidate is None or candidate >= target, "backward seek")
        return candidate


@contextmanager
def opened(executable, store, manifest):
    """Guard a trusted example process, including startup and blocked reads."""
    def check_store():
        require(digest((store / "MANIFEST").read_bytes()) == manifest, "unexpected snapshot")
    check_store()
    start = time.monotonic()
    with subprocess.Popen([executable, store], text=True, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, env=dict(os.environ, RAYON_NUM_THREADS="1")) as process:
        def guard(*_):
            require(time.monotonic() - start < WALL_SECONDS, "probe time limit")
            info = subprocess.run(["ps", "-o", "rss=", "-p", str(process.pid)], capture_output=True,
                                  text=True, timeout=2)
            require(info.returncode == 0 and int(info.stdout) <= RSS_KIB, "probe RSS guard")
            signal.setitimer(signal.ITIMER_REAL, 0.2)

        def exchange(command, *args):
            process.stdin.write(" ".join(map(str, (command, *args))) + "\n")
            process.stdin.flush()
            reply = process.stdout.readline()
            if reply == "-\n":
                return None
            require(reply.endswith("\n") and reply[:-1].isdecimal(), "invalid probe reply")
            return int(reply)

        previous = signal.signal(signal.SIGALRM, guard)
        try:
            guard()
            require(process.stdout.readline() == "triples 1253567798\n", "unexpected graph")
            yield Index(exchange)
            signal.setitimer(signal.ITIMER_REAL, 0)
            process.stdin.close()
            require(process.wait(timeout=2) == 0, "probe failed")
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
            if process.poll() is None:
                process.kill()
    check_store()
