"""Read only panel manifests, process receipts and tiny verifier transcripts."""
from hashlib import sha256

from capture import GRAPH, VERIFIER, digest, event, failure, sources
from facts import PIN, decode, load, require, small


def schedule():
    """The order is material, especially for a truncated panel."""
    jobs = []
    def add(n, arm, block=0):
        jobs.append(dict(job=len(jobs)+1, n=n, mode=arm[0], runs=arm[1], block=block,
                         phase="pair" if block else "screen", passes=2 if block else 1))
    cursors = ("unset", "reuse", "finger")
    modes = ("off", "direct", "gap", "alias", "share")
    arms = [(m, r) for m in modes for r in cursors]
    for arm in sorted(arms, key=lambda a: sha256(f"939:{a[0]}/{a[1]}".encode()).digest()):
        add(185, arm)
    a, b = ("share", "unset"), ("share", "finger")
    for i, n in enumerate([186, 187, 373]):
        for j in range(3):
            add(n, (("off", "unset"), a, b)[(i+j) % 3])
    for n, block, order in [(185, 1, (a,b)), (186, 1, (b,a)),
                            (186, 2, (a,b)), (185, 2, (b,a))]:
        for arm in order:
            add(n, arm, block)
    return jobs


def fields(j, i):
    return dict(job=j["job"], case=str(j["n"]), diagnostic=j["phase"] == "screen",
                mode=j["mode"], runs=j["runs"], index=i)


def schedule_check(rows):
    expected = [fields(j, i) for j in schedule() for i in range(j["passes"])]
    screens = set()
    for rec, key in zip(rows, expected, strict=True):
        require(all(rec[name] == value for name, value in key.items()), "changed schedule")
        if rec["status"] != "equal":
            continue
        require(rec["method"] == ("bag" if key["mode"] == "off" else "ordered"), "method")
        if key["diagnostic"]:
            if key["mode"] == "share":
                screens.add((key["case"], key["runs"]))
        else:
            require(all((key["case"], arm) in screens for arm in ("unset","finger")),
                    "missing diagnostic prerequisite")


def panel(folder, f):
    plan = load(folder / "plan.json")
    require(plan["input_sha256"] == f["query"] and plan["jobs"] == schedule(), "panel plan")
    require(plan["image"]["sha256"] == {"graph.seg": GRAPH,
            "dictionary.unified": f["info"]["dictionary_sha256"]}, "input image")
    require(plan["oracle_sha256"] == VERIFIER and plan["codes"] == f["info"]["codes_sha256"]
            and plan["refs"] == {name: f["pins"][name]
                    for name in ("P17.ref", "P31.ref", "codes.json", "stats.tsv")}, "reference")
    out = folder / "attempts"
    manifest = load(out / "manifest.json")
    def fetch(name, raw=False):
        data = small(out / name)
        require(sha256(data).hexdigest() == manifest[name], "changed " + name)
        return data if raw else decode(data)
    source = [sha256(small(p)).hexdigest() for p in (folder / "plan.json", out / "manifest.json")]
    require(sha256(fetch("stats.tsv", True)).hexdigest() == f["pins"]["stats.tsv"],
            "panel reference summary")
    summary = fetch("summary.json")
    require(summary["plan_sha256"] == source[0] and summary["scheduled"] == 40,
            "schedule digest")
    records, outputs = [], iter(summary["rows"])
    for j in plan["jobs"]:
        folder = f"{j['job']:02d}/"
        result = folder + "result.json"
        r = fetch(result) if result in manifest else dict(job=j, status="unattempted")
        require(j == r["job"], "wrong job number")
        for i in range(j["passes"]):
            summary_row = next(outputs)
            key = fields(j, i)
            require(all(summary_row[k] == j[k] for k in ("job", "mode", "runs", "phase", "block"))
                    and summary_row["case"] == j["n"]
                    and summary_row["position"] == ("first", "repeat")[i], "summary row")
            status = summary_row["status"]
            verified = i in r.get("verified_passes", [])
            require(verified == summary_row["verified"], "unmatched verification")
            if status != "equal":
                if verified:
                    expected = "invalid_worker"
                    require(r["status"] == "stopped", "lost pass")
                elif i > 0 and len(r.get("observed", [])) <= i and r["status"] not in (
                        "blocked", "unattempted"):
                    expected = "blocked_after_failure"
                else:
                    expected = r["status"]
                require(status == expected and status != "equal", "changed failure")
                records.append(dict(**key, **failure(status)))
                continue
            # A verified first pass remains independent of a later soft refusal.
            require(verified and r["status"] in ("equal", "memory_limit", "timeout",
                    "deadline_overrun", "unsupported"), "unverified equality")
            p = r["processes"]
            require(p["worker"]["exit"] == (0 if r["status"] == "equal" else 2)
                    and p[f"oracle-{i}"]["exit"] == 0, "worker or verifier exit")
            proof = fetch(folder + f"{i}.verified.json")
            e = r["events"]
            ready, = e["ready"]
            require((ready["case"], ready["mode"], ready["runs"], ready["diagnostic"],
                     ready["triples"]) == ("opts/" + key["case"], key["mode"], key["runs"],
                     str(key["diagnostic"]).lower(), 1253567798), "wrong treatment")
            require(proof["oracle"]["exit"] == 0 and proof["done"] == e["done"][i]
                    and proof["done"]["pass"] == i and proof["query"] == e["query"][i]
                    and proof["query"] == r["observed"][i], "mismatched events")
            line = proof["receipt"].removesuffix("\n")
            require(fetch(folder + f"oracle-{i}.out", True) == (line + "\n").encode()
                    and not fetch(folder + f"oracle-{i}.err", True), "oracle transcript")
            traces = e.get("optional_bag", [])
            require(len(traces) == int(key["diagnostic"] and key["mode"] != "off"),
                    "activation count")
            value = event(f, key["case"], key["mode"], key["diagnostic"], proof["query"],
                          proof["done"], traces[0] if traces else None, proof["mode"], line)
            records.append(dict(**key, **value))
    require(next(outputs, None) is None and sum(r["status"] == "equal" for r in records)
            == summary["equal"], "panel aggregate")
    return dict(format="panel", worker=digest(plan["worker_sha256"]), reference=PIN,
                source=source, operator=sources(plan["stage"]["sources"]),
                stopped=summary["stop"] is not None, records=records)
