"""Bind one counterbalanced 14-slot campaign to the registered public evidence."""

from datetime import datetime
import gzip
import io
import re
import sys
from types import SimpleNamespace
import zlib

from origin import FULL, STORE, digest, encode, extract, keys, partition, require
from integrity import validate_attempts

CLASSIFIER = "89223f21c23d349c37ee2e183e003a5c89984894d5c378b7814801ff929d14a7"
WRAPPER = "cdcb8691e32742841d2faa87d936281ada844d2d0cc937290f2609555269bb33"
BOOT_COMMITMENT = "95f2e72b523af034825ea83f6da1bcb7fb8666854f55498282681eedb0840f1d"
SOURCE = "f852799d7b308a8193d610461858b5ba64f0f06b"
V3 = "c234608778c83fe0476dc99a43a6a4b986178caef9758aec30cabe50b5ad1504"
WORKERS = {
    "http": "97a590c8bc66f6aee69b8ad7d3ec2d7ec286a97cd754a1e985b515238cbc242d",
    "ids": "3ecddde20c30a6fae2ced5fa4120f062a8c06dcc35ba21ad5a0723cd2155dd3f",
}
POLICIES = ("baseline", "forward", "reverse", "heuristic", "independent", "paired", "meeting")
ORDER = (
    "baseline-ids meeting-http forward-ids independent-http reverse-ids paired-http "
    "heuristic-ids heuristic-http paired-ids reverse-http independent-ids forward-http "
    "meeting-ids baseline-http"
).split()
BUDGETS = dict(
    cache_mib=6144,
    memory_mib=1024,
    max_rows=100000,
    max_bytes=33554432,
    rayon_num_threads="4",
    cgroup_v2={"memory.max": 12288 << 20, "memory.swap.max": 0, "memory.oom.group": 1},
)
CONTROL = {"crj", "dispatch_log", "physical", "http_drain", "trace_plan", "path_factor", "disjoint"}


def dependencies(repo):
    """The ordinary benchmark verifier owns the protocol, graph and bag checks."""
    sys.path[:0] = [str(repo / "bench/vldb/wdbench"), str(repo / "bench/vldb"), str(repo)]
    from bench.vldb.wdbench import (
        gap_cache,
        gap_compare,
        gap_pack,
        gap_provenance,
        gap_regrade,
        gap_shapes,
        gap_supplement,
        paired_metrics,
    )
    from paired_runs import Run, answer
    from audit_pack import encoded, parse, same

    return SimpleNamespace(
        repo=repo,
        cache=gap_cache,
        pack=gap_pack,
        compare=gap_compare,
        provenance=gap_provenance,
        regrade=gap_regrade,
        shapes=gap_shapes,
        supplement=gap_supplement,
        metrics=paired_metrics,
        Run=Run,
        answer=answer,
        encoded=encoded,
        parse=parse,
        same=same,
    )


def inventory(api):
    doc = extract(api.repo)
    require(digest(encode(doc)) == CLASSIFIER, "different historical observer")
    labels, sites = api.shapes.inventory()
    require(list(labels) == keys(), "different path assignment")
    groups = partition(doc)
    cohorts, _ = api.compare.references(list(labels))
    primary, counts, blanks = api.provenance.reference_data("isolated-v1", V3)
    supplemental = api.supplement.load()
    extra = {k: bag for subset in supplemental.values() for k, bag in subset.items()}
    require(
        len(primary) == 1249 and len(extra) == 16 and set(extra) <= cohorts["no_reference"],
        "different independent cohorts",
    )
    for key, row in labels.items():
        row["exposure"] = groups[key]
        (row["reference"],) = [name for name, subset in cohorts.items() if key in subset]
        row["supplement"] = next((g for g, subset in supplemental.items() if key in subset), "-")
        row["expected_size"] = (
            "unavailable"
            if key not in primary
            else "empty"
            if counts[key] == 0
            else "over_rows"
            if counts[key] > BUDGETS["max_rows"]
            else "within_rows"
        )
    pins = dict(
        observer=CLASSIFIER,
        intents=api.shapes.paired_cases.INTENTS,
        static=api.shapes.STATIC,
        sites=api.shapes.wd_funnel.SITES_SHA,
        supplement=api.supplement.PIN,
        panels={p: api.shapes.paired_cases.PINS[p] for p in api.shapes.PANELS},
    )
    return SimpleNamespace(
        doc=doc,
        labels=labels,
        sites=sites,
        primary=primary,
        counts=counts,
        blanks=blanks,
        extra=extra,
        pins=pins,
        order=list(labels),
    )


