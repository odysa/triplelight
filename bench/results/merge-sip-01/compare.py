"""Replay both panels and publish disjoint summaries with every observed tail."""
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pso_release import replay

PACKETS = (
    ("original", "", "b0ec1b27ae65245cb543b15d6f8d7ce1001c8b5c1f7a67814e3507887621b754"),
    ("repeat", "repeat-", "673159c1d9407f5c26be2a921be7b054fd0d797edc054c71be525897adac9e5b"),
)


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def checked(prefix, digest):
    blob = (HERE / f"{prefix}ledger.json").read_bytes()
    report, svg = replay(blob, digest)
    require(svg == (HERE / f"{prefix}paired.svg").read_bytes(), "paired plot changed")
    packet = json.loads(blob)
    gate = report["gate"]
    require(not packet["fixture"] and gate["passed"] and not gate["issues"]
            and (gate["clean_sessions"], gate["valid_calls"]) == (108, 864), "incomplete panel")
    pins = packet["pins"]
    build = (HERE / f"{prefix}build.json").read_bytes()
    require(sha256(build).hexdigest() == pins["build_manifest"], "build receipt changed")
    manifest = json.loads(build)
    require(manifest["base"] == pins["main_git"], "control revision")
    files = manifest["files"]
    for binary, label in (("cli", "http"), ("ids", "ids")):
        for arm, name in (("main", "main"), ("fence", "trial")):
            require(files[f"{arm}/{binary}"] == pins[f"{name}_{label}"], "worker identity")
    image_dir = "images/" if prefix else "images01/"
    images = {k[len(image_dir):]: h for k, h in files.items() if k.startswith(image_dir)}
    require(len(images) == 24, "snapshot coverage")
    for layout in ("dense", "skew", "mixture"):
        subset = {k: h for k, h in files.items() if k.startswith(image_dir + layout + "/")}
        data = (json.dumps(subset, sort_keys=True, separators=(",", ":")) + "\n").encode()
        require(len(subset) == 8 and sha256(data).hexdigest() == pins[f"{layout}_snapshot"],
                "snapshot identity")
    if prefix:
        require(sha256((HERE / "reproduce/study.py").read_bytes()).hexdigest() == pins["worker"],
                "repeat acquisition program")
    require(sha256((HERE / "reproduce/matched_pso.py").read_bytes()).hexdigest() == pins["verifier"],
            "answer verifier")
    shared = {k: pins[k] for k in ("main_git", "trial_http", "main_http", "trial_ids",
                                   "main_ids", "schedule", "verifier")}
    return (shared, images, manifest["overlay"]), report["analysis"]


def rows(data, section):
    # Each arm appears twice. Check both copies before retaining one.
    records = {}
    passes = section == "latency"
    for contrast in data[section]:
        for side in ("reference", "candidate"):
            key = (contrast["layout"], contrast["mode"])
            if passes:
                key += (contrast["cache"],)
            key += (contrast[side],)
            values = contrast["aggregate"][side]
            require(records.setdefault(key, values) == values, "inconsistent arm")
    require(len(records) == (36 if passes else 18), "missing arm")
    for key, values in sorted(records.items()):
        require(values["n"] == (24 if passes else 6), "sample size")
        yield key, values


def tables():
    calls = ["panel\tlayout\tapi\tpass\tarm\tn\ttotal_ns\tp50_ns\tp95_ns\tp99_ns\tactive_qps"]
    workers = ["panel\tlayout\tapi\tarm\tn\tmax_peak_bytes\tcpu_us\tstartup_ns\tsession_ns\twhole_session_qps"]
    prior = None
    for label, prefix, digest in PACKETS:
        common, data = checked(prefix, digest)
        require(prior is None or prior == common, "unmatched workers, images or schedule")
        prior = common
        for section, lines in (("latency", calls), ("lifetime", workers)):
            fields = lines[0].split("\t")
            for key, x in rows(data, section):
                values = [x[k] for k in fields[1+len(key):-1]]
                lines.append("\t".join(map(str, [label, *key, *values, f"{x[fields[-1]]:.3f}"])))
    return {"calls.tsv": calls, "workers.tsv": workers}


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--check"]):
        raise SystemExit("usage: compare.py [--check]")
    for name, lines in tables().items():
        content = ("\n".join(lines) + "\n").encode()
        if sys.argv[1:]:
            require((HERE / name).read_bytes() == content, name)
        else:
            with Path(name).open("xb") as out:
                out.write(content)
