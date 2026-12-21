"""Predeclared comparisons across index and execution choices for the same graph."""
from hashlib import sha256
import json

from plan import MODES, packed

VERSION = "packed-gap-v1"
SHAPES = {
    "36-shared": ("?x :leaf :first . ?x :leaf :second", 4),
    "37-coupled": ("?x :leaf :second . ?x :third :yes . ?x :even :yes", 12),
    "38-output": ("?x :leaf :second . ?x :third :yes . :origin :reverse ?x", 60),
}


def extra(n, ns, node):
    """A two-donor intersection, a local/donor mix and explicit output."""
    queries, answers = {}, {}
    for name, (body, stride) in SHAPES.items():
        select = "?x" if name == "38-output" else "(COUNT(*) AS ?n)"
        queries[name] = f"PREFIX : <{ns}>\nSELECT {select} WHERE {{ {body} }}\n"
        count = (n - 1) // stride + 1
        if select == "?x":
            digest = sha256(b'["x"]')
            for i in range(0, n, stride):
                row = [{"type": "uri", "value": node(i)}]
                digest.update(b"\n" + json.dumps(row, sort_keys=True, separators=(",", ":")).encode())
        else:
            digest = sha256(b'["n"]')
            row = [{"type": "literal", "value": str(count),
                    "datatype": "http://www.w3.org/2001/XMLSchema#integer"}]
            digest.update(b"\n" + json.dumps(row, sort_keys=True, separators=(",", ":")).encode())
            count = 1
        answers[name] = [count, digest.hexdigest()]
    return queries, answers


def kernel(mode, projection="off", gaps="off"):
    return packed(mode, FILTER="fence", MULTI="feedback", SOURCE=projection, GAPS=gaps)


KERNELS = {
    "off": {},
    "decoded": kernel("decoded"),
    "stream": kernel("stream"),
    "local": kernel("stream", "local"),
    "shared": kernel("stream", "shared"),
    "lane": kernel("stream", "all"),
    "words": kernel("stream", "all", "words"),
    "reuse": kernel("reuse", "all", "words"),
}
MATRIX = {
    "control": ("off", "decoded", "stream", "reuse"),
    "shared": ("off", "decoded", "stream", "lane", "reuse"),
    "adaptive": ("off", "decoded", "stream", "lane", "words", "reuse"),
    "combined": ("off", "decoded", "stream", "local", "shared", "lane", "words", "reuse"),
}
POLICIES = {"main": ("main", {}), **{
    f"{name}-{policy}": (name, KERNELS[policy]) for name, options in MATRIX.items() for policy in options}}
PANELS = {
    "cross": (("01-dense", "05-three", "16-sparse-pair", *SHAPES), tuple(POLICIES)),
    "sensitive": (("02-holes", "20-scattered", "34-eight", "35-emit"), (
        "main", "control-off", "control-stream", "shared-lane", "adaptive-off", "adaptive-lane",
        "adaptive-words", "combined-off", "combined-decoded", "combined-lane", "combined-words",
        "combined-reuse")),
}


def sessions():
    """Pair two reverse passes, leaving fresh workers independent across queries."""
    for m, mode in enumerate(MODES):
        for panel, (names, arms) in PANELS.items():
            for index, query in enumerate(names):
                start = (index + m) % len(arms)
                order = arms[start:] + arms[:start]
                for turn, sequence in enumerate((order, order[::-1])):
                    for arm in sequence:
                        yield dict(panel=panel, mode=mode, query=query, arm=arm, turn=turn)


def controls(arms, arm):
    """Main, execution disabled and each predecessor on the same store."""
    name, _ = POLICIES[arm]
    result = ["main", "control-off"]
    if name in MATRIX:
        for policy in MATRIX[name]:
            other = name + "-" + policy
            if other == arm:
                break
            if other in arms:
                result.append(other)
    return tuple(dict.fromkeys(result))
