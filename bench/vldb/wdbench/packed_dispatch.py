#!/usr/bin/env python3
"""Count actual compressed join dispatch on WDBench. No latency estimates or query text."""

import argparse
from collections import Counter
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shlex
import tempfile

from prepare import cases, digest, manifest
from run import ISOLATED_BNODES, TRIPLES, agreement, check_body, compare, graph, reference
from worker import session

# Only the pinned multiple_bgps grammar is screened. The rest of WDBench
# remains executable under --cohort all, without a structural prediction.
TERM = re.compile(rb'\s*(\?x[0-9]+|<[^>]*>|"(?:\\.|[^"\\])*"(?:@[a-zA-Z0-9-]+|\^\^<[^>]*>)?|a\b|\.)')
ARMS = {
    "off": ("off", "off"),
    "plain": ("plain", "off"),
    "stream": ("packed", "stream"),
    "full": ("packed", "full"),
    "adaptive": ("adaptive", "full"),
}


def triples(case):
    """Tokenize only the pinned multiple-BGP syntax, rejecting unsupported fragments."""
    if case.category != "multiple_bgps":
        return None
    text = case.query.removeprefix(b"SELECT * WHERE { ").removesuffix(b" }").strip()
    pos, atom, result = 0, [], []
    while pos < len(text):
        match = TERM.match(text, pos)
        if not match:
            return None
        term = match.group(1)
        pos = match.end()
        if term == b".":
            if atom:
                return None
            continue
        atom.append(term)
        if len(atom) == 3:
            result.append(tuple(atom))
            atom.clear()
    return result if result and not atom else None


def shape(case):
    if case.category != "multiple_bgps":
        return "other"
    atoms = triples(case)
    if not atoms:
        return "unparsed"
    counts = Counter()
    for atom in atoms:
        variables = [t for t in atom if t.startswith(b"?")]
        if len(variables) == 1 and not atom[1].startswith(b"?"):
            counts[variables[0]] += 1
    if max(counts.values(), default=0) < 2:
        return "no_pair"
    return "single" if len(case.variables) == 1 else "multi"


ACCESS = ("frames", "payload_bytes", "matched_rows", "frame_rows", "decoded_rows", "mask_rows",
          "lane_rows", "gap_frames", "shared_frames", "references", "donor_retries", "donor_bytes",
          "donor_rows", "donor_decoded_rows")
ACCESS_LINE = re.compile(rb"packed_access " + b" ".join(k.encode() + rb"=(\d+)" for k in ACCESS))


def add_access(counts, match):
    values = tuple(map(int, match.groups()))
    (frames, data, matched, rows, decoded, masks, lanes, gaps, shared,
     references, retries, donor_bytes, donor_rows, donor_decoded) = values
    reads = references + retries
    if not (frames <= rows <= 256 * frames and matched <= rows == decoded + masks + lanes
            and 22 * frames <= data <= 6171 * frames and gaps + shared <= lanes
            and shared + retries <= references <= frames - gaps
            and reads <= donor_rows <= 512 * reads and 27 * reads <= donor_bytes <= 12342 * reads
            and donor_decoded <= donor_rows and (donor_decoded > 0) == (references > shared)):
        raise ValueError("invalid packed access counts")
    for name, value in zip(ACCESS, values, strict=True):
        if value:
            counts["access." + name] += value


