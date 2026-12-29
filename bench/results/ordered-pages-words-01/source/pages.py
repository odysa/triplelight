"""Regenerate exactly the 640 page requests from the published dependency-review inputs."""

import csv
import hashlib
import json
import runpy
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1]
HEAD = ["action", "event", "x", "y"]
FORMS = "tirs"
PANELS = {"random": 320, "stress": 160, "deep": 160}
REQUESTS = {
    "random": "d5f9e11a6b347a62fcc331565c0b2154b8af0adc7a1baebff9789d314cb2da2f",
    "stress": "ec689401fbae8c5bbe27a63a553310670c845794331b8e353d14f0c43753dc3d",
    "deep": "abac5c1e85a27eec3c53516c971c3fa52fc1b0842f21ecc0395c9e4c9f8f9313",
}
WHOLE = {
    "source/generate.py": "50968de2c27c873fa1aba99b41376b1d1e3611fcf5a1720e90ca41f7dc551cb7",
    "source/observed-store.sha256": "05754f539ace6f01a29bda5821687eadf83351a5e53516a62c6461f3bc11e686",
    "answers.tsv": "5abf0bcfda9231c5529723e1085692734127bed8b14865907c10a6e13640b5be",
    "diagnostics.tsv": "8a1bac7165cbbff15f94e5f82cb5284dea10f43e39bc9ace6906c5435183aee3",
    "proof.py": "789178ae0d6f40fef0598e15d9529fcf4f466a82e7bbe9f7b9f91d45565aa6a3",
    "receipts.py": "b2cecef16a78dcab7d89df4d136bd7b6f82cf6c0208e67d4b606502977c1d755",
}
GRAPH = "43d6bc928e136917a74c47ce17a670d1c0085786afa57a259a48562671f439d4"
ANSWERS = "eb1706e9cfbf84868875c5ca95741dad1a31bc2b392d8a74df77c7ec1c1d7792"
SELECTION = "f3b38690b1e9411d5a187099bd50c6b860c8105d460c582f7594e3c346c9dbe5"


