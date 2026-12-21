"""Conditional regularity as a testable storage decision, with equal marginals as a control."""

import argparse
import csv
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import tempfile

from build_panel import process, timing
from evidence import DUMPS, RESULTS, require
from forest_panel import OPTIONS, put
from forest_score import COSTS, TIMES
from lane_packets import SYNTHETIC, checksum, generate, oracle, ordered, patterns
from lanes_check import check
from moved_panel import PAGE_SLOT, build, extra
from object_score import source
from transport_panel import DUMP, PROOF, digest, execute

GRAPHS = (*DUMPS, *SYNTHETIC, "split")
OUT = RESULTS / "lanes-a53"


def plans(graph):
    axis = "detach" if graph in DUMPS else "closure"
    toll = 512 if graph == "split" else 64
    for label in ("base", "local", "lanes"):
        if label == "base" and graph in DUMPS:
            continue
        kind = "ternary-price" if label == "base" else f"{axis}-{label}-{toll}"
        yield label, dict(TL_SUCCINCT_BUILD="fused", TL_SUCCINCT_CUT="both", TL_SUCCINCT_AXIS=kind,
                          TL_SUCCINCT_FOREST="off" if graph in DUMPS else "auto")


def sweeps(graph):
    if graph == "split":
        full = (*PROOF, PAGE_SLOT)
        yield "proof", "off", (275, 305, PAGE_SLOT)
    else:
        full = tuple(range(6))
    yield "proof", "all", full
    yield "timed", "all", full


def spec(graph, slot, page):
    if slot == PAGE_SLOT:
        return page["arg"]
    if graph == "split":
        from forest_panel import cases
        from transport_panel import spec as operation
        return operation(slot, cases()[slot][0])
    return f"{slot}:{slot}"


def input_file(graph, data, folder):
    if graph in SYNTHETIC:
        path = folder / "rows.bin"
        generate(graph, path)
        return path, 1_000_000
    name, n = source(graph, data)
    return Path(name[1:]), n


def probes(driver, image, packet, output, *, meet=None):
    command = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16", driver, image, packet]
    env = dict(LC_ALL="C", TL_SUCCINCT_SEEK="pair")
    if meet is not None:
        env["TL_SUCCINCT_LANE_MEET"] = meet
    with output.open("xb") as fp:
        run = subprocess.run(command, env=env, stdout=fp, stderr=subprocess.PIPE, text=True)
    if run.returncode:
        output.with_suffix(".error").write_text(run.stderr)
    require(run.returncode == 0, run.stderr)
    real, user, system, rss = process(run.stderr)
    return dict(real_s=real, user_s=user, system_s=system, rss=rss, sha256=digest(output))


def record(graph, data, builder, driver, sweep, output):
    with tempfile.TemporaryDirectory() as tmp, (output / f"{graph}.jsonl").open("x") as fp:
        folder = Path(tmp)
        path, n = input_file(graph, data, folder)
        manifest = dict(format="a53", graph=graph, n=n, source=digest(path), cache="uncontrolled",
                        arch=platform.machine(), system=platform.system(), builder=digest(builder))
        page = None
        if graph not in DUMPS:
            packet = output / f"{graph}.txt"
            packet.write_text(oracle(graph, path))
            proof = ordered(graph, path)
            if graph == "split":
                page = extra(graph, path)
                proof[PAGE_SLOT] = page
            manifest.update(driver=digest(driver), sweep=digest(sweep), oracle=digest(packet), proof=proof)
        put(fp, manifest)
        for label, env in plans(graph):
            image = folder / label
            meta = build(builder, f"@{path}", n, image, env)
            put(fp, dict(label=label, env=env, build=meta))
            print(graph, label, meta["image"], flush=True)
            if label == "lanes":
                comparison = check((folder / "local").read_bytes(), image.read_bytes())
                put(fp, comparison)
                print(comparison, flush=True)
            if graph not in DUMPS:
                measured = probes(driver, image, packet, output / f"{graph}-{label}.csv")
                put(fp, measured)
                for mode, fork, slots in sweeps(graph):
                    queries = [spec(graph, j, page) for j in slots]
                    result = execute(sweep, image, mode, ("all", *OPTIONS), queries,
                                     source="transpose", fork=fork)
                    put(fp, dict(label=label, mode=mode, fork=fork, **result))
                    require(result["exit"] == 0 and not result["stderr"], result)
                    print(graph, label, mode, fork, round(result["wall_ns"]/1e9, 3), flush=True)
            if label == "base":
                image.unlink()


