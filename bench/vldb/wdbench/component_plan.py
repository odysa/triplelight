"""Frozen synthetic and real panels for mandatory-star absence checks.

No graph read is needed to regenerate either plan. The substrate
selector comes from the engine's ignored private-corpus parser test.
"""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import json
from pathlib import Path

from prepare import FILES, REVISION, cases, digest

ROOT = Path(__file__).resolve().parents[2] / "results"
RESULTS = ROOT / "runtime-accounting/component"
MODES = ("ids", "owned")
ARMS = ("off", "scalar", "aligned", "tiny")
LIMITS = {"off": None, "scalar": [4096, 65536], "aligned": [4096, 65536], "tiny": [16, 64]}
BYTES = 32 << 20
CAP = 100_000
ALARM = 10
STARTUP = 30
STORE = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"
TRIPLES = 1_253_567_798
FULL = "e5e81a9a6b7e052da5051b43686696e93606566f17fae0d4e0d94528e9b6816d"
SELECTED = "52ec15536a2b6ce9fa4acdb5b92dc10337628f334e2c765ab5f67702ecbc4532"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def stamp(value):
    return digest(encoded(value))


def print_json(value):
    print(json.dumps(value, sort_keys=True, indent=2))


@dataclass(frozen=True)
class Fixture:
    label: str
    pattern: str
    width: int
    depth: int = 1
    detached: int = 1
    passive: int = 4

    def center(self, i):
        return f"c{2 * i:07}"

    def answer(self):
        # Only the designated endpoint in a positive arm can match all
        # spokes. The duplicate variant has two distinct intermediates.
        if self.pattern not in ("first", "last", "duplicate"):
            return []
        i = self.width - 1 if self.pattern == "last" else 0
        return [(self.center(i), "leaf", f"z{j}") for j in range(self.passive)] * (
            2 if self.pattern == "duplicate" else 1
        )

    def text(self):
        a = "?x <urn:f> <urn:A>"
        b = "<urn:B> <urn:h> ?x"
        if self.pattern == "reversed":
            a, b = b, a
        path = "(<urn:p>/(<urn:q>)*)" if self.pattern != "direct" else "(<urn:q>)*"
        return (
            f"SELECT ?x ?leaf ?z WHERE {{ ?x <urn:l> ?leaf . {a} . {b} . "
            f"<urn:s> <urn:g> ?z . ?x {path} <urn:v0> }}"
        ).encode()

    def graph(self):
        def triples():
            yield "v0", "q", "v0"
            for i in range(1, self.depth):
                yield f"v{i}", "q", f"v{i - 1}"
            if self.depth > 1:
                yield "v0", "q", f"v{self.depth - 1}"
            # Interleave potential leading centers and off-list odd
            # sentinels. Dictionary insertion and lexical order agree.
            for i in range(self.width):
                c = self.center(i)
                yield c, "p", f"v{self.depth - 1}"
                hit = (
                    self.pattern in ("first", "duplicate")
                    and i == 0
                    or self.pattern == "last"
                    and i == self.width - 1
                )
                if self.pattern in ("fragmented", "reversed"):
                    yield f"c{2 * i + 1:07}", "f", "A"
                if hit or self.pattern == "free":
                    yield c, "f", "A"
                if self.pattern not in ("fragmented", "reversed"):
                    yield "B", "h", c
                if self.pattern != "free":
                    yield c, "l", "leaf"
                if hit and self.pattern == "duplicate":
                    yield c, "p", "v0"
            # Satisfy every spoke on another component of the graph.
            # These centers are never connected to the anchor.
            for i in range(self.detached):
                c = f"d{i}"
                yield c, "p", "away"
                yield c, "f", "A"
                yield "B", "h", c
                yield c, "l", "leaf"
            for j in range(self.passive):
                yield "s", "g", f"z{j}"

        return "".join(f"<urn:{s}> <urn:{p}> <urn:{o}> .\n" for s, p, o in triples()).encode()