def verify_index(root, expected):
    # Check all measured inputs consumed below. Do not publish private wrapper logs.
    raw = (root / "INDEX").read_bytes()
    require(digest(raw) == expected, "external INDEX pin")
    items = {}
    for line in raw.decode().splitlines():
        token, sep, part = line.partition("  ./")
        require(sep and re.fullmatch("[a-f0-9]{64}", token) and part not in items, "INDEX syntax")
        items[part] = token
    files = ["order", "revision", "schedule.json", "time", "workers"]
    for name in ORDER:
        files.extend(f"{name}.{ext}" for ext in ("before.json", "after.json", "status"))
        files.extend(
            f"{name}/{file}" for file in ("receipt.json", "samples.jsonl", "coverage.json", "cgroups.jsonl")
        )
    for file in files:
        require(
            file in items and digest((root / file).read_bytes()) == items[file],
            "missing or stale campaign input",
        )
    require(
        (root / "order").read_text().splitlines() == ORDER
        and re.fullmatch(SOURCE + r"\n[0-9a-f]{40}\n", (root / "revision").read_text())
        and digest((root / "schedule.json").read_bytes()) == FULL,
        "wrapper order, source or suite",
    )
    return items


def validate_slot(name, pack):
    require(name in ORDER, "unknown slot")
    arm, mode = name.split("-")
    cfg = pack["config"]
    expected = {} if arm == "baseline" else {"crj": arm, "dispatch_log": False}
    require(
        encode({k: v for k, v in cfg.items() if k in CONTROL or k.startswith("crj_")}) == encode(expected)
        and pack["crj_sha256"] is None,
        "unexpected diagnostic or strategy",
    )
    require(
        pack["source_revision"] == SOURCE and cfg["binaries"] == {mode: WORKERS[mode]}, "source, binary or mode"
    )
    require(
        pack["reference_sha256"] == V3
        and cfg.get("blank_node_check") == "isolated-v1"
        and cfg["manifest_sha256"] == STORE
        and cfg["query_manifest_sha256"] == FULL,
        "scope or reference",
    )
    require(
        encode({k: cfg[k] for k in BUDGETS}) == encode(BUDGETS)
        and cfg["timeout_s"] == 60
        and cfg["grace_s"] == 2,
        "resource policy",
    )
    require(
        "residency" in pack and pack["residency"]["before"]["advise_requested"] is True,
        "cold-start request absent",
    )
    require(
        digest(pack["residency"]["before"]["boot"].encode("ascii")) == BOOT_COMMITMENT,
        "different campaign boot",
    )
    proof = pack["provenance"]
    require(
        all(
            proof["binaries"][key] == WORKERS[m] for key, m in (("wdbench-ids", "ids"), ("triplelight", "http"))
        ),
        "build manifest",
    )
    cfg_common = {k: v for k, v in cfg.items() if k not in CONTROL | {"timestamp", "binaries"}}
    return encode([cfg_common, proof])


def assignments(name, rows, order):
    expected = name.split("-")[1]
    offset = {key: i for i, key in enumerate(order)}
    result = {}
    previous = -1
    for row in rows:
        loc = offset.get(row["case"], -1)
        require(row["mode"] == expected and loc > previous, "wrong, duplicate or reordered attempt")
        result[row["case"]] = row
        previous = loc
    return result