def check_probes(path, packet, meta, *, signatures=None):
    require(digest(path) == meta["sha256"] and int(meta["rss"]) > 0, meta)
    times = {}
    work = {}
    with path.open() as fp:
        reader = csv.DictReader(fp)
        for cycle in range(4):
            for j in range(len(packet)):
                row = next(reader)
                k = (j+cycle*137) % len(packet)
                require(int(row["id"]) == k and int(row["cycle"]) == cycle, row)
                require([row[x] for x in ("family", "op", "order")] == packet[k][:3], row)
                require([row["n"], row["fold"]] == packet[k][-2:], row)
                cost = tuple(int(row[x]) for x in ("reads", "decoded", "sorted", "buffered"))
                require(work.setdefault(k, cost) == cost and min(cost) >= 0, row)
                if cycle:
                    key = row["family"] + "-" + row["op"]
                    times.setdefault(key, []).append(int(row["ns"]))
        require(next(reader, None) is None, "excess probe")
    if signatures is not None:
        signatures.update(work)
    return {key: (round(median(t)), sorted(t)[(95*len(t)-1)//100], sorted(t)[(99*len(t)-1)//100])
            for key, t in times.items()}


def check_answers(graph, output, header, data):
    source_stamp = DUMPS.get(graph, (None, DUMP))[1]
    if graph not in SYNTHETIC:
        require(header["source"] == source_stamp, graph)
    if graph in DUMPS:
        return [], {}
    text = (output / f"{graph}.txt").read_text()
    require(header["oracle"] == checksum(text), graph)
    packet = [line.split() for line in text.splitlines()]
    for row, pattern in zip(packet, patterns(graph), strict=True):
        family, op, order, a, b = pattern
        require(row[:7] == list(map(str, (family, op, order, *a, *b))), row)
    proof = {int(i): answer for i, answer in header["proof"].items()}
    require(proof[0]["sha256"] == header["source"], graph)
    if graph == "split":
        for i, answer in ordered(graph, None).items():
            require(proof[i] == answer, i)
    if data:
        with tempfile.TemporaryDirectory() as tmp:
            path, n = input_file(graph, data, Path(tmp))
            require(digest(path) == header["source"] and header["n"] == n, graph)
            require(oracle(graph, path) == text, graph)
            answers = ordered(graph, path)
            if graph == "split":
                answers[PAGE_SLOT] = extra(graph, path)
            require(answers == proof, graph)
    return packet, proof


def audit(graph, output, data=None):
    with (output / f"{graph}.jsonl").open() as fp:
        manifest = json.loads(next(fp))
        require(manifest["format"] == "a53" and manifest["graph"] == graph, manifest)
        require(manifest["cache"] == "uncontrolled" and len(bytes.fromhex(manifest["builder"])) == 32, manifest)
        packet, proof = check_answers(graph, output, manifest, data)
        layouts = {}
        for label, env in plans(graph):
            row = json.loads(next(fp))
            require(row["label"] == label and row["env"] == env, row)
            meta = row["build"]
            layouts[label] = meta
            require(int(meta["image"]) == sum(int(meta[k]) for k in COSTS[1:]), meta)
            require(all(int(meta[k]) > 0 for k in (*TIMES, "rss")) and int(meta["replicas"]) == 0, meta)
            if label == "lanes":
                case = json.loads(next(fp))
                prior = layouts["local"]
                require(case["saved"] == int(prior["image"])-int(meta["image"]), case)
                if case["reason"] == "accepted":
                    require(0 < case["g"] <= 32 and case["saved"] > 0, case)
                    require(case["t"] == case["recovered"] == case["g"]*case["d"], case)
                    require(len(bytes.fromhex(case["sha256"])) == 32, case)
                    require(case["mask_bytes"] - case["cost"] == case["saved"], case)
                else:
                    require(case["saved"] == 0 and meta["sha256"] == prior["sha256"], case)
                print(graph, case)
            if graph in DUMPS:
                continue
            summary = check_probes(output / f"{graph}-{label}.csv", packet, json.loads(next(fp)))
            print(graph, label, summary)
            for mode, fork, slots in sweeps(graph):
                rec = json.loads(next(fp))
                require((rec["label"], rec["mode"], rec["fork"]) == (label, mode, fork), rec)
                require(rec["exit"] == 0 and not rec["stderr"] and rec["rss"] > 0, rec)
                for j, result in zip(slots, rec["rows"], strict=True):
                    answer = proof[j]
                    arg = spec(graph, j, proof.get(PAGE_SLOT))
                    require(int(result["slot"]) == j and result["order"] == arg.split("/")[0].split(":")[1], result)
                    require(int(result["decoded"]) == int(result["rows"]) == answer["rows"], result)
                    require(int(result["fold"]) == answer["fold"] and int(result["ns"]) > 0, result)
                    require(result["sha256"] == (answer["sha256"] if mode == "proof" else ""), result)
        require(next(fp, None) is None, "excess records")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("output", "data", "builder", "driver", "sweep"):
        parser.add_argument("--" + field, type=Path)
    parser.add_argument("--graph", choices=GRAPHS)
    args = parser.parse_args()
    if args.output or args.builder or args.driver or args.sweep:
        if not all((args.output, args.data, args.builder, args.driver, args.sweep)):
            parser.error("replay requires --output --data --builder --driver --sweep")
        args.output.mkdir(exist_ok=True)
    for graph in ([args.graph] if args.graph else GRAPHS):
        if args.output:
            record(graph, args.data, args.builder, args.driver, args.sweep, args.output)
        audit(graph, args.output or OUT, None if args.output else args.data)
