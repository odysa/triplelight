"""Independent reader for the two archived warm intersection experiments.

The two packet sets share a request design. No time is compared across releases.
This module does not import the producer, its reducers or its replay code.
"""
from collections import Counter
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
PINS = {
    "A115": "e8255efd90271b798a42fc8e558fc1ff1434e4e71acfa87eee4c97c6cc498539",
    "A116": "6c694566145e5ac6ea9db533c61a69045aa02615854cf99e49225f6d9d5bf55c",
}
ARMS = {
    "A115": ("verified", "cross", "direct", "interval", "direct-lift", "lift"),
    "A116": ("verified", "cross", "direct", "lift", "band", "band-lift"),
}
LABELS = tuple(c + "-" + p for p in ("frozen", "extended") for c in ("bsbm", "lubm", "watdiv"))
NAMES = {
    "frozen": ("p0_heavy p0_rare p0_skew p0_absent_object p1_heavy p1_rare p1_skew "
               "p1_absent_object absent_predicate cross_heavy p0_cross_positive p1_cross_positive").split(),
    "extended": [role + "_" + choice for role in "spo" for choice in ("hit0", "hit1", "miss0", "miss1")],
}
COLUMNS = "round id seat arm pair_first single_ns pair_ns block_ns answer".split()
TABLES = {"A115": {"timers": 108, "groups": 840, "requests": 2160, "omit": 1080},
          "A116": {"timers": 108, "groups": 1140, "requests": 2160, "omit": 1080,
                   "clocks": 2592, "directions": 1080, "balance": 432, "matrix_omit": 225, "primary": 6}}


def check(test, why):
    if not test:
        raise ValueError(why)


def pin(path, expected):
    check(path.is_file() and not path.is_symlink(), "file type")
    data = path.read_bytes()
    check(hashlib.sha256(data).hexdigest() == expected, "untrusted "+path.name)
    return data


def document(data):
    value = json.loads(data)
    normalized = json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n"
    check(normalized.encode() == data, "JSON normalization")
    return value


def read_table(data, count):
    matrix = csv.reader(io.StringIO(data.decode("ascii")), delimiter="\t", strict=True)
    keys = next(matrix)
    check(keys and len(keys) == len(set(keys)), "TSV columns")
    rows = [dict(zip(keys, row, strict=True)) for row in matrix]
    check(len(rows) == count, "TSV denominator")
    return rows


def read_release(version, folder):
    """Select the release before reading its data. An archive cannot set its own authority."""
    check(version in PINS and not folder.is_symlink(), "release")
    index = document(pin(folder/"index.json", PINS[version]))
    check(index["version"] == version and tuple(index["arms"]) == ARMS[version]
          and index["primary"] == ARMS[version][-1] + "/cross", "binary or arm order")
    files = index["files"]
    check(set(files) == {"panel.json.gz"} | {s+".tsv.gz" for s in TABLES[version]}, "file assignment")
    check({p.name for p in folder.iterdir()} == set(files) | {"index.json"}, "directory roster")
    content = {f: gzip.decompress(pin(folder/f, digest)) for f, digest in files.items()}
    panels = document(content["panel.json.gz"])
    check(len(panels) == 6 and tuple(p["label"] for p in panels) == LABELS, "process roster")
    tables = {key: read_table(content[key+".tsv.gz"], size) for key, size in TABLES[version].items()}
    return panels, tables


def sha_rows(rows):
    raw = "".join("\t".join(map(str, row))+"\n" for row in rows).encode()
    return hashlib.sha256(raw).hexdigest()


def valid_int(value):
    return type(value) is int and value >= 0