def fixtures():
    for pattern in ("gap", "fragmented", "reversed", "free", "first", "last", "duplicate", "direct"):
        for pressure in (False, True):
            size = "large" if pressure else "small"
            yield Fixture(
                pattern + "-" + size,
                pattern,
                256,
                3 if pattern == "duplicate" else 1,
                768 if pressure else 1,
                1024 if pressure else 4,
            )
    for depth in (16, 17, 4096, 4097):
        yield Fixture(f"depth-{depth}", "gap", 1, depth)
    for width in (16380, 16384):
        yield Fixture(f"work-{width}", "free", width)


def tickets(n, repeats):
    for i in range(n):
        for repeat in range(repeats):
            # Rotate both interfaces and policy order. The second
            # synthetic pass traverses the policy order in reverse.
            for side in range(len(MODES)):
                mode = MODES[(i + side + repeat) % len(MODES)]
                for j in range(len(ARMS)):
                    index = (i + side + j) % len(ARMS)
                    arm = ARMS[index] if repeat == 0 else ARMS[-index - 1]
                    yield repeat, i, mode, arm


def histories():
    base = ROOT / "vldb-wave75"
    raw = dict(
        ids=base / "sweep7-ids.json",
        http=base / "sweep7-http.json",
        labels=ROOT / "crj-corpus/memory/summary.json",
    )
    return {k: p.read_bytes() for k, p in raw.items()}


def inputs(source, keys):
    roster = json.loads(keys.read_text())
    require(len(set(roster)) == len(roster) == 20 and stamp(sorted(roster)) == SELECTED, "wrong AST cohort")
    all_cases = cases(source, "full")
    require(
        len(all_cases) == 2658 and stamp(sorted(digest(c.query) for c in all_cases)) == FULL,
        "changed input",
    )
    selected = [c for c in all_cases if digest(c.query) in roster]
    require(
        len(selected) == 20 and stamp(sorted(digest(c.query) for c in selected)) == SELECTED,
        "wrong case set",
    )
    archives = histories()
    history = {m: json.loads(archives[m])["modes"][m]["outcomes"] for m in ("ids", "http")}
    labels = json.loads(archives["labels"])["labels"]
    members = []
    for case in sorted(selected, key=lambda c: digest(c.query)):
        before = [history[m][case.key] for m in ("ids", "http")]
        if before == ["memory_limit", "memory_limit"]:
            grade = {"unresolved": "unresolved", "star_witness": "index_over"}[labels[case.key]]
        else:
            grade = "controls"
        members.append((case, grade, before))
    require(
        Counter(g for _, g, _ in members) == dict(unresolved=13, index_over=4, controls=3),
        "different controls",
    )
    return members


def registration():
    panel = []
    for f in fixtures():
        graph = f.graph()
        panel.append(
            dict(
                **asdict(f),
                query_sha256=digest(f.text()),
                graph_sha256=digest(graph),
                triples=graph.count(b"\n"),
                expected_rows=len(f.answer()),
            )
        )
    synthetic = list(tickets(len(panel), 2))
    actual = list(tickets(20, 1))
    return dict(
        format="component-panel-v1",
        limits=LIMITS,
        memory=BYTES,
        max_bytes=BYTES,
        max_rows=CAP,
        timeout_seconds=8,
        wall_seconds=ALARM,
        startup_seconds=STARTUP,
        cache_mib=1024,
        synthetic=panel,
        synthetic_attempts=len(synthetic),
        synthetic_order=stamp(synthetic),
        real_attempts=len(actual),
        real_order=stamp(actual),
        source=REVISION,
        files={k: v[1] for k, v in FILES.items()},
        all_inputs=FULL,
        selected=SELECTED,
        store=STORE,
        triples=TRIPLES,
        groups=dict(unresolved=13, index_over=4, controls=3),
        historical={k: digest(v) for k, v in histories().items()},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roster", nargs=2, metavar=("SOURCE", "KEYS"), type=Path)
    args = parser.parse_args()
    if args.roster:
        inputs(*args.roster)
    print_json(registration())
