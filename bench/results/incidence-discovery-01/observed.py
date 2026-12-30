"""Join the pinned HTTP and partial embedded observations by position and process."""

from collections import Counter
import csv
import gzip
from hashlib import sha256
import json

from screen import FILES, require

INDEX = "bba1e70e6c93b297d206327c6a8d704a1e13d31252451a3d087a6a50f519a7c0"
FRAMES = "52cf29fabaceb4ab5ab8af5aa69041796a2d10f90f96cbc09a497e96814e11ef"
SEG = "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"
JOBS = ["00-ids-v5-off", "01-ids-seg-off", "02-http-seg-off", "03-http-v5-off"]


def pinned(path, pin):
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size < 1100000,
        "missing or oversized input",
    )
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == pin, "digest mismatch in " + path.name)
    return raw


def roster(root):
    evidence = root / "incidence-wd-01/evidence"
    pins = json.loads(pinned(evidence / "index.json", INDEX))
    rows = list(
        csv.DictReader(
            pinned(evidence / "eligibility.csv", pins["eligibility.csv"]).decode().splitlines()
        )
    )
    cases = [r["case"] for r in rows]
    require(cases == sorted(set(cases), key=lambda s: sha256(s.encode()).digest()), "roster order")
    require(len(rows) == len({r["query_sha256"] for r in rows}) == 2658, "request census")
    for i, r in enumerate(rows, 1):
        require(int(r["position"]) == i and r["case"].split("/")[0] in FILES, "case identity")
        require(
            r["eligible"] == r["has_limit"] == r["has_offset"] == "0"
            and r["reason"] == "no_slice_limit",
            "slice gate",
        )
    return rows


def read(root, refs):
    evidence = root / "incidence-wd-01/evidence"
    names = json.loads(pinned(evidence / "index.json", INDEX))

    def load(name):
        data = pinned(evidence / name, names[name])
        return json.loads(gzip.decompress(data) if name.endswith(".gz") else data)

    campaign = load("campaign.json.gz")
    design = campaign["design"]
    require(
        design["pages"] == "off" and design["eligibility"] == names["eligibility.csv"], "campaign"
    )
    require([job["key"] for job in design["jobs"]] == JOBS, "sweep order")
    require(design["images"]["seg"]["sha256"]["graph.seg"] == SEG, "graph identity")
    runs = load("observations.json.gz")
    summary = load("summary.json")
    for k, (run, sweep, rec) in enumerate(
        zip(runs, campaign["sweeps"], summary["sweeps"], strict=True)
    ):
        for i, (r, q) in enumerate(zip(run, refs, strict=True), 1):
            require((r["position"], r["case"], r["sweep"]) == (i, q["case"], k), "sweep identity")
        require(Counter(r["status"] for r in run) == rec["status"], "status totals")
        require(
            sweep["outcome"] == rec["outcome"] and sweep["elapsed_ns"] == rec["elapsed_ns"],
            "sweep totals",
        )
    _, ids, seg, v5 = runs
    require(
        sum(r["issued"] for r in ids) == 137
        and campaign["sweeps"][1]["outcome"] == "monitor_error"
        and ids[136]["guard"] == "monitor_error"
        and ids[136]["status"] == "transport_error",
        "embedded stop",
    )
    (paired,) = [x for x in summary["comparisons"] if (x["left"], x["right"]) == (3, 2)]
    pairs = list(zip(v5, seg, strict=True))
    common = [(v, s) for v, s in pairs if v["status"] == s["status"] == "ok"]
    require(
        Counter(v["status"] + "->" + s["status"] for v, s in pairs) == paired["transitions"],
        "HTTP transitions",
    )
    require(
        all((v["rows"], v["answer"]) == (s["rows"], s["answer"]) for v, s in common)
        and len(common) == paired["typed_bag_agreements"] == 1178
        and not paired["typed_bag_mismatches"],
        "agreement",
    )
    return campaign, ids, seg, v5


def windows(sweep, obs, *, partial=False):
    """Difference within one worker. On an abort use its last sample if available."""
    workers = sweep["segments"]
    result = []
    previous = None
    number = 0
    for i, r in enumerate(obs):
        if not r["issued"]:
            require(
                partial and all(not x["issued"] and x["status"] == "unissued" for x in obs[i:]),
                "coverage gap",
            )
            break
        first = previous is None or previous["aborted"]
        if first:
            number += 1
        require(r["start"] == number, "restart mismatch")
        worker = workers[number - 1]
        require(worker["ready"] and worker["start"] == number, "worker identity")
        if not partial:
            require(not r["guard"] and not r["delivery_unknown"], "delivery status")
            require(
                r["aborted"] == (r["status"] in ("oversized_bytes", "client_timeout")), "abort gate"
            )
        if r["aborted"]:
            require(worker["reason"] == r["status"], "abort reason")
        if r["status"] == "client_timeout":
            require(
                r["native_ns"] is None
                and r["wire_status"] == r["status"]
                and r["aborted"]
                and not r["memory"],
                "client clock",
            )
        a = worker["ready_memory"] if first else previous["memory"]
        b = r["memory"] or worker["last_memory"]
        require(a and (r["memory"] or r["aborted"]), "baseline sample")
        if not b:
            require(
                partial
                and r["status"] == "transport_error"
                and i + 1 < len(obs)
                and not obs[i + 1]["issued"],
                "last sample",
            )
        state = (
            ("opening" if previous is None else "after_" + previous["status"])
            if first
            else "retained"
        )
        sample = dict(state=state, prior_reads=a["rchar_bytes"])
        if b:
            sample.update(
                reads=b["rchar_bytes"] - a["rchar_bytes"],
                io=b["io_read_bytes"] - a["io_read_bytes"],
                rss=b["rss_bytes"],
                anon=b["anon_bytes"],
                anon_change=b["anon_bytes"] - a["anon_bytes"],
            )
            require(min(sample["reads"], sample["io"]) >= 0, "decreasing process counter")
        previous = r
        result.append(sample)
    require(number == len(workers), "orphan worker")
    return result


def frames(root, images):
    raw = pinned(root / "incidence-reversible-01/evidence/frames.tsv", FRAMES)
    rows = list(csv.DictReader(raw.decode().splitlines(), delimiter="\t"))
    sizes = sorted((int(row["original"]) for row in rows), reverse=True)
    directory = 32 * (len(sizes) + 1)
    lengths = images["seg"]["bytes"]
    require(
        len(rows) == 8604 and sum(int(r["n"]) for r in rows) == images["triples"] == 1253567798,
        "frame census",
    )
    require(
        all(
            int(r["original"]) == sum(int(r[k]) for k in ("axes", "fwd", "inv")) + 128 for r in rows
        ),
        "frame sum",
    )
    require(sum(sizes) + directory == lengths["graph.seg"], "image length")
    return sizes, directory, lengths["dictionary.unified"]
