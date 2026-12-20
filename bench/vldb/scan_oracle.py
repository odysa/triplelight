#!/usr/bin/env python3
"""Regenerate exact four-index UBA100 scan answers from LC_ALL=C sort -u of lubm.nt.

This generator emits the current compact JSON spelling in SPO order. It
only accepts the unescaped IRIs and plain literals in this qualification
dataset. It does not import TripleLight or read a database.
"""
import hashlib
import json
import sys

SOURCE = "18c7d387a6837b9aed29a7f27d3d826c5a92b1e9f71cf2b908b117cdf6abf997"
# (number of rows, complete body bytes, SHA-256)
EXPECTED = {
    "q14": (795970, 75718524, "45e4dec61b38f72fcde323198b9bd67b1718081ec19ac4062983cd65732f1d8f"),
    "types": (2310694, 432812698, "7e2f591f2165a13ba982c1d743ccced34a68ccba52aeefafd035deddfa5c417c"),
    "all": (13409395, 3413522073, "3814453ab9c63d58f668db4ea65fe063d0474ce7ddd6586f964ab8a8afc1cd40"),
}
TYPE = b"<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
STUDENT = b"<http://swat.cse.lehigh.edu/onto/univ-bench.owl#UndergraduateStudent>"


class Body:
    def __init__(self, variables):
        self.rows = self.size = 0
        self.digest = hashlib.sha256()
        names = json.dumps(variables.split(), separators=(",", ":")).encode()
        self.write(b'{"head":{"vars":' + names + b'},"results":{"bindings":[')

    def write(self, b):
        self.size += len(b)
        self.digest.update(b)

    def row(self, b):
        if self.rows:
            self.write(b",")
        self.write(b)
        self.rows += 1

    def finish(self):
        self.write(b"]}}")
        return self.rows, self.size, self.digest.hexdigest()


def term(b):
    if b.startswith(b"<") and b.endswith(b">"):
        return b'{"type":"uri","value":"' + b[1:-1] + b'"}'
    if b.startswith(b'"') and b.endswith(b'"'):
        return b'{"type":"literal","value":' + b + b"}"
    raise ValueError(f"unexpected UBA term {b!r}")


def answers(lines):
    all_rows, types, undergrads = Body("s p o"), Body("s o"), Body("X")
    previous = b""
    for line in lines:
        if line <= previous or not line.endswith(b" .\n") or b"\\" in line:
            raise ValueError(f"expected sorted unique UBA N-Triples, got {line!r}")
        previous = line
        s, p, o = line[:-3].split(b" ", 2)
        subject, obj = term(s), term(o)
        all_rows.row(b'{"s":' + subject + b',"p":' + term(p) + b',"o":' + obj + b"}")
        if p == TYPE:
            types.row(b'{"s":' + subject + b',"o":' + obj + b"}")
            if o == STUDENT:
                undergrads.row(b'{"X":' + subject + b"}")
    return {"q14": undergrads.finish(), "types": types.finish(), "all": all_rows.finish()}


if __name__ == "__main__":
    result = answers(sys.stdin.buffer)
    print(json.dumps(result, indent=2))
    if result != EXPECTED:
        raise SystemExit("sorted input does not reproduce the UBA100 reference")