def stamp(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


def timeline(raw, packs):
    """Only receipts and their slot order survive publication."""
    lines = raw.decode("ascii").splitlines()
    require(len(lines) == 2 + 3 * len(ORDER), "missing boundary")
    events = []
    for line in lines:
        utc, text = line.split(" ", 1)
        events.append((stamp(utc), text))
    require(
        events[0][1] == "opening full" and all(x[0] <= y[0] for x, y in zip(events, events[1:])),
        "different schedule or time reversal",
    )
    overall = 0
    for i, name in enumerate(ORDER):
        pack = packs[name]
        rc = pack["residency"]["exit_code"]
        overall |= rc
        require(rc in (0, 1), "invalid full exit")
        prep, begin, end = events[1 + 3 * i : 4 + 3 * i]
        require(
            [prep[1], begin[1], end[1]] == [f"prepare {name}", f"start {name}", f"end {name} {rc}"]
            and begin[0] <= stamp(pack["config"]["timestamp"]) <= end[0],
            "slot boundary",
        )
    require(events[-1][1] == f"closed full {overall}", "missing or inconsistent close")


LEDGERS = {
    "receipt.json": "receipt_sha256",
    "samples.jsonl": "samples_sha256",
    "coverage.json": "coverage_sha256",
    "cgroups.jsonl": "cgroups_sha256",
}


def collect(api, root, index_sha256, reference, evidence, wrapper):
    require(digest(wrapper.read_bytes()) == WRAPPER, "unknown collection driver")
    index = verify_index(root, index_sha256)
    packs = {}
    for name in ORDER:
        pack = api.pack.collect(root / name, reference, evidence, residency=True)
        require(all(pack[key] == index[name + "/" + file] for file, key in LEDGERS.items()), "stale campaign")
        for side in ("before", "after"):
            raw = encode(pack["residency"][side])
            require(digest(raw) == index[f"{name}.{side}.json"], "stale residency")
        require(
            index[name + ".status"] == digest(f"{pack['residency']['exit_code']}\n".encode()), "stale status"
        )
        packs[name] = pack
    timeline((root / "time").read_bytes(), packs)
    require(index == verify_index(root, index_sha256), "changed campaign")
    return packs, dict(
        index_sha256=index_sha256,
        time_sha256=index["time"],
        workers_sha256=index["workers"],
        revision_sha256=index["revision"],
    )


def zip_bytes(raw):
    out = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0, compresslevel=9) as stream:
        stream.write(raw)
    return out.getvalue()


def unzip(raw, *, published):
    require(len(raw) <= 16 << 20, "oversize archive")
    if published:
        require(raw[:10] == b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\xff", "unexpected gzip metadata")
    stream = zlib.decompressobj(31)
    plain = stream.decompress(raw, (64 << 20) + 1)
    require(
        stream.eof and not stream.unused_data and len(plain) <= 64 << 20,
        "oversize, truncated or concatenated archive",
    )
    return plain


def read(api, raw, *, published):
    body = unzip(raw, published=published)
    pack = api.parse(body)
    require(body == api.encoded(pack), "noncanonical gap pack")
    given = pack.pop("summary")
    check = api.pack.replay(pack)
    require(api.same(given, check), "forged pack summary")
    return dict(pack, summary=check)


def load(api, root, locks=None):
    require(not root.is_symlink(), "pack directory link")
    require({p.name for p in root.iterdir()} == {name + ".json.gz" for name in ORDER}, "pack inventory")
    packs, hashes = {}, {}
    for name in ORDER:
        path = root / (name + ".json.gz")
        require(not path.is_symlink() and path.stat().st_size <= 16 << 20, "archive size or link")
        raw = path.read_bytes()
        hashes[name] = digest(raw)
        if locks is not None:
            require(locks[name] == hashes[name], "archive lock")
        packs[name] = read(api, raw, published=locks is not None)
    return packs, hashes


def bind(api, facts, packs):
    """Call only on gap_pack replayed frames. Keep missing attempts explicit."""
    require(list(packs) == ORDER, "wrong slot order")
    previous, common, receipts = None, None, set()
    runs = {}
    for name, pack in packs.items():
        require(pack["format"] == api.pack.RESIDENCY, "residency evidence required")
        identity = validate_slot(name, pack)
        common = common or identity
        require(common == identity, "different calibration, store, boot or controls")
        cfg = pack["config"]
        current = stamp(cfg["timestamp"])
        token = pack["receipt_sha256"]
        require(previous is None or previous < current, "nonchronological slots")
        require(token not in receipts, "duplicate receipt")
        receipts.add(token)
        previous = current
        samples = assignments(name, pack["samples"], facts.order)
        validate_attempts(pack)
        mode = name.split("-")[1]
        # parse() rejects malformed and duplicate fields. The pack validator
        # has checked bag availability, fingerprints, worker and blank counts.
        ordered = {k: samples.get(k) for k in facts.order}
        runs[name] = api.Run(mode, cfg, {}, ordered, pack["workers"], None)
    return runs, api.cache.cohort(packs)


def identity(facts, origin):
    if origin is not None:
        require(
            set(origin) == {"index_sha256", "time_sha256", "workers_sha256", "revision_sha256"}
            and all(re.fullmatch("[0-9a-f]{64}", v) for v in origin.values()),
            "invalid wrapper commitments",
        )
    return dict(
        format="wd-directions-01",
        order=ORDER,
        source=SOURCE,
        workers=WORKERS,
        store_manifest_sha256=STORE,
        schedule_sha256=FULL,
        isolated_v3_sha256=V3,
        driver_sha256=WRAPPER,
        raw_index_evidence=origin,
        budgets=BUDGETS,
        timeout_s=60,
        grace_s=2,
        public_inputs=facts.pins,
    )
