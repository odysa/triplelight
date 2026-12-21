"""Compare every streaming inventory arm byte for byte to the immutable A72 builder."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile

from evidence import DUMPS, RESULTS, require
from root_check import GRANT, emit, keys
from sparse_check import ARCHIVE as CONTROL, PANEL, PIN as REFERENCE, fixture, launch
from support_check import TOP
from transport_panel import digest

PIN = "5deedcf86fe0dd092286578a078c66d7c22bd005"
ARCHIVE = RESULTS / "inventory-a73"
SHAPES = (*PANEL, "empty", "strict", "adjacent", "sparse", "mixed", "exact", "overflow")
POLICIES = ("off", "sort", "ordered", "bitmap", "mixed")
PROFILES = ("off", "support")
CHUNK = 24 * 16_384


def adversary(graph):
    if graph == "empty":
        return
    if graph in ("strict", "adjacent"):
        for p in range(16):
            for k in range(257):
                o = (p << 60) + k if graph == "strict" else p*256 + k
                yield 257*p + k, p, o
    elif graph == "sparse":
        for p in [0, 1, TOP]:
            for t in range(16):
                for k in (0, (1 << 60)-1):
                    yield t, p, (t << 60) + k
    elif graph == "mixed":
        for s in range(4096):
            p = s % 7
            yield s, p, s
            yield s, p, TOP - s
            yield s, p, (2 << 60) | ((s % 2) << 59)
    elif graph in ("exact", "overflow"):
        n = 65_540
        for s in range(n):
            extra = 48 if graph == "overflow" and s == n-1 else 0
            yield s, int(s < n//2), 7 + 48*s + extra
    else:
        raise ValueError(graph)


def material(graph, data):
    if graph in PANEL:
        return fixture(graph, data)
    rows = sorted(adversary(graph))
    require(len(rows) == len(set(rows)), graph)
    # Repetitions reach both feeds and must collapse before measuring PO runs.
    return sorted(rows + rows[::17])


def tapes(rows):
    pos = sorted((p, o, s) for s, p, o in rows)
    return (keys(rows), keys(pos), keys((s,p,o) for p,o,s in pos))


def census(rows, raw):
    """Use direct Python sets independent of the builder's adjacent-run test."""
    pairs = sorted({(p, o) for _, p, o in rows})
    labels = [o for _, o in pairs]
    span = {}
    for o in labels:
        t = o >> 60
        count, low, high = span.get(t, (0, o, o))
        span[t] = (count + 1, min(low, o), max(high, o))
    boundary = "strict"
    if labels != sorted(labels):
        boundary = "descending"
    elif len(labels) != len(set(labels)):
        boundary = "ordered"
    fingerprint = sha256()
    for p, o in pairs:
        fingerprint.update(struct.pack("<QQ", p, o))
    return dict(rows=len(rows), n=len(set(rows)), alphabet=[len({x[i] for x in rows}) for i in range(3)],
                groups=len({x[:2] for x in rows}), pairs=len(pairs), boundary=boundary,
                ranges=[[t, *span[t]] for t in sorted(span)], pair_sha256=fingerprint.hexdigest(),
                tapes=[sha256(tape).hexdigest() for tape in raw])


