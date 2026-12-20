#!/usr/bin/env python3
"""Find patterns provably insensitive to the specified 55-object mapping only."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import hdt
from prepare import cases, digest, manifest
from reference import mapping


class Excluded(Exception):
    pass


def require(condition, reason="other_syntax"):
    if not condition:
        raise Excluded(reason)


class Pattern:
    """Small independent grammar. Only accepted ARQ trees with the same hash can pass."""

    token = re.compile(r"<https?://[A-Za-z0-9./#:_-]+>|\?x[0-9]+|OPTIONAL|[ \t]+|[.{}()/|^+*?!]")

    def __init__(self, query):
        require(query.startswith(b"SELECT * WHERE ") and query.isascii())
        body = query.removeprefix(b"SELECT * WHERE ").decode("ascii")
        tokens = self.token.findall(body)
        require("".join(tokens) == body)
        require("*" not in tokens and "?" not in tokens, "nullable_operator")
        require("!" not in tokens)
        self.tokens = iter(t for t in tokens if not t.isspace())
        self.current = next(self.tokens, None)
        self.predicates = set()

    def take(self, value):
        if self.current != value:
            return False
        self.current = next(self.tokens, None)
        return True

    def term(self, predicate=False):
        value = self.current
        require(value and value.startswith(("<", "?x")))
        if predicate:
            require(value.startswith("<"), "variable_predicate")
            self.predicates.add(digest(value[1:-1].encode()))
        self.take(value)
        return value

    def unary(self):
        inverse = self.take("^")
        if self.take("("):
            path = self.alternative()
            require(self.take(")"))
        else:
            path = self.term(predicate=True)
        if self.take("+"):
            path = f"P({path})"
        return f"I({path})" if inverse else path

    def sequence(self):
        path = self.unary()
        while self.take("/"):
            path = f"S({path},{self.unary()})"
        return path

    def alternative(self):
        path = self.sequence()
        while self.take("|"):
            path = f"A({path},{self.sequence()})"
        return path

    def group(self):
        require(self.take("{"))
        parts = []
        while not self.take("}"):
            if self.take("OPTIONAL"):
                require(parts)
                parts.append("O" + self.group())
            else:
                parts.append(f"T({self.term()},{self.alternative()},{self.term()})")
                require(self.current in (".", "OPTIONAL", "}"))
            self.take(".")
        require(parts)
        return "{" + "".join(parts) + "}"

    def tree_hash(self):
        tree = self.group()
        require(self.current is None and self.predicates)
        return digest(tree.encode())


def encoded(data):
    return (json.dumps(data, indent=2) + "\n").encode()


def inspect_hdt(args, selected, ids):
    with tempfile.TemporaryDirectory(prefix="sensitivity-") as scratch:
        cmd = hdt.java_command(args, scratch)
        cmd.extend(["HdtSensitivity", args.store, args.index / "reverse.foq",
                    str(args.expected_triples), str(args.expected_subjects), *ids])
        # Never include query text or library messages in receipts or errors.
        raw = b"".join(case.query + b"\n" for case in selected)
        result = subprocess.run(cmd, input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=600)
    if result.returncode:
        raise RuntimeError(f"HDT incidence or syntax inspection failed ({result.returncode})")
    header, *trees = result.stdout.decode("ascii").splitlines()
    objects, incidences, *affected = header.split()
    if ((objects, incidences) != ("55", "56") or len(trees) != len(selected)
            or not 1 <= len(affected) <= 56 or len(set(affected)) != len(affected)
            or any(not re.fullmatch("[0-9a-f]{64}", h) for h in affected)):
        raise ValueError("invalid incidence or parser receipt")
    return set(affected), trees


def classify(selected, trees, affected):
    labels, accepted, predicates = {}, {}, set()
    for case, tree in zip(selected, trees, strict=True):
        try:
            pattern = Pattern(case.query)
            value = pattern.tree_hash()
        except Excluded as exc:
            if tree != "excluded":
                raise ValueError(f"parser disagreement at {case.key}") from None
            labels[case.key] = str(exc)
        else:
            if tree != value:
                raise ValueError(f"parser disagreement at {case.key}")
            accepted[case.key] = value
            predicates.update(pattern.predicates)
            labels[case.key] = ("affected_predicate" if affected & pattern.predicates
                                else "disjoint_positive_fragment")
    return labels, accepted, predicates


def counts(corpus, labels):
    totals = {}
    for case in corpus:
        for category in ("all", case.category):
            counter = totals.setdefault(category, Counter())
            counter["selected"] += 1
            counter[labels[case.key]] += 1
    return totals


def stamp(path):
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def collect(args):
    if args.output.exists():
        raise ValueError("choose a new output directory")
    selected = cases(args.source, "full")
    gate = cases(args.source, "gate")
    index = args.index / "reverse.foq"
    before = stamp(args.store), stamp(index)
    source = hdt.identity(args)
    if "classes/HdtSensitivity.class" not in source["artifacts_sha256"]:
        raise ValueError("rebuild the Java tool with HdtSensitivity")
    plan = source.copy()
    language_id, _, _, _, *iri_ids = mapping(args.variant, plan)
    index_sha = hdt.verify_index(args.index, source["hdt_sha256"])
    affected, trees = inspect_hdt(args, selected, [language_id, *iri_ids])
    if before != (stamp(args.store), stamp(index)):
        raise ValueError("source or index changed during the check")
    labels, accepted, predicates = classify(selected, trees, affected)
    full = manifest(selected, "full")
    report = dict(
        scope="Only the specified object mapping. No release equivalence or query execution.",
        dataset=source["dataset"], hdt_sha256=source["hdt_sha256"], index_sha256=index_sha,
        expected_triples=source["expected_triples"], expected_subjects=source["expected_subjects"],
        mapping=plan["graph_variant"], mapping_sha256=plan["mapping_sha256"],
        mapped_objects=55, mapped_triples=56, affected_predicates=len(affected),
        source_commit=full["source_commit"], full_manifest_sha256=digest(encoded(full)),
        gate_manifest_sha256=digest(encoded(manifest(gate, "gate"))),
        identical_positive_trees=len(accepted), positive_predicates=len(predicates),
        affected_in_positive_trees=len(predicates & affected),
        positive_tree_hashes_sha256=digest(encoded(accepted)), cases_sha256=digest(encoded(labels)),
        full=counts(selected, labels), gate=counts(gate, labels),
    )
    args.output.mkdir()
    (args.output / "environment.json").write_bytes(encoded(source))
    (args.output / "cases.json").write_bytes(encoded(labels))
    (args.output / "support.json").write_bytes(encoded(report))
    print(json.dumps(report["full"]["all"], sort_keys=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="verified checkout containing Queries/")
    hdt.add_arguments(parser)
    parser.add_argument("--index", type=Path, required=True, help="verified private HDT reverse index directory")
    parser.add_argument("--variant", type=Path, default=Path(__file__).with_name("variant.json"))
    args = parser.parse_args(argv)
    hdt.validate(parser, args)
    collect(args)


if __name__ == "__main__":
    sys.exit(main())
