"""Recheck all owned counts, paid events, access decisions and cache observations."""

from collections import Counter
import gzip
import json
from pathlib import Path
import sys

from ..role_costs import require
from .cache_plan import METHODS, PLAN, PRIMARY, registration
from .integrated import LOGS, SOURCE, as_json, checksum
from .integrated_audit import STORE, replay
from .threshold import LENGTHS

DATA = STORE / "cache.json.gz"


def pack(root):
    samples = {}
    for directory in sorted(p for p in root.iterdir() if p.is_dir()):
        samples[directory.name] = {p.name: p.read_text() for p in sorted(directory.iterdir())}
    return dict(capture=json.loads((root / "capture.json").read_bytes()), samples=samples)


def lines(files, name):
    return [json.loads(line) for line in files.get(name+".jsonl", "").splitlines()]


def image_size(facts, checked):
    orders = {"spo", "pso", "osp", "pos"}
    require(facts.keys() == orders | {"MANIFEST", "dictionary.unified"}, "wrong orders")
    verify = checked["verify"]["stdout"].splitlines()[1:]
    require({s.split()[0]: int(s.split()[1]) for s in verify} ==
            {name: value["size"] for name, value in facts.items()}, "verification size mismatch")
    return dict(index=sum(facts[k]["size"] for k in orders),
                dictionary=facts["dictionary.unified"]["size"], manifest=facts["MANIFEST"]["size"])


def readings(obs, i, reply):
    require(obs["pass"] == i+1 and obs["reply"] == reply, "different owned answer")
    require(obs["held"] == obs["spill"] == obs["refusals"] == 0
            and 0 <= obs["peak"] <= min(128 << 20, obs["admitted"]), "memory ledger")
    cache = obs["cache"]
    require(len(cache) == 9 and all(len(row) == 5 and min(row) >= 0 for row in cache)
            and not any(cache[8]), "cache trace shape")
    return dict(index_bytes=sum(row[3] for row in cache[:6]),
                index_calls=sum(row[2] for row in cache[:6]),
                dictionary_bytes=sum(row[3] for row in cache[6:8]),
                peak=obs["peak"], rows=obs["rows"])


def verify_query(files, method, checked, signature):
    require(files["status"] == "0", "failed attempt")
    records = [json.loads(s) for s in files["stdout"].splitlines()]
    reply = json.loads(checked["queries"]["weighted-cursor"]["stdout"])
    values = [readings(row, i, reply) for i, row in enumerate(records)]
    require(len(values) == 2, "missing repeat")
    observed = {k: lines(files, k) for k in LOGS}
    start, repeat = files["stderr"].split("measurement 2\n")
    _, fresh = start.split("measurement 1\n")
    if method == "ordinary":
        require(not any(observed.values()) and not fresh and not repeat, "control activation")
        return dict(passes=values, access="control", hits=0, builds=0, donors=0)
    require(all(len(data) == (6 if k == "decisions" else 2) for k, data in observed.items()),
            "incomplete decision or event stream")
    left, right, rectangle = observed["decisions"][:3]
    require(observed["decisions"][3:] == [left, right, rectangle], "access choice changed")
    require(rectangle["operator"] == "RowFirst" and rectangle["outcome"] == "Accepted" and
            [left["arms"], right["arms"]] == [3, 1], "rectangle or restrictions")
    route = left["operator"], left["outcome"]
    require(route in (("Cursor", "Planned"), ("Packed", "Declined"), ("Packed", "Accepted")),
            "unknown intersection route")
    if method != "auto":
        require(left["reason"] == "Forced" and
                (method == "cursor") == (left["operator"] == "Cursor"), "incorrect switch")
    hits = builds = donors = 0
    for i, text in enumerate((fresh, repeat)):
        path = observed["paths"][i]
        trace = {k: [observed[k][i]] for k in ("products", "factors", "events")}
        require(checksum(as_json(trace).encode()) == signature and
                path["strategy"] == "meeting" and not path["fallback"] and
                path["events"] == len(trace["events"][0]["events"]),
                "different factors, paid events or decisions")
        accepted = route == ("Packed", "Accepted")
        require(text.count("packed_intersection inputs=3 ") == int(accepted) and
                text.count("packed_tail action=") == 3 * int(accepted), "unconfirmed activation")
        hits += text.count("packed_tail action=hit ")
        builds += text.count("packed_tail action=build ")
        for line in text.splitlines():
            if line.startswith("packed_access "):
                fields = dict(token.split("=", 1) for token in line.split()[1:])
                donors += int(fields["donor_bytes"])
        if method in ("cursor", "auto"):
            require((right["operator"], right["outcome"]) == ("Cursor", "Planned"),
                    "unexpected right access")
        else:
            require((right["operator"], right["outcome"]) == ("Packed", "Declined")
                    and text.count("packed_scratch source=declined requested=1048576") == 1,
                    "unexpected scratch result")
    require(hits + builds == 6 * int(route[1] == "Accepted"), "tail credits")
    return dict(passes=values, access=route[1], hits=hits, builds=builds, donors=donors)


