"""Replay nine CI-pinned W3C path tests without vendoring their sources."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import subprocess
from xml.etree import ElementTree

from . import volume_arq, volume_io, volume_peer
from .capture import canonical
from .volume_packet import typed
from audit_pack import require
from prepare import digest

REVISION = "56076c0efec4c353efcae2971be8f6005294ac64"
PIN = "1e505898fe0d136e9ab6019c0e6c253e4b219a18d896929f61066a705526b191"
SUITE = {
    "pp11": ("pp11", "pp11", "pp11", 4, True),
    "pp12": ("pp12", "pp11", "pp12", 4, True),
    "pp16": ("pp14", "pp16", "pp16", 8, True),
    "pp28a": ("path-3-3", "data-diamond-loop", "diamond-loop-5a", 5, True),
}
for label in ("zero_or_more_set_start", "zero_or_more_set_end", "zero_or_one_set_start",
              "zero_or_one_set_end", "values_and_path"):
    SUITE[label] = (label, "empty", label, 0, False)


def verify(root):
    manifest = (volume_io.EVIDENCE / "w3c.SHA256SUMS").read_bytes()
    require(digest(manifest) == PIN, "different W3C file list")
    for line in manifest.decode().splitlines():
        sha, name = line.split()
        require(digest((root / name).read_bytes()) == sha, "different W3C file")
    text = (root / "manifest.ttl").read_text()
    for label, (question, graph, result, _, approved) in SUITE.items():
        part = text.split("\n:" + label + " ", 1)[1].split("\n:", 1)[0]
        require(f"<{question}.rq>" in part and f"<{result}.srx>" in part and f"<{graph}.ttl>" in part
                and approved == ("dawgt:Approved" in part), "wrong test files")


def expected(root, result):
    data = ElementTree.parse(root / f"{result}.srx")
    terms = "{http://www.w3.org/2005/sparql-results#}"
    names = [x.attrib["name"] for x in data.findall(f"./{terms}head/{terms}variable")]
    bindings = []
    for entry in data.findall(f"./{terms}results/{terms}result"):
        row = {}
        for field in entry:
            [term] = field
            kind = term.tag.removeprefix(terms)
            require(kind in ("literal", "uri") and not term.attrib, "unexpected test term")
            row[field.attrib["name"]] = {"type": kind, "value": term.text}
        require(sorted(row) == sorted(names), "unexpected variables")
        bindings.append(row)
    return canonical({"head": {"vars": names}, "results": {"bindings": bindings}})


def arq(root, tool, directory):
    directory.mkdir()
    runtime = volume_arq.compile_memory(tool, directory)
    by_graph = defaultdict(dict)
    for label, (q, g, _, n, _) in SUITE.items():
        by_graph[g, n][label] = " ".join((root / f"{q}.rq").read_text().split())
    for (graph, n), queries in by_graph.items():
        replies = volume_arq.ask(directory, graph, runtime, root / f"{graph}.ttl", n,
                                 list(queries.values()), model=True)
        for name, (status, body, _) in zip(queries, replies, strict=True):
            yield name, (status, body)


def native(root, binary):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TRIPLELIGHT_", "TL_"))}
    env["RAYON_NUM_THREADS"] = "1"
    for label, (q, graph, _, n, _) in SUITE.items():
        cmd = [binary, ":memory:"]
        if n:
            cmd.extend(["-cmd", f".import {graph}.ttl"])
        query = (root / f"{q}.rq").read_text()
        try:
            reply = subprocess.run([*cmd, "-json", "-batch", "-c", query], env=env, cwd=root, timeout=15,
                                   capture_output=True, check=True)
            require(not n or reply.stderr == f"{n} triples loaded\n".encode(), "unexpected import")
        except subprocess.SubprocessError as exc:
            yield label, (type(exc).__name__, None)
        else:
            yield label, ("ok", reply.stdout)


def oxidized(root, ox):
    require(volume_peer.VERSION == ox.__version__, "different PyOxigraph")
    for label, (q, graph, _, n, _) in SUITE.items():
        store = ox.Store()
        store.load(path=root / f"{graph}.ttl", format=ox.RdfFormat.TURTLE)
        require(len(store) == n, "different graph")
        try:
            body = store.query((root / f"{q}.rq").read_text()).serialize(format=ox.QueryResultsFormat.JSON)
        except Exception as exc:
            yield label, (type(exc).__name__, None)
        else:
            yield label, ("ok", body)


def replay(args):
    root = args.source
    verify(root)
    if args.engine == "arq":
        version = "4.3.2"
        body = dict(arq(root, args.tool, args.scratch))
    elif args.engine == "oxigraph":
        import pyoxigraph
        version = pyoxigraph.__version__
        body = dict(oxidized(root, pyoxigraph))
    else:
        version = digest(args.binary.read_bytes())
        body = dict(native(root, args.binary.resolve()))
    require(body.keys() == SUITE.keys(), "incomplete W3C run")
    results = {}
    for label, (_, _, ref, _, approved) in SUITE.items():
        status, raw = body[label]
        order = label == "pp16"
        control = typed(expected(root, ref), order)
        observed = typed(raw, order) if status == "ok" else None
        results[label] = dict(status=status if status != "ok" else "match" if control == observed else "different",
                              expected=control, observed=observed, approved=approved, ordered=order)
    return dict(suite=REVISION, engine=args.engine, version=version, files=PIN, results=results)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("source", type=Path)
    methods = args.add_subparsers(dest="engine", required=True)
    arq_args = methods.add_parser("arq")
    arq_args.add_argument("tool", type=Path)
    arq_args.add_argument("scratch", type=Path)
    native_args = methods.add_parser("native")
    native_args.add_argument("binary", type=Path)
    methods.add_parser("oxigraph")
    print(json.dumps(replay(args.parse_args()), sort_keys=True, indent=2))
