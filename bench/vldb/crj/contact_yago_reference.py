"""Isolate SP2's reference workers from WDBench modules bearing the same names."""

import argparse
import json
from pathlib import Path
import sys


def replay(panel, java, output, checkout, controls):
    sys.path.insert(0, str(checkout / "bench/vldb/yago"))
    import yago_reference as engine
    from reference import subjects

    engine.run(panel, java, "compact", directory=output, probes={n: q for n, q, _ in controls})
    logs = list(map(json.loads, (output / "arq.jsonl").read_bytes().splitlines()))[1:]
    missed = {r["label"] for r in logs if r["status"] == "timeout"}
    source = panel / "compact.nt"
    engine.TIMEOUT = 60
    _, programs = subjects(java, source, source)
    program = programs["arq"]
    program[1] = engine.HEAP
    program[-1] = str(engine.TIMEOUT)
    expected = {n: meta["target"] for n, _, meta in controls}
    with (output / "late.jsonl").open("x") as out:
        for row in engine.observe(program, 299694, {n: q for n, q, _ in controls if n in missed}):
            row.update(engine="arq", timeout=60, matches=expected[row["label"]] == row.get("typed"))
            print(json.dumps(row, sort_keys=True), file=out, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("panel", "java", "output", "checkout"):
        parser.add_argument(key, type=Path)
    replay(**vars(parser.parse_args()), controls=json.load(sys.stdin))
