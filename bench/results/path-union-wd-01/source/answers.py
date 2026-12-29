"""Check the disclosed answer counts, archived oracle and complete typed unary responses."""

from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROWS = {"T": 235, "A": 30, "B": 46, "D": 204}
TYPED = "c95a96c24b6ee223150a4f3d470f8831ec687da88d2ac85973ae7aa29eae36e3"
ORACLE = "f9b1aadae8e020b7ed4e84a719fa07c108f95fac8abf6c0837c1f9d3827eb6a5"
PLAN = "ce4e6d200d69c75d9dcd641b8466a1bfb707ba7984890264dd5d721e62611d45"
HDT = "d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f"
WIRE_LIMIT = 32 << 20


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def packed(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def pinned(path, expected, maximum=WIRE_LIMIT):
    need(path.is_file() and not path.is_symlink() and path.stat().st_size <= maximum, "expected a bounded file")
    raw = path.read_bytes()
    need(digest(raw) == expected, "input digest mismatch")
    return raw


def parse(raw):
    def unique(pairs):
        result = dict(pairs)
        need(len(result) == len(pairs), "repeated JSON key")
        return result

    def reject(_):
        raise ValueError("invalid JSON number")

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject)


def bag(raw):
    """All four sealed answers contain IRIs only. Preserve multiplicity, projection and type."""
    need(0 < len(raw) <= WIRE_LIMIT, "response length")
    doc = parse(raw)
    need(type(doc) is dict and set(doc) == {"head", "results"}, "SELECT envelope")
    head = doc["head"]
    need(type(head) is dict and set(head) == {"vars"} and type(head["vars"]) is list and
         len(head["vars"]) == 1, "unary projection")
    column = head["vars"][0]
    need(type(column) is str and column, "variable name")
    result = doc["results"]
    need(type(result) is dict and set(result) == {"bindings"} and type(result["bindings"]) is list
         and len(result["bindings"]) <= 100000, "result cap or envelope")
    rows = []
    for binding in result["bindings"]:
        need(type(binding) is dict and set(binding) == {column}, "missing or extra binding")
        term = binding[column]
        need(type(term) is dict and set(term) == {"value", "type"} and term["type"] == "uri" and
             type(term["value"]) is str and term["value"], "unexpected term")
        term["value"].encode("utf-8")
        rows.append(packed([term])[:-1])
    rows.sort()
    need(len(set(rows)) == len(rows), "duplicate positive path endpoint")
    return column, rows


def typed(value):
    name, rows = value
    raw = b"\n".join([json.dumps([name]).encode("ascii"), *rows])
    return [len(rows), digest(raw)]


def commitment(results):
    need(results.keys() == ROWS.keys(), "incomplete references")
    text = "case\trows\ttyped_sha256\n"
    for name, size in ROWS.items():
        count, measured = typed(results[name])
        need(size == count, "incorrect case cardinality")
        text += f"{name}\t{count}\t{measured}\n"
    return digest(text.encode("ascii"))


def bodies(folder):
    """Compare only the four response bodies of a separate run. Its provenance is unknown."""
    found = {}
    for alias, index in zip(ROWS, (3, 0, 1, 2), strict=True):
        path = folder / f"{index}.srj"
        need(path.is_file() and not path.is_symlink() and path.stat().st_size <= WIRE_LIMIT, "response file")
        found[alias] = bag(path.read_bytes())
    need(commitment(found) == TYPED, "candidate commitment")


def public_counts():
    counts = "case\trows\n" + "".join(f"{k}\t{v}\n" for k, v in ROWS.items())
    need((HERE / "answers.tsv").read_bytes() == counts.encode("ascii"), "case counts")
    need((HERE / "answers.sha256").read_bytes() == (TYPED + "\n").encode("ascii"), "typed commitment")


def transcript(raw, proof):
    """Check the scanner's aggregate accounting, including ordered shared-dictionary codes."""
    need(raw.endswith(b"END\n"), "scanner terminator")
    lines = iter(raw.splitlines())

    def header(tag, count):
        row = next(lines, b"").split()
        need(len(row) == count + 1 and row[0] == tag and all(k.isdigit() for k in row[1:]), "report header")
        return [int(k) for k in row[1:]]

    nodes, arcs, *counts = header(b"H", 6)
    need([nodes, arcs, counts] == [proof["projected_domain"], proof["projected_arcs"], proof["predicate_rows"]]
         and 0 < nodes <= 33580954 and all(counts) and arcs <= sum(counts) <= 1253567798, "projected totals")
    projected = 0
    sets = []
    for expected, record in zip((2, 4, 8, 3), [*proof["controls"], proof["target"]], strict=True):
        mask, edges, components, loops, n = header(b"A", 5)
        need(mask == expected and [edges, components, loops, n] ==
             [record["arcs"], record["components"], record["self_loops"], record["rows"]], "mask record")
        need(0 <= loops <= n <= min(nodes, edges, 100000) and
             nodes - n + int(n > 0) <= components <= nodes - n + (n + loops)//2, "component counts")
        need(edges <= sum(v for i, v in enumerate(counts) if mask & (1 << i)), "predicate count")
        codes = []
        for _ in range(n):
            token = next(lines, b"")
            need(token.isdigit() and 0 < int(token) <= 33580954, "shared dictionary code")
            codes.append(int(token))
        need(codes == sorted(set(codes)), "endpoint order")
        sets.append(set(codes))
        if expected == 3:
            first = proof["controls"][0]
            need(edges >= first["arcs"] and loops >= first["self_loops"], "union containment")
        if expected != 2:
            projected += edges
    need(sets[0] <= sets[-1] and projected == arcs, "projection inclusion")
    need(next(lines, None) == b"END" and next(lines, None) is None, "scanner framing")


def oracle(folder, evidence):
    """Authenticate the historical oracle capture. Recomputing the graph requires separate input."""
    proof = parse(pinned(folder / "receipt.json", ORACLE))
    need(proof["plan"] == PLAN and proof["graph"] == HDT and proof["variant"] == "derived-55-v1",
         "graph or oracle version")
    need(proof["sources"] == evidence["sources"] and proof["binary"] == evidence["binary"], "oracle programs")
    final = parse(pinned(folder / "complete.json", evidence["complete"]))
    need(final["receipt"] == ORACLE and final["summary"] == evidence["summary"] and
         not (folder / "failed.json").exists(), "oracle completion")
    pinned(folder / "reader.input", proof["input"])
    transcript(pinned(folder / "reader.stdout", proof["transcript"]), proof)
    ended = parse(pinned(folder / "reader.exit", evidence["exit"]))
    need(ended["returncode"] == 0 and 0 < ended["peak_rss_kib"] <= 2048 * 1024, "reader exit")
    results = {}
    for alias, index, row in zip(ROWS, (3, 0, 1, 2), [proof["target"], *proof["controls"]], strict=True):
        rows = bag(pinned(folder / f"{index}.srj", row["body"]))
        need(typed(rows) == row["typed"] and row["blank_nodes"] == 0 and row["rows"] == ROWS[alias],
             "typed oracle agreement")
        results[alias] = rows
    need(commitment(results) == TYPED, "oracle commitment")
    return results
