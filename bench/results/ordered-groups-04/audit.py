"""Verify registered references, assignments, diagnostic work and individual call receipts."""

import csv
import hashlib
import io
import json
import math
import re

from scores import APIS, BLOCKS, DESIGNS, SCALES, check

MANIFEST = {
    "small": "ae592eca864a1aa22100ced9f15bbebc0645d3cc5dc306c0fc0bb9e92e5216ff",
    "large": "0e84cf8b7b506f0efafac263680f9cf74953362d079194921a94f476ce0faac2",
}
SORTED_GRAPH = {
    "small": "7b7bf87389427df9e14843de7ed50c9054a9f0d777dbc28a5a2dd958c98b9908",
    "large": "31868bb997a8dfb99134d977ebdaf85de0019a610719d2c5b0c0effdde02269a",
}
PROTOCOL = {
    "count": "3b396cdc3530b4d54cf04eb247e560db7d12852b5e3d4bff317a5024f2531f82",
    "visible": "a0573bfe36ab35986440e4c40cf084fdda935b3fc58937b1f77da97137fb0e3e",
}
SOURCE = {
    "count": "bfbf15ba6171ebd547ee430d737d368861d5bc22a9c20a4579d276feb26cc2ab",
    "visible": "6fcee24fe71184fb1ce8caea39eeccc027ada5fffba5686fd7ff29c76177ff28",
}
BINARY = {
    "count": {
        "embedded_bench": "7f4e09dbf6f2f72528f050075592fb2d8f5ac2260543f6811878dc7b8bfe34ec",
        "triplelight": "3e70642517e6546cec7a55f63c7db347171c134e26c8230cd203a364f2f1f6f9",
    },
    "visible": {
        "embedded_bench": "26d1c81bbafdd4753ed81e9e70a5209d69e8eba3eae2d7ccc72fb622e4d7015a",
        "triplelight": "4626bd32d65fdf8db7b776d9f3c4599d294281fa31131e309a837f097bc80d8c",
    },
}
REFERENCE_FILES = ("manifest.json", "expected.tsv", "diagnostics.tsv")
GROUP = {"W": None, "V": "visible", "F": "1", "M": "mask", "U": "counts"}
SYNTHETIC = (
    "swap0b front1r swap0r burst1g burst0g late1b "
    "swap1g burst1b burst1r burst0b burst0r front1b "
    "late0r front0r front1g late1r swap0g swap1b "
    "late1g swap1r late0g late0b front0b front0g"
).split()
CARGO = ["cargo1g", "cargo1r", "cargo1b"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def line(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode(
        "ascii"
    )


def same(observed, expected, message):
    # Python equality alone accepts True for 1 and 1.0 for 1.
    check(line(observed) == line(expected), message)


def visible_reference(cases, key):
    """For blocked order the projected suffix is fixed at each inner key on this panel."""
    case = cases[key]
    source = key[:-1] + "g" if case["ordering"] == "blocked" else key
    example = cases[source]
    check(example["body_sha256"] == case["body_sha256"], "visible suffix equivalence")
    predicted = json.loads(example["markers_U"])
    check(len(predicted) == 2 and predicted[-1].startswith("GROUP253 counts "), "count support")
    predicted[-1] = predicted[-1].replace("GROUP253 counts ", "GROUP253 visible ")
    return source, line(predicted).decode("ascii").strip()


def references(bundle, answers=None):
    check(set(bundle) == set(SCALES), "missing reference scale")
    refs = {}
    for scale, files in bundle.items():
        check(set(files) == set(REFERENCE_FILES), "wrong reference files")
        if answers:
            for name, data in files.items():
                check(
                    (answers / scale / name).read_bytes() == data.encode("ascii"),
                    "answer kit differs",
                )
        raw = files["manifest.json"].encode("ascii")
        check(sha(raw) == MANIFEST[scale], "manifest commitment")
        manifest = json.loads(raw)
        check(manifest["scale"] == scale, "reference scale")

        def table(stem):
            text = files[stem + ".tsv"]
            check(sha(text.encode("ascii")) == manifest[stem + "_sha256"], "reference commitment")
            rows = list(csv.DictReader(io.StringIO(text), delimiter="\t"))
            by_key = {r["name"]: r for r in rows}
            check(len(by_key) == len(rows) == manifest["cases"] == 27, "reference keys")
            return by_key

        cases = table("expected")
        diag = table("diagnostics")
        check(set(cases) == set(diag) == set(SYNTHETIC + CARGO), "panel keys")
        for field in ("rows", "body_bytes"):
            check(sum(int(r[field]) for r in cases.values()) == manifest[field], "panel totals")
        controls = {}
        for key, case in cases.items():
            d = diag[key]
            check(case["sha256"] == case["body_sha256"], "ordered reference digests")
            for field in ("rows", "body_bytes", "profile", "category", "mask", "ordering"):
                check(case[field] == d[field], "panel attributes")
            point = case["profile"], case["mask"]
            control = controls.setdefault(point, {})
            control[case["ordering"]] = (case["rows"], d["bag_sha256"], case["body_sha256"])
            case["mixed"] = int(d["mixed"])
            case["support_key"], case["markers_V"] = visible_reference(cases, key)
            case["patterns"] = {
                a: [re.compile(p) for p in json.loads(case["markers_" + a])] for a in GROUP
            }
        check(len(controls) == 9, "interaction count")
        for group in controls.values():
            check(group["grouped"] == group["blocked"], "grouped and blocked must match in order")
            check(group["resolved"][:2] == group["grouped"][:2], "resolved must have same bag")
        refs[scale] = cases
    for key in CARGO:
        a, b = (refs[s][key] for s in SCALES)
        check(a["body_sha256"] == b["body_sha256"], "Cargo correlation")
    return refs


def gates(proof, refs, bundle, study="count"):
    fields = {"protocol", "graph", "jena", "source_sha256", "binary_sha256"}
    check(
        set(proof) == fields and sha(line(proof["protocol"])) == PROTOCOL[study],
        "registered intent",
    )
    same(proof["binary_sha256"], BINARY[study], "binary commitments")
    check(proof["source_sha256"] == SOURCE[study], "source inventory")
    check(set(proof["graph"]) == set(proof["jena"]) == set(SCALES), "gate coverage")
    for scale in SCALES:
        manifest = json.loads(bundle[scale]["manifest.json"])
        same(
            proof["graph"][scale],
            {"triples": manifest["triples"], "sorted_sha256": SORTED_GRAPH[scale]},
            "stored graph export",
        )
        same(
            proof["jena"][scale],
            dict(
                cases=27,
                matched=27,
                errors=[],
                failures={},
                ok=True,
                requests_sha256=manifest["requests_sha256"],
                graph_sha256=manifest["graph_sha256"],
                protocol="jena-5.4",
                scale=scale,
                verified={k: v["body_sha256"] for k, v in refs[scale].items()},
            ),
            "Jena ordered commitments",
        )


def schedule(study="count"):
    """Adjacent reversed rows. Scale order alternates inside pairs, leading API stays fixed."""
    arms = DESIGNS[study].arms
    for b in (-1, *BLOCKS):
        diagnostic = b == -1
        pair = max(0, b // 2)
        scales = SCALES if diagnostic or (b + pair) % 2 == 0 else SCALES[::-1]
        for scale in scales:
            http_leads = not diagnostic and ((pair in (1, 2)) != (scale == "large"))
            for api in APIS[::-1] if http_leads else APIS:
                # The visible intent preserves the W template. Its executable plan maps W to V.
                row = ("WFUM", "FMWU", "MUFW", "UWMF")[pair]
                order = arms if diagnostic else row.replace("W", arms[0])
                if not diagnostic and (b % 2 == 1) != (api == "http"):
                    order = order[::-1]
                for position, arm in enumerate(order):
                    yield dict(scale=scale, api=api, arm=arm, block=b, position=position)


def roster(cases, block):
    if block == -1:
        return list(cases)
    offset = 6 * (block // 2)
    trailing = (block // 2) % 3
    return SYNTHETIC[offset:] + SYNTHETIC[:offset] + CARGO[trailing:] + CARGO[:trailing]


def settings(arm, diagnostic):
    env = dict(
        BENCH_CACHE_MIB="128",
        LANG="C",
        RAYON_NUM_THREADS="1",
        TL_BRIDGE="bits-few",
        TL_ORDERED_PROJECT="1",
    )
    if diagnostic:
        env.update(TL_BRIDGE_TRACE="1", TL_ORDERED_PROJECT_TRACE="1")
    if GROUP[arm]:
        env["TL_GROUP_PROJECT"] = GROUP[arm]
    return env


def trace(job, key, ref, tags, observed):
    arm = job["arm"]
    if job["block"] != -1:
        check(tags == [], "timed trace")
        return
    patterns = ref["patterns"][arm]
    check(type(tags) is list and len(tags) == len(patterns), "trace length")
    for t, p in zip(tags, patterns, strict=True):
        check(p.fullmatch(t), "trace mismatch")
    check(tags[0].startswith("BRIDGE190 Bits Few "), "producer shape")
    check(tags[0] == observed.setdefault((job["scale"], key), tags[0]), "producer work changed")
    blocked = ref["ordering"] == "blocked"
    mixed = ref["category"] == "mixed"
    fallback = (arm == "M" and mixed) or (arm in "MU" and blocked)
    check(("BRIDGE190 fallback" in tags) == fallback, "missing or extra fallback")
    if arm == "V":
        check(len(tags) == 2 and tags[1].startswith("GROUP253 visible "), "visible route")
    if arm == "U" and not blocked:
        check(
            tags[-1].endswith(f" mixed={ref['mixed']}") and mixed == (ref["mixed"] > 0),
            "mixed work",
        )


def sample(raw, index, job, ordinal, ref, observed):
    native = job["api"] == "ids"
    ns, drop = raw["ns"], raw["drop_ns"]
    check(type(ns) is int and ns > 0 and type(drop) is int and drop >= 0, "invalid clock")
    sweep = ordinal // 27
    n, size = int(ref["rows"]), int(ref["body_bytes"])
    key = ref["name"]
    trace(job, key, ref, raw["trace"], observed)
    same(
        raw,
        dict(
            worker=index,
            ordinal=ordinal,
            key=key,
            sweep=sweep,
            ns=ns,
            drop_ns=drop if native else 0,
            rows=n if native else None,
            size=size,
            sha256=ref["body_sha256"],
            code=None if native else 200,
            media=None if native else "application/sparql-results+json",
            ok=True,
            trace=raw["trace"],
        ),
        f"worker {index} request {ordinal}: wrong order, answer or transport",
    )
    return dict(
        **job,
        sweep=sweep,
        ordinal=ordinal,
        key=key,
        profile=ref["profile"],
        category=ref["category"],
        mask=ref["mask"],
        ordering=ref["ordering"],
        rows=n,
        body_bytes=size,
        ns=ns,
        drop_ns=drop,
        markers=line(raw["trace"]).decode().strip(),
    )


def worker(receipt, index, job, order, calls, previous_end):
    diagnostic = job["block"] == -1
    elapsed = receipt["dispatch_ns"]
    check(type(elapsed) is int and elapsed > previous_end, "worker order or overlap")
    if previous_end == -1:
        check(elapsed == 0, "phase origin")
    wall, peak = receipt["wall_ns"], receipt["peak_bytes"]
    check(type(wall) is int and 0 < wall <= 90 * 10**9, "worker wall")
    check(type(peak) is int and peak > 0, "peak memory")
    for key in ("user_s", "sys_s"):
        seconds = receipt[key]
        check(
            type(seconds) in (int, float) and math.isfinite(seconds) and seconds >= 0, "CPU seconds"
        )
    query = sum(c["ns"] for c in calls)
    drop = sum(c["drop_ns"] for c in calls)
    check(query + drop <= wall, "calls exceed wall")
    same(
        receipt,
        dict(
            worker=index,
            job=job,
            phase="diagnostic" if diagnostic else "timed",
            dispatch_ns=elapsed,
            order=order,
            env=settings(job["arm"], diagnostic),
            exit=0 if job["api"] == "ids" else -15,
            user_s=receipt["user_s"],
            sys_s=receipt["sys_s"],
            wall_ns=wall,
            peak_bytes=peak,
            query_ns=query,
            drop_ns=drop,
            calls=54,
            serial_qps=round(54 * 10**9 / query, 2),
            worker_qps=round(54 * 10**9 / wall, 2),
            calls_sha256=sha(b"".join(map(line, calls))),
        ),
        f"worker {index}: assignments, commitment or metrics",
    )
    return elapsed + wall


def check_visible_support(diagnostic, refs):
    """Match all V producer and emission counters against traced U on its paired support."""
    tags = {
        (r["scale"], r["api"], r["sweep"], r["arm"], r["key"]): r["markers"] for r in diagnostic
    }
    check(len(tags) == 864, "diagnostic assignments")
    for (scale, api, sweep, arm, key), observed in tags.items():
        if arm == "V":
            source = refs[scale][key]["support_key"]
            expected = tags[scale, api, sweep, "U", source]
            check(
                observed.replace("GROUP253 visible ", "GROUP253 counts ") == expected,
                "visible support counters",
            )


def validate(refs, receipts, calls, study="count"):
    check(len(receipts) == 144 and len(calls) == 7776, "incomplete or repeated schedule")
    diagnostic, timed, workers = [], [], []
    observed = {}
    for i, (job, receipt) in enumerate(zip(schedule(study), receipts, strict=True)):
        if i in (0, 16):
            end = -1
        cases = refs[job["scale"]]
        order = roster(cases, job["block"])
        part = calls[54 * i : 54 * (i + 1)]
        dest = diagnostic if job["block"] == -1 else timed
        for ordinal, key in enumerate(order * 2):
            dest.append(sample(part[ordinal], i, job, ordinal, cases[key], observed))
        end = worker(receipt, i, job, order, part, end)
        if job["block"] >= 0:
            workers.append({**receipt, **job})
    check(len(observed) == 54 and len(diagnostic) == 864, "diagnostic coverage")
    if study == "visible":
        check_visible_support(diagnostic, refs)
    return diagnostic, timed, workers