def validate_requests(requests, routes, packet, version, cohort_index):
    check(len(requests) == 24, "request count")
    check(len(routes) == (24 if version == "A116" else 0), "route length")
    for q, row in enumerate(requests):
        check(len(row) == 6 and all(map(valid_int, row)), "request type")
        axis, left, right, answer, functional, unequal = row
        check(axis == (0 if packet == "frozen" else q//8) and max(left, right) <= 1_000_000
              and answer <= min(left, right) and max(functional, unequal) <= 1, "request shape")
        if q % 2:
            check(requests[q-1] == [axis, right, left, answer, functional, unequal], "reversed operands")
        if packet == "extended":
            check(min(left, right) > 0 and (answer > 0) == (q % 8 < 4), "extension polarity")
        if routes:
            category = routes[q]
            if axis or not unequal or min(left, right) == 0:
                expected = ("free_p" if axis == 1 else "free_o" if axis == 2 else
                            "same_p" if not unequal else "missing")
                check(category == expected, "control route")
            else:
                check(category in {"drive_"+x for x in ("matrix", "cuts", "identity", "constant", "tiny")},
                      "invalid drive route")
                if q % 2 and left != right:
                    check(category == routes[q-1], "smaller side changed")
    if packet == "extended":
        check(sum(r[4] for r in requests) == (2, 4, 4)[cohort_index], "functional controls")
    if routes:
        active = {i for i, route in enumerate(routes) if route == "drive_matrix"}
        check(len(active) == (6 if packet == "frozen" else 4)
              and {q ^ 1 for q in active} == active, "eligible census")


def validate_clock(turns, arms, requests, offset):
    """Check the full Latin schedule and both ordered predecessor censuses."""
    check(len(turns) == 1728, "turn count")
    seats, edges = Counter(), Counter()
    cells = {arm: [[None]*12 for _ in range(24)] for arm in arms}
    for index, row in enumerate(turns):
        check(len(row) == 9 and all(map(valid_int, row[:3]+row[4:])), "timer shape")
        r, q, seat, arm, first, single, pair, block, answer = row
        check(r < 12 and q < 24 and seat < 6 and arm in cells, "clock domain")
        # Recover the original ordinal from the inverse of the five-position rotation.
        check(index == 144*r + 6*((q-5*r) % 24) + seat, "clock order")
        check(first == (q+offset+(r >= 6)) % 2, "interval order")
        check((arms.index(arm)-r-q-offset) % 6 == (0,1,5,2,4,3)[seat], "arm identity")
        check(answer == requests[q][3] and cells[arm][q][r] is None, "answer or duplicate")
        cells[arm][q][r] = (single, pair, block)
        seats[q, first, arm, seat] += 1
        if seat:
            prev = turns[index-1][3]
            check(prev != arm, "self predecessor")
            edges[q, first, prev, arm] += 1
    check(len(seats) == 24*2*36 and set(seats.values()) == {1}, "seat census")
    check(len(edges) == 24*2*30 and set(edges.values()) == {1}, "predecessor census")
    return cells


class Panel:
    """One measured process. Each arm owns a 24-direction by 12-round timer matrix."""
    def __init__(self, version, offset, packet):
        self.version = version
        self.label = LABELS[offset]
        self.arms = ARMS[version]
        self.extended = self.label.endswith("-extended")
        self.requests = packet["requests"]
        self.routes = packet["routes"]
        self.sizes = packet["bytes"]
        self.turns = packet["turns"]
        check(packet["label"] == self.label and set(packet) ==
              {"label","requests","routes","turns","bytes","stdout","diagnostics"}, "panel schema")
        packet_name = self.label.split("-")[1]
        validate_requests(self.requests, self.routes, packet_name, version, offset % 3)
        self.families = tuple(name+"_"+s for name in NAMES[packet_name] for s in ("f","r"))
        check(len(self.sizes) == 6 and all(len(x) == 2 and all(map(valid_int,x)) and x[1] >= x[0] > 0
                                          for x in self.sizes), "byte accounting")
        pairs = ((0,1), (2,4), (3,5)) if version == "A115" else ((0,1), (4,5))
        for left, right in pairs:
            check(self.sizes[left] == self.sizes[right], "wire or retained disagreement")
        diag = [["verified", arm, *size, 24] for arm, size in zip(self.arms,self.sizes,strict=True)]
        check(sha_rows(diag) == packet["diagnostics"], "image commitment")
        self.cells = validate_clock(self.turns, self.arms, self.requests, offset)
        check(sha_rows([COLUMNS, *self.turns]) == packet["stdout"], "schedule commitment")
        check(all(row[7] for row in self.turns), "zero block disqualifies the experiment")

    def groups(self):
        """Derive membership as a partition plus overlapping descriptive controls."""
        subsets = {}
        for q, (axis, left, right, answer, functional, unequal) in enumerate(self.requests):
            minimum = min(left, right)
            names = ["all", "reverse" if q % 2 else "forward", "free_"+"spo"[axis]]
            names.append("positive" if answer else "nonempty_miss" if minimum else "missing")
            if functional and minimum:
                names.append("functional_nonempty")
            if axis == 0 and unequal and minimum:
                names.append("different_predicate_x")
            if self.routes:
                if self.routes[q] == "drive_matrix":
                    names.extend(("band_matrix", "drive_1_8" if minimum <= 8 else
                                  "drive_9_64" if minimum <= 64 else "drive_over_64"))
                else:
                    names.append("band_other")
            for name in names:
                subsets.setdefault(name, []).append(q)
        return subsets
