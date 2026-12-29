"""Strict offline replay for newly collected, complete page sessions."""

import json

import design
import pages
import worker
from pages import require


def decode(raw):
    value = json.loads(raw)
    require(worker.record(value) == raw, "noncanonical record")
    return value


def load(path):
    return decode(path.read_bytes())


def inventory(folder):
    result = {}
    for path in sorted(folder.rglob("*")):
        require(not path.is_symlink(), "linked evidence")
        if path.is_file() and path != folder / "index.json":
            result[str(path.relative_to(folder))] = pages.file_hash(path)
    return result


def store_manifest(results):
    filename = results / "ordered-groups-01/source/observed-store.sha256"
    require(
        pages.file_hash(filename) == pages.WHOLE["source/observed-store.sha256"],
        "store inventory",
    )
    return {
        name: sha
        for sha, name in [
            line.split("  ") for line in filename.read_text().splitlines()
        ]
    }


def selection(records, slot):
    return [records[i] for i in design.roster(records[0].panel, slot.block)]


def samples(folder, slot, requests, seen):
    clock = 0
    with (
        (folder / "bodies.bin").open("rb") as bodies,
        (folder / "samples.jsonl").open("rb") as receipts,
    ):
        for ix, q in enumerate(requests * 2):
            body = bodies.read(6373)
            item = decode(receipts.readline())
            t, d, s = item["ns"], item["drop_ns"], item["start_ns"]
            require(type(s) is int and s >= clock, "worker clock overlap")
            wanted = worker.result(
                slot.api,
                q,
                ix,
                t,
                d,
                s,
                body,
                native_rows=item["native_rows"],
                http_status=item["http_status"],
                media=item["media"],
            )
            require(worker.record(wanted) == worker.record(item), "reply receipt")
            clock = s + t + d
            if (body, q.typed_sha256) not in seen:
                pages.check_body(body, q)
                seen.add((body, q.typed_sha256))
            yield {
                **slot._asdict(),
                "sweep": ix // len(requests),
                "ordinal": q.ordinal,
                "ns": t,
                "drop_ns": d,
                "start_ns": s,
            }
        require(not receipts.read(1) and not bodies.read(1), "trailing evidence")


def validate_wait(wait, slot):
    fields = {"peak_bytes", "major", "minor", "reads", "writes", "voluntary", "forced"}
    require(set(wait) == fields | {"code", "utime", "stime"}, "wait fields")
    require(all(type(wait[k]) is int and wait[k] >= 0 for k in fields), "wait counters")
    require(
        all(type(wait[k]) in (int, float) and wait[k] >= 0 for k in ("utime", "stime")),
        "engine CPU",
    )
    require(
        type(wait["code"]) is int and wait["code"] == (0 if slot.api == "ids" else -15),
        "engine exit",
    )
    require(wait["peak_bytes"] > 0, "peak RSS")


def session(folder, slot, requests, seen):
    expected = {
        "meta.json",
        "summary.json",
        "stderr",
        "wait.json",
        "bodies.bin",
        "samples.jsonl",
    }
    require({p.name for p in folder.iterdir()} == expected, "session files")
    require(
        (folder / "meta.json").read_bytes()
        == worker.record(worker.metadata(slot, requests)),
        "assignment",
    )
    wait = load(folder / "wait.json")
    validate_wait(wait, slot)
    refusals = design.audit(slot, requests, (folder / "stderr").read_text())
    rows = list(samples(folder, slot, requests, seen))
    actual = load(folder / "summary.json")
    require(
        set(actual) == {"observed", "elapsed_ns"}
        and all(type(v) is int for v in actual.values()),
        "worker summary",
    )
    last = rows[-1]
    require(
        last["start_ns"] + last["ns"] + last["drop_ns"] <= actual["elapsed_ns"],
        "final call outside worker",
    )
    total = sum(row["ns"] + row["drop_ns"] for row in rows)
    require(
        actual["observed"] == len(rows) and total <= actual["elapsed_ns"],
        "worker totals",
    )
    return rows, {**slot._asdict(), **wait, **actual}, refusals


def phase(root, records, diagnostic, check_index=True, *, unconfirmed=None):
    folder = root / ("diagnostic" if diagnostic else "timed")
    if check_index:
        require(load(folder / "index.json") == inventory(folder), "phase inventory")
    protocol = load(folder / "phase.json")
    gate = None if diagnostic else pages.file_hash(root / "diagnostic/index.json")
    require(
        protocol == dict(plan=pages.file_hash(root / "plan.json"), gate=gate),
        "phase ancestry",
    )
    dispatch = [
        decode(row)
        for row in (folder / "dispatch.jsonl").read_bytes().splitlines(keepends=True)
    ]
    slots = list(design.schedule(diagnostic))
    require(len(dispatch) == len(slots), "incomplete phase")
    expected = {
        "phase.json",
        "dispatch.jsonl",
        "errors.json",
        *(f"{i:03d}" for i in range(len(slots))),
    }
    for i in range(len(slots)):
        filename = f"wrapper-{i:03d}.err"
        expected.add(filename)
        require((folder / filename).read_bytes() == b"", "worker warning or failure")
    if check_index:
        expected.add("index.json")
    require(
        {p.name for p in folder.iterdir()} == expected
        and load(folder / "errors.json") == [],
        "phase errors",
    )
    calls, resources, refused = [], [], {}
    end = 0
    seen = set()
    for i, (slot, receipt) in enumerate(zip(slots, dispatch, strict=True)):
        require(
            set(receipt) == {"begin", "end", "slot", "exit"}
            and all(type(receipt[k]) is int for k in ("begin", "end", "exit")),
            "dispatch fields",
        )
        require(
            worker.record(receipt["slot"]) == worker.record(slot._asdict())
            and receipt["exit"] == 0,
            "wrong worker or return code",
        )
        require(end <= receipt["begin"] < receipt["end"], "overlap")
        end = receipt["end"]
        rows, stats, omissions = session(
            folder / f"{i:03d}", slot, selection(records, slot), seen
        )
        require(stats["elapsed_ns"] <= end - receipt["begin"], "wall clock containment")
        calls.extend(rows)
        resources.append(stats)
        refused[slot.api, slot.mode] = omissions
        if unconfirmed is not None:
            for ix in omissions:
                item = rows[ix]
                unconfirmed.append(
                    {k: item[k] for k in ("api", "mode", "sweep", "ordinal")}
                )
    if diagnostic:
        for api in design.APIS:
            require(
                refused[api, "C"] == refused[api, "S"],
                "identical control refusal disagreement",
            )
    return calls, resources, sum(map(len, refused.values()))


def query_inputs(root, records):
    folder = root / "data"
    require(
        {f.name for f in folder.iterdir()}
        == {"requests.tsv", "queries", "expected-status.tsv"},
        "unexpected input",
    )
    require(
        {f.name for f in (folder / "queries").iterdir()}
        == {q.label + ".rq" for q in records},
        "query roster",
    )
    require(
        (folder / "requests.tsv").read_bytes() == pages.roster_bytes(records),
        "request list",
    )
    require(
        (folder / "expected-status.tsv").read_bytes() == pages.status(records),
        "answer list",
    )
    for q in records:
        require(
            (folder / "queries" / (q.label + ".rq")).read_bytes() == q.query,
            "request drift",
        )
