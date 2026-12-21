"""Check the executable equality fixtures, separate from all official SP² queries."""
import argparse
from hashlib import sha256
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from answers import checked
from equality import cases, expected, graph, requests
from prepare import digest, require
import reference
from runtime import Measured, controls, options, session, storage
from trial import BINS, FLAGS, POLICY, probe, query_args, release


def execute(mode, binary, limits, worker, name, case, engine):
    oracle = expected(name, case)
    with session(mode, binary, limits, worker) as subject:
        for shape, text in requests(name):
            if mode in ("ids", "owned") and shape == "ask" or mode == "ask" and shape != "ask":
                continue
            wire = text.encode()
            result, body = subject.ask(wire)
            answer = checked("q12" if shape == "ask" else "q", result, body)
            answer.pop("ref_rows", None)
            yield dict(engine=engine, mode=mode, case=name, query=shape,
                       request=sha256(wire).hexdigest(), result=answer,
                       matches=answer.get("answer") == oracle[shape])


def run(args):
    policy_path = Path(__file__).with_name("policy.json")
    require(digest(policy_path) == POLICY, "policy changed")
    policy = json.loads(policy_path.read_text())
    if args.java:
        references, _ = reference.subjects(args.java, None, None)
        yield dict(subjects=references)
    else:
        name, folder = args.release
        folder = Path(folder)
        settings = policy if name == "system" else {"build": {}, "query": {}}
        extra = {"ask": probe(args.ask, name)[1]} if args.ask else {}
        require(name in ("main", "system"), "invalid release label")
        require(args.revision is None or re.fullmatch("[0-9a-f]{40}", args.revision), "need a full revision")
        metadata = release(name, folder, pin=args.revision, http_only=args.http_only)
        yield dict(subjects=metadata, policy=settings, **extra)
    for family, case in cases():
        with TemporaryDirectory() as work:
            source = Path(work) / "graph.nt"
            triples = list(graph(case))
            source.write_text("\n".join(triples) + "\n")
            yield dict(case=family, graph=digest(source), triples=len(triples))
            if args.java:
                _, commands = reference.subjects(args.java, source, source)
                with controls({}):
                    for engine, command in commands.items():
                        yield from execute("ref", command, options(len(triples), reference.TIMEOUT),
                                           reference.Reference, family, case, engine)
            else:
                store = Path(work) / "db"
                with controls(settings["build"]):
                    storage.measure(name, [folder / "triplelight", "build-disk", source, store, *FLAGS])
                with controls({}):
                    storage.measure(name, [folder / "triplelight", "verify", store])
                commands = ({"ask": probe(args.ask, name)[0]} if args.ask else
                            {mode: folder / binary for mode, binary in BINS.items()})
                if args.http_only:
                    commands = {"http": commands["http"]}
                with controls(settings["query"]):
                    limits = query_args(len(triples), store, settings["query"])
                    for mode, command in commands.items():
                        yield from execute(mode, command, limits, Measured, family, case, name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--java", type=Path)
    group.add_argument("--release", nargs=2, metavar=("LABEL", "FOLDER"))
    parser.add_argument("--ask", type=Path)
    parser.add_argument("--revision", help="require this exact new release revision for follow-up checks")
    parser.add_argument("--http-only", action="store_true")
    arguments = parser.parse_args()
    require(not (arguments.revision or arguments.http_only) or (arguments.release and not arguments.ask),
            "follow-up checks require one release without the pinned ASK helper")
    require(not arguments.ask or arguments.release, "Boolean panel needs a release")
    with arguments.output.open("x") as out:
        for event in run(arguments):
            print(json.dumps(event, sort_keys=True, separators=(",", ":")), file=out, flush=True)
