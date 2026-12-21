"""Linux residency, cumulative process work and exact typed SELECT receipts."""
from hashlib import sha256
import json
import mmap
import os
from pathlib import Path

import layout_trials as layout
from run_queries import canonical


def require(value, reason):
    if not value:
        raise ValueError(reason)


def residency(store):
    resident = total = 0
    for name in layout.FILES:
        with (store / name).open("rb") as f:
            total += (os.fstat(f.fileno()).st_size + mmap.PAGESIZE - 1) // mmap.PAGESIZE
            resident += layout.resident_pages(f.fileno())
    return dict(resident=resident, pages=total, page_bytes=mmap.PAGESIZE)


def condition(store, cold, smoke):
    if smoke:
        return None
    for _ in range(3):
        if cold:
            layout.evict(store)
        else:
            for name in layout.FILES:
                with (store / name).open("rb") as f:
                    while f.read(1 << 20):
                        pass
        result = residency(store)
        if result["resident"] == (0 if cold else result["pages"]):
            return result
    raise RuntimeError(f"failed cache preparation {result}")


def process(worker, smoke):
    if smoke or worker.proc is None:
        return None
    root = Path("/proc") / str(worker.proc.pid)
    # The comm field may contain spaces and parentheses. Field 3 follows it.
    stat = (root / "stat").read_text().rsplit(")", 1)[-1].split()
    io = {k.rstrip(":"): int(v) for k, v in map(str.split, (root / "io").read_text().splitlines())}
    status = dict(s.split(":", 1) for s in (root / "status").read_text().splitlines())
    return dict(user_ticks=int(stat[11]), system_ticks=int(stat[12]), ticks_per_s=os.sysconf("SC_CLK_TCK"),
                minor=int(stat[7]), major=int(stat[9]), read_bytes=io["read_bytes"],
                write_bytes=io["write_bytes"], rchar=io["rchar"], wchar=io["wchar"],
                hwm_bytes=int(status["VmHWM"].split()[0]) * 1024)


def unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate JSON member")
    return value


def signature(body):
    payload = json.loads(body, object_pairs_hook=unique)
    variables = payload["head"]["vars"]
    require(isinstance(variables, list) and len(set(variables)) == len(variables), "bad head")
    bindings = payload["results"]["bindings"]
    require(isinstance(bindings, list), "bad results")
    for row in bindings:
        require(isinstance(row, dict) and row.keys() <= set(variables), "unexpected binding")
    return canonical(body, False)


class Answers:
    """Deduplicate serialized bytes while checking each occurrence's own expected bag."""

    def __init__(self, directory, cases):
        self.seen = {}
        self.directory = directory
        self.cases = cases

    def check(self, case, response):
        sample, body = response
        if sample["status"] != "ok":
            require(body is None, "partial error body")
            return sample
        require(body is not None, "missing response")
        digest = sha256(body).hexdigest()
        receipt = dict(sample, body_sha256=digest, bytes=len(body))
        if digest not in self.seen:
            (self.directory / digest).write_bytes(body)
            try:
                self.seen[digest] = signature(body)
            except (ValueError, TypeError, KeyError, IndexError):
                self.seen[digest] = None
        typed = self.seen[digest]
        receipt.update(typed=typed)
        if typed is None:
            receipt["status"] = "invalid_answer"
        elif (typed != self.cases[case]["typed"]
              or any(receipt.get(key, typed[0]) != typed[0] for key in ("id_rows", "owned_rows"))):
            receipt["status"] = "mismatch"
        return receipt