def require(test, reason):
    if not test:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    require(path.is_file() and not path.is_symlink(), f"missing or linked {path.name}")
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def table(path):
    with path.open(encoding="ascii", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def whole(results):
    folder = results / "ordered-groups-01"
    for rel, pin in WHOLE.items():
        require(file_hash(folder / rel) == pin, f"whole input drift in {rel}")
    fn = runpy.run_path(str(folder / "source/generate.py"))["requests"]
    requests = dict(fn())
    answers = table(folder / "answers.tsv")
    work = table(folder / "diagnostics.tsv")
    names = [r["action"] for r in answers]
    require(
        len(set(names)) == len(names) == 40 and names == [r["action"] for r in work],
        "action order",
    )
    require(
        list(requests) == [f"{f}-{a}" for a in names for f in FORMS], "request order"
    )
    return list(requests.values()), answers, work


def sample(action, n):
    """Deterministic ranks without replacement, with rejection of the incomplete top interval."""
    offsets = []
    for j in [1, 2]:
        m = n - 31 - len(offsets)
        counter = 0
        while True:
            text = (
                f"TripleLight/ordered-add-drop/offsets/v1\n{action}\n{j}\n{counter}\n"
            )
            word = int(digest(text.encode("ascii")), 16)
            if word < (2**256 // m) * m:
                break
            counter += 1
        value = word % m
        offsets.append(value + int(bool(offsets) and value >= offsets[0]))
    return offsets


@dataclass(frozen=True)
class Request:
    panel: str
    ordinal: int
    offset: int
    query: bytes
    body_sha256: str
    typed_sha256: str
    work: dict
    mapped: int
    max_scans: int | None

    @property
    def label(self):
        return f"{self.ordinal:03d}"

    @property
    def form(self):
        return FORMS[self.ordinal % 4]


def roster_bytes(requests):
    return b"".join(r.label.encode("ascii") + b"\t" + r.query for r in requests)


def build(results=RESULTS):
    requests, refs, work = whole(results)
    require(
        file_hash(HERE / "answers.tsv") == ANSWERS
        and file_hash(HERE / "selection.tsv") == SELECTION,
        "page inputs",
    )
    positions = iter(table(HERE / "selection.tsv"))
    answers = iter(table(HERE / "answers.tsv"))
    panels = {}
    for panel, n in PANELS.items():
        queries = []
        for start in range(0, n, 4):
            half, action = divmod(start // 4, 40)
            row = next(positions)
            check = (row["panel"], int(row["half"]), int(row["action"]))
            require(check == (panel, half, action), "selection order")
            offset = int(row["offset"])
            mapped = int(row["mapped"])
            ref = refs[action]
            size = int(ref["rows"])
            fields = {k: int(v) for k, v in work[action].items() if k != "action"}
            require(size == fields["rows"] and 0 <= offset <= size - 32, "window")
            require(
                (mapped >= 32 if fields["x_keys"] < fields["y_keys"] else mapped == 0),
                "remap",
            )
            maximum = None
            if panel == "random":
                require(offset == sample(ref["action"], size)[half], "random start")
            elif panel == "deep":
                require(offset == size - 32, "deep start")
            else:
                maximum = int(row["max_scans"])
            hashes = set()
            for j in range(4):
                i = start + j
                base = requests[i % 160].removesuffix(b"\n")
                require(base.endswith(b" ORDER BY ?action ?event ?x ?y"), "order")
                raw = base + f" LIMIT 32 OFFSET {offset}\n".encode("ascii")
                answer = next(answers)
                require(
                    (answer["panel"], int(answer["ordinal"])) == (panel, i),
                    "answer order",
                )
                require(
                    (int(answer["rows"]), int(answer["body_bytes"])) == (32, 6373),
                    "page dimensions",
                )
                body, typed = answer["body_sha256"], answer["typed_sha256"]
                hashes.add((body, typed))
                queries.append(
                    Request(panel, i, offset, raw, body, typed, fields, mapped, maximum)
                )
            require(len(hashes) == 1, "spelling disagreement")
        require(len(set(q.query for q in queries)) == n, "duplicate text")
        require(
            digest(roster_bytes(queries)) == REQUESTS[panel],
            "registered request digest",
        )
        panels[panel] = queries
    require(
        next(positions, None) is None and next(answers, None) is None, "extra inputs"
    )
    return panels


def status(requests):
    lines = ["name\tstatus\trows\tsha256\n"]
    lines.extend(f"{q.label}\tok\t32\t{q.typed_sha256}\n" for q in requests)
    return "".join(lines).encode("ascii")


def export(folder, requests):
    folder.mkdir()
    (folder / "queries").mkdir()
    (folder / "requests.tsv").write_bytes(roster_bytes(requests))
    (folder / "expected-status.tsv").write_bytes(status(requests))
    for q in requests:
        (folder / "queries" / (q.label + ".rq")).write_bytes(q.query)


def check_body(raw, q, parse=True):
    require(len(raw) == 6373 and digest(raw) == q.body_sha256, "wire response")
    if not parse:
        return
    doc = json.loads(raw)
    require(doc["head"] == {"vars": HEAD} and set(doc) == {"head", "results"}, "header")
    rows = doc["results"]["bindings"]
    require(set(doc["results"]) == {"bindings"} and len(rows) == 32, "page length")
    typed = hashlib.sha256()
    for row in rows:
        require(set(row) == set(HEAD), "binding domain")
        values = []
        for field in HEAD:
            v = row[field]
            require(set(v) == {"type", "value"} and v["type"] == "uri", "non-IRI")
            values.append(v["value"])
        typed.update(("\t".join(values) + "\n").encode("ascii"))
    require(typed.hexdigest() == q.typed_sha256, "ordered terms")