def predicted(summary, mode):
    if mode == "off":
        return None
    require(mode in POLICIES, mode)
    n, d = summary["n"], summary["pairs"]
    method = "sort"
    selected = requested = used = 0
    retained = d
    if mode != "sort" and summary["boundary"] != "descending":
        method = summary["boundary"]
        retained = 0
    elif mode in ("bitmap", "mixed"):
        spans = [(t, k, (hi-lo)//64+1) for t,k,lo,hi in summary["ranges"]]
        requested = sum(w for _, _, w in spans)
        for t, k, w in spans:
            if 8*requested <= 6*d or (mode == "mixed" and 8*w <= 6*k):
                selected |= 1 << t
                retained -= k
                used += 8*w
        method = "sparse" if not selected else ("mixed" if retained else "bitmap")
    base = 8*n + 16*min(n, 32768)
    return dict(method=method, labels=d, sorted=retained, requested_words=requested,
                selected_tags=selected, bitmap_bytes=used, peak_arrays=base+max(used, CHUNK))


def record(graph, data, output, reference, builder):
    rows = material(graph, data)
    raw = tapes(rows)
    inputs = census(rows, raw)
    n, s = inputs["n"], inputs["alphabet"][0]
    with tempfile.TemporaryDirectory() as tmp, (output/f"{graph}.jsonl").open("x") as fp:
        spo, image = (Path(tmp)/name for name in ("rows", "image"))
        spo.write_bytes(raw[0])
        emit(fp, dict(graph=graph, pin=PIN, reference=REFERENCE, input=inputs,
                      builders=[digest(p) for p in (reference, builder)]))
        args = [str(n), str(s), str(GRANT >> 20), "-", spo, image]
        for profile in PROFILES:
            env = dict(TL_SUCCINCT_RANK=profile)
            line, = launch([reference, "build", *args], raw[1], env, fp)
            emit(fp, dict(profile=profile, build=json.loads(line), image=digest(image),
                          length=image.stat().st_size))
            for i, layout in enumerate(("physical", "canonical")):
                cmd = [builder, "compare", *args]
                if i:
                    cmd.append("--canonical-pos")
                for mode in POLICIES:
                    flags = env if mode == "off" else dict(env, TL_SUCCINCT_INVENTORY=mode)
                    result, = launch(cmd, raw[1+i], flags, fp)
                    emit(fp, dict(layout=layout, policy=mode, receipt=json.loads(result)))
            image.unlink()


def audit_inputs(graph, summary, data):
    if graph not in DUMPS or data:
        rows = material(graph, data)
        require(census(rows, tapes(rows)) == summary, graph)
    if graph in DUMPS:
        require((summary["n"], summary["tapes"][0]) == DUMPS[graph], graph)
    n, d = summary["n"], summary["pairs"]
    s, p, o = summary["alphabet"]
    require(0 <= n <= summary["rows"] and max(p,o) <= d <= n and s <= summary["groups"] <= n, graph)
    require(len(bytes.fromhex(summary["pair_sha256"])) == 32, summary)
    require(all(len(bytes.fromhex(t)) == 32 for t in summary["tapes"]), summary)
    require(summary["boundary"] in ("strict", "ordered", "descending"), summary)
    require(sum(k for _, k, _, _ in summary["ranges"]) == d, graph)
    last = -1
    for t, k, lo, hi in summary["ranges"]:
        require(last < t < 16 and k > 0 and lo <= hi and lo >> 60 == hi >> 60 == t, graph)
        last = t
    if graph not in PANEL:
        return {}
    with (CONTROL/f"{graph}.jsonl").open() as fp:
        prior = json.loads(next(fp))
        require(prior["pin"] == REFERENCE and [prior["spo"], prior["pos"]] == summary["tapes"][:2], graph)
        return {row["mode"]: row for row in map(json.loads, fp) if isinstance(row, dict) and "build" in row}


def audit(graph, folder, data):
    total = 0
    with (folder/f"{graph}.jsonl").open() as fp:
        entries = map(json.loads, fp)
        header = next(entries)
        require((header["graph"], header["pin"], header["reference"]) == (graph,PIN,REFERENCE), header)
        require(len(header["builders"]) == 2 and all(len(bytes.fromhex(k)) == 32 for k in header["builders"]), header)
        summary = header["input"]
        prior = audit_inputs(graph, summary, data)
        for profile in PROFILES:
            baseline = next(entries)
            build = baseline["build"]
            if prior:
                require(all(baseline[k] == prior[profile][k] for k in ("build","image","length")), graph)
            require(baseline["profile"] == profile and build["action"] == "build", baseline)
            require(build["distinct"] == summary["n"] and build["alphabet"] == summary["alphabet"], baseline)
            require(build["pos_records"] == build["spo_records"] == summary["rows"], baseline)
            require(build["groups"] == summary["groups"] and build["grant"] == GRANT, baseline)
            require(len(bytes.fromhex(baseline["image"])) == 32 and baseline["length"] == build["total"], baseline)
            require(sum(build[k] for k in ("navigation", "payload", "framing", "replicas")) == build["total"], baseline)
            for layout in ("physical", "canonical"):
                for mode in POLICIES:
                    row = next(entries)
                    require((row["layout"], row["policy"]) == (layout, mode), row)
                    estimate = predicted(summary, mode)
                    expected = dict(build, action="compare")
                    if estimate is not None:
                        expected["inventory"] = estimate
                        require(estimate["bitmap_bytes"] <= 6*summary["pairs"], estimate)
                        require(estimate["peak_arrays"] <= build["array_bytes"][0], estimate)
                    require(row["receipt"] == expected, (row, expected))
                    total += 1
        require(next(entries, None) is None, graph)
    chosen = predicted(summary, "mixed")
    print(graph, total, chosen["method"], chosen["labels"], chosen["sorted"],
          chosen["bitmap_bytes"], chosen["peak_arrays"], flush=True)
    return chosen["method"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "reference", "builder", "output"):
        parser.add_argument(f"--{name}", type=Path)
    args = parser.parse_args()
    if args.reference or args.builder:
        if not all(vars(args).values()):
            parser.error("replay requires --data, --reference, --builder and --output")
        args.output.mkdir(exist_ok=True)
    selected = Counter()
    for graph in SHAPES:
        if args.reference:
            record(graph, args.data, args.output, args.reference, args.builder)
        selected[audit(graph, args.output or ARCHIVE, args.data)] += 1
    require(set(selected) == {"bitmap", "mixed", "ordered", "strict", "sparse"}, selected)
    print("mixed dispositions", sorted(selected.items()))


if __name__ == "__main__":
    main()
