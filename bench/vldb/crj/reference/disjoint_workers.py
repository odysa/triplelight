"""Local serial correctness experiment on the independently empty WDBench bag."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import re
from shlex import quote
import tempfile

from disjoint import HERE, KEY, NAMES, REQUEST, cases, digest, parse
from run import TRIPLES, check_body, unique_object
from worker import session
from verify_select import verify

EVIDENCE = HERE.parents[2] / "results/crj-reference/disjoint-171.json"
MANIFEST = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"
LIMITS = {
    "standard": dict(max_rows=100_000, max_bytes=32 << 20, timeout=60),
    "expanded": dict(max_rows=1_000_000, max_bytes=512 << 20, timeout=180),
}
FIXED = dict(memory_mb=1024, cache_mb=16, grace=2, startup_timeout=90, expected_triples=TRIPLES)
MODES = ("ids", "http")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def reference():
    raw = EVIDENCE.read_bytes()
    record = json.loads(raw, object_pairs_hook=unique_object)
    require(record["query_sha256"] == {KEY: REQUEST}
            and parse(record["observations"]) == record["witness"], "unverified component")
    # Recompute from the entire SELECT schema independent of column order.
    body = json.dumps(dict(head=dict(vars=NAMES[::-1]), results=dict(bindings=[]))).encode()
    expected = verify(BytesIO(body), expected_names=set(NAMES))["typed"]
    require(record["answers"] == {KEY: expected}, "wrong full bag commitment")
    return dict(format="crj-disjoint-workers-v1", control_sha256=digest(raw), key=KEY,
                request_sha256=REQUEST, manifest_sha256=MANIFEST, expected=expected,
                settings=FIXED, limits=LIMITS, rayon_num_threads=1)


def schedule():
    for arm in LIMITS:
        for mode in MODES:
            for enabled in (False, True):
                yield arm, mode, enabled


def once(case, store, executable, arm, mode, enabled):
    options = argparse.Namespace(**FIXED, **LIMITS[arm], store=store)
    # Worker strips optimizer variables from its environment. Use the same
    # launcher in both arms and set the switch only after sanitization.
    with tempfile.TemporaryDirectory() as scratch:
        shim = Path(scratch) / "start"
        setting = "export TL_CRJ_DISJOINT=1\n" if enabled else ""
        shim.write_text(f'#!/bin/sh\nexport RAYON_NUM_THREADS=1\n{setting}exec {quote(str(executable))} "$@"\n')
        shim.chmod(0o700)
        with session(mode, shim, options) as worker:
            row, body = worker.ask(case.query)
    if body is not None:
        checked = check_body(body, case.variables, options.max_rows, row.get("id_rows"))
        row["answer"] = checked
        row["stream"] = verify(BytesIO(body), expected_names=case.variables,
                               max_rows=options.max_rows, max_bytes=options.max_bytes)
    return dict(arm=arm, mode=mode, enabled=enabled, response=row)


def capture(args):
    case = next(c for c in cases(args.source, "full") if c.key == KEY)
    require(digest(case.query) == REQUEST and sorted(case.variables) == NAMES, "request")
    binaries = {mode: getattr(args, mode).resolve(strict=True) for mode in MODES}

    def pins():
        require(digest((args.store / "MANIFEST").read_bytes()) == MANIFEST, "snapshot manifest")
        return {mode: digest(file.read_bytes()) for mode, file in binaries.items()}

    data = reference()
    data.update(workers=pins(), attempts=[])
    for arm, mode, enabled in schedule():
        row = once(case, args.store, binaries[mode], arm, mode, enabled)
        data["attempts"].append(row)
        print(arm, mode, enabled, row["response"]["status"], flush=True)
    require(pins() == data["workers"], "binary changed")
    return data


def validate(data):
    def same(a, b):
        return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)

    def sha(value):
        return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)

    header = reference()
    require(same({k: v for k, v in data.items() if k not in {"workers", "attempts"}}, header),
            "experiment identity")
    require(set(data["workers"]) == set(MODES) and all(map(sha, data["workers"].values())), "workers")
    wires = set()
    for sample, (arm, mode, enabled) in zip(data["attempts"], schedule(), strict=True):
        require(sample.keys() == {"arm", "mode", "enabled", "response"} and
                (sample["arm"], sample["mode"]) == (arm, mode) and sample["enabled"] is enabled, "schedule")
        row = sample["response"]
        meter = mode + "_ns"
        require(all(type(row[k]) is int and row[k] > 0 for k in ("wall_ns", meter))
                and row[meter] <= row["wall_ns"], "clock")
        fixed = dict(start=1, status="ok" if enabled else "memory_limit",
                     wall_ns=row["wall_ns"], **{meter: row[meter]})
        if enabled:
            stream = row["stream"]
            require(sha(stream["wire_sha256"]) and type(stream["bytes"]) is int
                    and 0 < stream["bytes"] <= LIMITS[arm]["max_bytes"], "wire")
            wires.add(stream["wire_sha256"])
            fixed.update(answer=dict(status="ok", typed=header["expected"]),
                         stream=dict(typed=header["expected"], bytes=stream["bytes"],
                                     wire_sha256=stream["wire_sha256"], ordered=False, spill_bytes_peak=0))
            if mode == "ids":
                fixed["id_rows"] = 0
        elif mode == "http":
            fixed["http_status"] = 503
        require(same(row, fixed), "changed status, restart, or incomplete typed check")
    require(len(wires) == 1, "different serialized empty bags")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", action="store_true")
    for key in ("source", "store", *MODES):
        parser.add_argument("--" + key, type=Path)
    args = parser.parse_args()
    if args.verify:
        data = json.loads(args.output.read_bytes(), object_pairs_hook=unique_object)
    else:
        if not all([args.source, args.store, args.ids, args.http]) or args.output.exists():
            parser.error("capture requires private inputs, both executables and a fresh output path")
        data = capture(args)
        with args.output.open("x") as out:
            print(json.dumps(data, indent=2), file=out)
    validate(data)


if __name__ == "__main__":
    main()