def events(raw):
    # An interrupted worker can leave a truncated line. Accept complete,
    # whitelisted diagnostic fields only. An attempted prefix projection
    # can still fall back. Only a completed seed is a fused join.
    counts = Counter()
    for line in raw.splitlines():
        workspace = re.fullmatch(
            rb"packed_workspace state=(admitted|declined) retained=(\d+) scratch=(\d+)", line)
        if workspace:
            state = "workspace." + workspace[1].decode()
            retained, scratch = map(int, workspace.groups()[1:])
            if not 0 < retained <= (16 << 20) or not (12 << 10) < scratch <= (290 << 10):
                raise ValueError("invalid posting workspace")
            counts[state] += 1
            counts[state + ".retained"] += retained
            counts[state + ".scratch"] += scratch
            continue
        access = ACCESS_LINE.fullmatch(line)
        if access:
            add_access(counts, access)
            continue
        masks = re.fullmatch(
            rb"packed_gap_mask rows=(\d+) anchors=(\d+) width1=(\d+) width2=(\d+) width3=(\d+) width4=(\d+)", line)
        if masks:
            rows, anchors, *widths = map(int, masks.groups())
            if not 0 < sum(widths) <= rows <= 256 * sum(widths) or anchors > rows - sum(widths):
                raise ValueError("invalid gap mask counts")
            counts["gap_mask.rows"] += rows
            counts["gap_mask.anchors"] += anchors
            for width, frames in enumerate(widths, start=1):
                if frames:
                    counts[f"gap_mask.width{width}"] += frames
            continue
        folded = re.fullmatch(rb"packed_intersection inputs=(\d+) rows=(\d+)", line)
        if folded:
            width, produced = map(int, folded.groups())
            if not 2 <= width <= 8 or produced >= 1 << 64:
                raise ValueError("invalid posting intersection")
            counts[f"intersection.inputs{width}"] += 1
            counts["intersection.rows"] += produced
            continue
        unary = re.fullmatch(rb"packed_unary rows=(\d+) direct_frames=(\d+)", line)
        if unary:
            counts["unary.calls"] += 1
            counts["unary.rows"] += int(unary[1])
            counts["frames.direct"] += int(unary[2])
            continue
        seed = re.fullmatch(rb"packed_seed access=(attempt|declined|plain-seed|packed-seed|diagonal-empty|pair|chain) rows=(\d+)", line)
        tail = re.fullmatch(
            rb"packed_tail action=(build|hit) shape=(dense|sparse) rows=\d+ bytes=\d+ "
            rb"direct_frames=(\d+)(?: osp_frames=(\d+) gap_frames=(\d+))?", line)
        filtered = re.fullmatch(
            rb"packed_filter mode=(sweep|fence|carry|progressive|target) input_rows=\d+ target_blocks=(\d+) visits=(\d+) "
            rb"direct_frames=(\d+)", line)
        multi = re.fullmatch(
            rb"packed_multi policy=(window|feedback|carry|progressive|adaptive) input_rows=\d+ rounds=(\d+) changes=(\d+) "
            rb"resident=(\d+) target_blocks=(\d+) visits=(\d+) direct_frames=(\d+)", line)
        scratch = re.fullmatch(rb"packed_scratch source=(local|borrowed|declined) requested=1048576", line)
        directory = re.fullmatch(rb"packed_directory method=(restart|resume|gallop) words=(\d+) comparisons=(\d+)", line)
        fetch = re.fullmatch(
            rb"packed_fetch multiple=([124]) requested=(\d+) payload=(\d+) contiguous=(\d+) "
            rb"calls=(\d+) fetched=(\d+) price=(\d+)", line)
        if fetch:
            factor, requested, payload, exact, calls, size, price = map(int, fetch.groups())
            want = min(4096, (factor - 1) * payload // (exact - 1)) if exact > 1 else 0
            allowance = price * (exact - calls)
            if not (1 <= calls <= exact <= requested <= 2048 and price == want
                    and 0 < payload <= size <= payload + allowance <= factor * payload):
                raise ValueError("invalid byte or call budget")
            counts["fetch." + {1: "exact", 2: "twice", 4: "quad"}[factor]] += 1
            for name, n in (("requested", requested), ("payload", payload), ("contiguous", exact),
                            ("calls", calls), ("fetched", size), ("allowance", allowance)):
                counts["fetch." + name] += n
        if directory:
            counts["directory." + directory[1].decode()] += 1
            counts["directory.words"] += int(directory[2])
            counts["directory.comparisons"] += int(directory[3])
        coverage = re.fullmatch(rb"packed_progressive targets=(\d+) reused=(\d+)", line)
        if coverage:
            targets, reused = map(int, coverage.groups())
            if targets > 7 or (not targets and reused):
                raise ValueError("invalid progressive coverage")
            counts["coverage.targets"] += targets
            counts["coverage.reused"] += reused
        replay = re.fullmatch(rb"packed_carry replays=(\d+)", line)
        if replay and int(replay[1]):
            counts["frames.replays"] += int(replay[1])
        if scratch:
            counts["scratch." + scratch[1].decode()] += 1
        if multi:
            counts["multi." + multi[1].decode()] += 1
            fields = ("multi.rounds", "multi.changes", "multi.resident", "frames.target", "frames.visits", "frames.direct")
            for name, value in zip(fields, multi.groups()[1:]):
                if int(value):
                    counts[name] += int(value)
        if filtered:
            counts["filter." + filtered[1].decode()] += 1
            for name, value in zip(("target", "visits", "direct"), filtered.groups()[1:]):
                counts["frames." + name] += int(value)
        if seed:
            counts["seed." + seed[1].decode()] += 1
        if tail:
            counts["tail." + tail[1].decode()] += 1
            counts["tail." + tail[2].decode()] += 1
            for name, value in zip(("direct", "osp", "gap"), tail.groups(default=b"0")[2:]):
                if int(value):
                    counts["frames." + name] += int(value)
    return counts


@contextmanager
def instrument(binary, arm, filter_mode, order="off", multi="off", borrow=False, search="restart", fetch="off"):
    seed, tail = ARMS[arm]
    with tempfile.TemporaryDirectory(prefix="dispatch-") as tmp:
        wrapper = Path(tmp) / "worker"
        log = Path(tmp) / "log"
        log.touch()
        wrapper.write_text(
            "#!/bin/sh\n"
            "export RAYON_NUM_THREADS=2 TL_PACKED_TRACE=1 TL_PACKED_SOURCE=all TL_PACKED_LAYOUT=adaptive\n"
            f"export TL_PACKED_BGP={seed} TL_PACKED_TAIL={tail}\n"
            f"export TL_PACKED_ORDER={order if arm != 'off' else 'off'}\n"
            f"export TL_PACKED_BORROW={int(borrow and tail != 'off')}\n"
            f"export TL_PACKED_SEARCH={search if tail != 'off' else 'restart'}\n"
            f"export TL_PACKED_FETCH={fetch if tail != 'off' else 'off'}\n"
            f"export TL_PACKED_MULTI={multi if tail != 'off' else 'off'}\n"
            f"export TL_PACKED_FILTER={filter_mode if tail != 'off' else 'off'}\n"
            f'exec {shlex.quote(str(binary.resolve()))} "$@" 2>>{shlex.quote(str(log))}\n')
        wrapper.chmod(0o700)
        with log.open("rb") as source:
            yield wrapper, source


def sample(worker, case, log, args):
    log.seek(0, os.SEEK_END)
    record, body = worker.ask(case.query)
    hits = events(log.read())
    if body is not None:
        record.update(check_body(body, case.variables, args.max_rows, record.get("id_rows"), ISOLATED_BNODES))
    clean = {k: record[k] for k in ("start", "status", "typed", "id_rows", "aborted", "worker_exit")
             if k in record}
    clean.update(case=case.key, shape=shape(case), events=hits)
    return clean


def run(args):
    population = cases(args.source, "full")
    shapes = Counter(map(shape, population))
    if shapes["unparsed"]:
        raise ValueError("structural screen failed")
    selected = [c for c in population if args.cohort == "all" or shape(c) == args.cohort
                or (args.cohort == "pairs" and shape(c) in ("multi", "single"))]
    if not selected:
        raise ValueError("empty cohort")
    args.cache_mb, args.memory_mb, args.expected_triples = 1024, 1024, TRIPLES
    args.timeout, args.grace, args.startup_timeout = 60, 2, 180
    args.max_rows, args.max_bytes = 100_000, 32 << 20
    binaries = {k: getattr(args, k) for k in ("http", "ids") if getattr(args, k)}
    receipt = manifest(selected, "full")
    receipt.update(**graph(False), cohort=args.cohort, selected=len(selected), population=len(population),
                   screen=shapes, expected_triples=TRIPLES, graph_check="cardinality only",
                   manifest_sha256=digest((args.store / "MANIFEST").read_bytes()),
                   binaries={k: digest(v.read_bytes()) for k, v in binaries.items()},
                   flags={arm: dict(seed=ARMS[arm][0], tail=ARMS[arm][1]) for arm in args.arms},
                   layout="adaptive", source="all", filter_mode=args.filter, order=args.order,
                   multi=args.multi, borrow=args.borrow, search=args.search, fetch=args.fetch, stats=False, rayon_num_threads=2,
                   cache_mib=args.cache_mb, memory_mib=args.memory_mb, timeout_s=args.timeout,
                   grace_s=args.grace, max_rows=args.max_rows, max_bytes=args.max_bytes,
                   blank_node_check=ISOLATED_BNODES)
    expected = reference(args.reference, receipt)
    args.output.mkdir()
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    total = {}
    previous, http = {}, {}
    failed = False
    with (args.output / "samples.jsonl").open("x") as out:
        for mode, binary in binaries.items():
            for arm in args.arms:
                key = f"{mode}.{arm}"
                counts = total[key] = Counter(unattempted=len(selected))
                with instrument(binary, arm, args.filter, args.order, args.multi, args.borrow, args.search, args.fetch) as (wrapper, log), session(mode, wrapper, args) as worker:
                    for case in selected:
                        row = sample(worker, case, log, args)
                        row.update(arm=arm, mode=mode, reference=compare(row, expected.get(case.key)))
                        if arm == "off":
                            previous[case.key] = row
                        else:
                            baseline = previous[case.key]
                            row["baseline"] = agreement(baseline, row)
                            row["transition"] = baseline["status"] + "/" + row["status"]
                        if mode == "http":
                            http[arm, case.key] = row
                        elif (before := http.get((arm, case.key))) is not None:
                            row["cross_mode"] = agreement(before, row)
                        counts["unattempted"] -= 1
                        for field in ("status", "reference", "baseline", "transition", "cross_mode"):
                            if field in row:
                                counts[field + "." + row[field]] += 1
                                failed |= row[field] in ("mismatch", "invalid_answer")
                        failed |= row.get("transition", "").startswith("ok/") and row["status"] != "ok"
                        counts.update("query." + event for event in row["events"])
                        print(json.dumps(row, separators=(",", ":")), file=out, flush=True)
                        (args.output / "summary.json").write_text(json.dumps(total, indent=2) + "\n")
                print(key, dict(counts), flush=True)
    if failed:
        raise SystemExit("lost completions, invalid or mismatching typed answers")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ids", type=Path)
    parser.add_argument("--http", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--filter", choices=("off", "sweep", "fence", "carry", "progressive", "target", "adaptive", "hybrid"), default="off")
    parser.add_argument("--order", choices=("off", "guarded", "pair"), default="off")
    parser.add_argument("--multi", choices=("off", "window", "feedback", "carry", "progressive", "adaptive"), default="off")
    parser.add_argument("--search", choices=("restart", "resume", "gallop"), default="restart")
    parser.add_argument("--fetch", choices=("off", "exact", "twice", "quad"), default="off")
    parser.add_argument("--borrow", action="store_true", help="allow one scratch loan from a sibling index")
    parser.add_argument("--arms", nargs="+", choices=ARMS, default=list(ARMS))
    parser.add_argument("--cohort", choices=("single", "multi", "pairs", "all"), default="pairs")
    args = parser.parse_args()
    if not args.ids and not args.http:
        parser.error("supply --ids or --http or both")
    if args.arms[0] != "off" or len(set(args.arms)) != len(args.arms):
        parser.error("run off first and use distinct arms")
    if (args.store / "CURRENT").exists() or not (args.store / "MANIFEST").is_file():
        parser.error("use an immutable bare base")
    run(args)


if __name__ == "__main__":
    main()
