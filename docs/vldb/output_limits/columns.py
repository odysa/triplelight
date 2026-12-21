"""Check mandatory variables in the hash-pinned SELECT corpus using two syntax readers."""

import argparse
from collections import Counter
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from ..rescore import RESULTS
from factor_diagnostic import encoded, write
from factor_hdt_oracle import provenance
from factor_scope import MANIFEST, digest, pinned, require
from sensitivity import Pattern


ROOT = Path(__file__).resolve().parent
SYNTAX = RESULTS / "wd-output-limits/syntax.json"


@dataclass(frozen=True)
class Columns:
    projected: tuple
    required: tuple

    def signature(self):
        return ",".join(self.projected) + "|" + ",".join(self.required)


def classify(query):
    """Recognize the narrow pinned token set. ARQ independently checks the algebra."""
    prefix = b"SELECT * WHERE "
    require(query.startswith(prefix) and query.isascii())
    text = query[len(prefix):].decode("ascii")
    tokens = Pattern.token.findall(text)
    require("".join(tokens) == text and text.startswith("{") and text.endswith("}"))
    projected, required, stack = set(), set(), []
    optional = closed = False
    for token in tokens:
        if token.isspace():
            continue
        require(not closed and (stack or token == "{"))
        require(not optional or token == "{")
        if token == "{":
            stack.append(not optional and (not stack or stack[-1]))
            optional = False
        elif token == "}":
            stack.pop()
            closed = not stack
        elif token == "OPTIONAL":
            optional = True
        elif token.startswith("?x"):
            projected.add(token[1:])
            if stack[-1]:
                required.add(token[1:])
    require(closed and not stack and not optional)
    return Columns(tuple(sorted(projected)), tuple(sorted(required)))


def checked(cases):
    layout = {q.key: classify(q.query) for q in cases}
    require(len(layout) == len(cases) == 2658)
    require(all(q.variables == set(layout[q.key].projected) for q in cases))
    return layout


def certificate(layout):
    rows = [(item.signature() + "\n").encode() for item in layout.values()]
    shapes = Counter((len(x.projected), len(x.required)) for x in layout.values())
    return dict(manifest=MANIFEST, queries=len(layout), shapes=sorted([p, r, n] for (p, r), n in shapes.items()),
                output=digest(b"".join(rows)), arq=digest((ROOT / "Required.java").read_bytes()))


def frozen(cases):
    layout = checked(cases)
    require(encoded(certificate(layout)) == SYNTAX.read_bytes())
    return layout


def replay(cases, tool):
    _, jars = provenance()
    require({str(p.relative_to(tool)): digest(p.read_bytes()) for p in (tool / "lib").glob("*.jar")} == jars)
    layout = checked(cases)
    text = b"".join(c.query + b"\n" for c in cases)
    require(text.count(b"\n") == len(cases) and b"\r" not in text)
    with TemporaryDirectory() as tmp:
        cp = str(tool / "lib" / "*")
        subprocess.run(["javac", "--release", "17", "-d", tmp, "-cp", cp, ROOT / "Required.java"],
                       capture_output=True, timeout=60, check=True)
        java = ["java", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xmx256m",
                "-cp", tmp + os.pathsep + cp, "Required"]
        raw = subprocess.run(java, input=text, capture_output=True, timeout=120, check=True).stdout
    proof = certificate(layout)
    require(raw.splitlines() == [v.signature().encode() for v in layout.values()] and digest(raw) == proof["output"])
    return proof


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("checkout", "tool", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    write(args.output, replay(pinned(args.checkout), args.tool))
