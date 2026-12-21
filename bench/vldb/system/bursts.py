"""Closed-loop throughput. Verify every result after the last client exits."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
import threading
import time

from framed import Oversized
from worker import Worker, PIPE_STATUSES, post, deadline


class BurstWorker(Worker):
    def pipe_command(self):
        a = self.args
        return [self.binary, "burst-v1", self.mode, a.store, str(a.cache_mb),
                str(a.timeout), str(a.memory_mb), str(a.max_rows), str(a.max_bytes),
                str(a.clients), str(a.iterations), "spill"]


def frames(pipe, mode, clients, iterations, cap):
    label, count, elapsed = pipe.readline(100).decode("ascii").split()
    if label != "burst" or int(count) != clients * iterations or int(elapsed) <= 0:
        raise ValueError("burst header")
    rows = "id_rows" if mode == "ids" else "owned_rows"
    results = []
    for i in range(clients * iterations):
        client, repeat, status, ns, n, size = pipe.readline(128).decode("ascii").split()
        triples = (int(ns), int(n), int(size))
        if ((int(client), int(repeat)) != divmod(i, iterations) or status not in PIPE_STATUSES
                or min(triples) < 0 or int(size) > cap or (status == "ok") != (int(size) > 0)
                or int(ns) > int(elapsed)):
            raise ValueError("burst frame")
        body = pipe.read(int(size))
        if len(body) != int(size):
            raise EOFError("partial burst")
        results.append(({"status": status, f"{mode}_ns": int(ns), rows: int(n)}, body or None))
    return int(elapsed), results


def native(worker, query):
    a = worker.args
    with deadline(worker.wall_limit * a.iterations + a.grace):
        worker.proc.stdin.write(query + b"\n")
        worker.proc.stdin.flush()
        return frames(worker.proc.stdout, worker.mode, a.clients, a.iterations, a.max_bytes)


def http(worker, query):
    # One connection per request as in the serial client. Each client
    # starts its next request before checking answers from earlier ones.
    a = worker.args
    released = []
    barrier = threading.Barrier(a.clients, action=lambda: released.append(time.perf_counter_ns()),
                                timeout=worker.wall_limit)

    def client():
        answers = []
        barrier.wait()
        for _ in range(a.iterations):
            try:
                answers.append(post(worker.port, query, a.max_bytes, worker.wall_limit))
            except (OSError, Oversized, ValueError, EOFError, HTTPException) as error:
                status = "client_timeout" if isinstance(error, TimeoutError) else "transport_error"
                answers.append((dict(status=status, error=type(error).__name__), None))
        return time.perf_counter_ns(), answers

    with ThreadPoolExecutor(max_workers=a.clients) as pool:
        jobs = [pool.submit(client) for _ in range(a.clients)]
        reports = [job.result() for job in jobs]
    elapsed = max(end for end, _ in reports) - released[0]
    return elapsed, [item for _, answers in reports for item in answers]


def run(worker, query):
    return (http if worker.mode == "http" else native)(worker, query)