def frontier(panel):
    costs = {}
    for layout, store in panel.items():
        for method, row in store["methods"].items():
            costs[layout + "/" + method] = [store["index"]] + [
                p["index_bytes"] for p in row["passes"]]
    return sorted(k for k, v in costs.items()
                  if not any(w != v and all(a <= b for a, b in zip(w, v)) for w in costs.values()))


def verify(data):
    capture, samples = data["capture"], data["samples"]
    plan = registration()
    require(json.loads(PLAN.read_bytes()) == plan and capture["plan"] == checksum(PLAN.read_bytes()),
            "other plan")
    linked = capture["link"]
    require(linked["revision"] == SOURCE and
            linked["sha256"]["source"] == plan["pins"]["cache_worker.rs"], "other source")
    first = json.loads(gzip.decompress((STORE / "commands.json.gz").read_bytes()))
    signed = replay(first)
    counts = {k: Counter() for k in METHODS}
    panels, names, stores = {}, set(), set()
    for group, panel in first.items():
        for label, checked in panel["builds"].items():
            name, layout = label.rsplit("-", 1)
            stores.add(label)
            signature = signed[group]["matched"][name+"/weighted"]
            size = image_size(capture["images"][label], checked)
            rows = {}
            for method in METHODS:
                sample = label + "-" + method
                names.add(sample)
                row = verify_query(samples[sample], method, checked, signature)
                rows[method] = row
                counts[method].update([row["access"]])
                counts[method].update(hits=row["hits"], builds=row["builds"], answers=2)
            panels.setdefault(name, {})[layout] = dict(size, methods=rows)
    require(capture["images"].keys() == stores and samples.keys() == names and
            len(stores) == plan["report_all_snapshots"] == 4*(1+len(LENGTHS)), "missing cells")
    return dict(summary=counts, panels=panels, frontier={k: frontier(v) for k, v in panels.items()},
                primary=PRIMARY)


def check_repeat(a, b):
    require(a["capture"] == b["capture"] and a["samples"].keys() == b["samples"].keys(),
            "repeat inputs differ")
    for label, x in a["samples"].items():
        y = b["samples"][label]
        require(x.keys() == y.keys() and all(x[k] == y[k] for k in x if k != "paths.jsonl"),
                "non-clock observation changed")
        for before, after in zip(lines(x, "paths"), lines(y, "paths"), strict=True):
            for k in ("scheduler_ns", "contact_ns", "probe_ns"):
                before.pop(k)
                after.pop(k)
            require(before == after, "different repeat counters")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        document = json.loads(gzip.decompress(DATA.read_bytes()))
        second = json.loads(gzip.decompress((STORE / "cache-repeat.json.gz").read_bytes()))
        check_repeat(document, second)
    else:
        folder, out = map(Path, sys.argv[1:])
        document = pack(folder)
    report = verify(document)
    if len(sys.argv) > 1:
        out.write_bytes(gzip.compress(as_json(document).encode(), mtime=0))
    print(as_json(report))
