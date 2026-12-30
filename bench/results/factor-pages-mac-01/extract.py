"""Recreate the public tables from the four historical audited reports, when available."""

import itertools
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r

p = r.p
REPORTS = {
    "pilot01": "7261d7d4da14e6abb1faa435d8afd91a4a689158f4d5bcd2c28ed4b2714171cc",
    "small01": "77b5e1e66fbbd98d3c1a380d3c75291ab8e168df15c959f6d29d9ee7f9d028b0",
    "stress01": "399c95fe5beb97dff12a6c576dc69d52ce6a0968b114f1c82f6e864212bd9854",
    "trillion01": "746ea666ce5e232590e61f9b330f64d102db914fc5020468a58c0808697bb402",
}
TREES = {
    "stock": "6ba4520e290aed681c2b696625ed3139e69e8577",
    "candidate": "126831f36e8d0a4270d7655b2222a1c2f5d69f72",
}
KIT = "5519b92cf214479d43f7ef8a42f7a7a7d1f6285fdc4c7501b376fee75959e484"


def manifest(report, name):
    seal = report / "SHA256SUMS"
    p.need(p.sha(seal) == REPORTS[name], "different report")
    for line in seal.read_text(encoding="ascii").splitlines():
        digest, path = line.split("  ")
        p.need(p.sha(report / path) == digest, "different receipt")


def inputs(root, name, report, identity):
    manifest(report, name)
    qa = p.read(report / "qa.json")
    ref, plan_pin, diag, timed = (root / (name + ".pins")).read_text().split()
    p.need(
        ref == name
        and qa["trusted"]
        and [plan_pin, diag, timed] == [qa[k + "_sha"] for k in ("plan", "diagnostic", "timed")],
        "run pins",
    )
    path = root / name
    p.need(
        p.sha(path / "diagnose/close.json") == diag and p.sha(path / "time/close.json") == timed, "close"
    )
    plan = p.read(path / "plan.json", plan_pin)
    conf = r.REG["templates"][name]
    for k in ("blocks", "calls", "modes", "limits", "seconds", "standalone", "scope", "subset"):
        p.need(plan[k] == conf[k], "historical treatment " + k)
    for k, table in r.REG["datasets"][conf["dataset"]].items():
        p.need({file: v["sha"] for file, v in plan[k].items()} == table, "different " + k)
    p.need(plan["kit"] == KIT and p.digest(p.wire(plan["cases"])) == conf["prior_cases"], "workload")
    p.need(plan["jobs"] == p.schedule(plan["cases"], conf["modes"], conf["blocks"]), "different slots")
    p.need(
        all(not t["drift"] and t["boot"] == plan["host"]["boot"] for t in qa["sessions"]),
        "session drift",
    )
    builds = {}
    for role, tree in TREES.items():
        info = plan["builds"][role]
        p.need(info["members"]["tree"] == p.digest((tree + "\n").encode()), "different source")
        builds[role] = dict(
            tree=tree, seal=info["pin"], binaries={k: info["executables"][k]["sha"] for k in r.APIS}
        )
    for k, v in dict(host=plan["host"], builds=builds).items():
        p.need(identity.setdefault(k, v) == v, "build or boot changed")
    checks = p.read(report / "api-check.json")
    p.need(
        all(not z["changed_bag"] and not z["changed_order"] for z in checks),
        "different cross-API answers",
    )
    fields = (
        "plan_sha",
        "diagnostic_sha",
        "timed_sha",
        "complete",
        "blocked",
        "matched",
        "partial",
        "excluded",
        "statuses",
        "calls",
        "processes",
    )
    pins = {k: qa[k] for k in fields}
    pins.update(
        report=REPORTS[name],
        assignment=p.digest(p.wire(plan["jobs"])),
        cases=len(plan["cases"]),
        api_comparisons=sum(z["comparable"] for z in checks),
        witness_groups=len(p.read(report / "witnesses.json")),
    )
    p.need(
        qa["cases"] == pins["cases"] * len(r.APIS) and pins["api_comparisons"] == qa["statuses"]["ok"],
        "cross-API coverage",
    )
    return plan, pins


def stream(path):
    with path.open("rb") as f:
        for line in f:
            yield p.parse(line)


def extract(name, plan, report, data):
    for key, case in plan["cases"].items():
        data["cases"].append(
            dict(
                panel=name,
                case=key,
                eligible=int(case["eligibility"]),
                oracle=case["oracle"],
                total=case["total"],
                offset=case["offset"],
                limit=case["limit"],
                rows=len(case["expected"]),
            )
        )
    summary = {(z["case"], z["mode"]): z for z in p.read(report / "summary.json")}
    calls = itertools.groupby(stream(report / "calls.jsonl"), key=lambda v: v["slot"])
    answers = {}
    for job, proc, (_, group) in zip(
        plan["jobs"], stream(report / "processes.jsonl"), calls, strict=True
    ):
        rows = list(group)
        first = rows[0]
        status = first["status"]
        diagnostic = job["block"] < 0
        key, mode, arm = job["case"], job["mode"], job["arm"]
        cell = summary[key, mode]
        p.need(
            len(rows) == (1 if diagnostic else plan["calls"])
            and all(all(z[k] == v for k, v in job.items()) for z in [proc, *rows]),
            "alignment",
        )
        for n, x in enumerate(rows):
            p.need(x["call"] == n and x["status"] == status and x["valid"] == (status == "ok"), "status")
            if x["valid"]:
                pair = x["bag"], x["order"]
                p.need(
                    x["rows"] == len(plan["cases"][key]["expected"])
                    and answers.setdefault(key, pair) == pair,
                    "answer disagreement",
                )
                p.need(diagnostic or (x["same_order"] and x["same_bag"]), "timed drift")
        if status == "unissued":
            p.need(
                proc["blocked"] == "diagnostic gate " + cell["diagnostic"]["reason"],
                "different failure gate",
            )
        else:
            p.need(
                proc["errors"] == ([] if status == "ok" else ["0 worker memory_limit"])
                and proc["exception"] is None,
                "worker error",
            )

        def clock(k):
            return "|".join(str(x[k]) for x in rows if k in x)

        data["slots"].append(
            dict(
                panel=name,
                slot=job["slot"],
                block=job["block"],
                position=job["position"],
                case=key,
                api=mode,
                arm=arm,
                status=status,
                http_error=first.get("http_status") or "",
                api_ns=clock("ns"),
                wall_ns=clock("wall_ns"),
                **{k: proc.get(k, "") for k in r.PROC},
            )
        )
        if diagnostic:
            trace = first.get("trace", {})
            cohort = (
                "full"
                if cell["diagnostic"]["matched"]
                else "partial"
                if cell["credited"]
                else "excluded"
            )
            data["diagnostics"].append(
                dict(
                    panel=name,
                    slot=job["slot"],
                    case=key,
                    api=mode,
                    arm=arm,
                    status=status,
                    cohort=cohort,
                    witness="".join(first.get("rank_witness", [])),
                    active=int(trace["active"]) if trace else "",
                    page_mode=trace.get("page_mode", ""),
                    **{k: trace.get(k, "") for k in r.WORK},
                )
            )

    for row in data["cases"]:
        if row["panel"] == name:
            row["bag_sha"], row["order_sha"] = answers[row["case"]]
    for w in p.read(report / "witnesses.json"):
        p.need(w["roles"] == ["a"], "new joint evidence")
        data["witnesses"].append(
            dict(
                panel=name,
                api=w["mode"],
                arm=w["arm"],
                family=w["family"],
                cases="|".join(w["cases"]),
                accepted="a",
                observed="".join(w["observed"]),
                ranks=w["ranks"]["a"],
            )
        )


def crosscheck(name, report, data, pins):
    arms, pairs = r.evaluate(name, data, pins)
    expected = {
        (z["case"], z["mode"], arm["arm"]): arm
        for z in p.read(report / "summary.json")
        for arm in z["arms"]
    }
    for member in arms:
        row = expected.pop((member["case"], member["api"], member["arm"]))
        p.need(
            not row["changed_bag"]
            and not row["changed_order"]
            and row["issued"] == row["valid"] == len(member["calls"])
            and row["planned"] == member["planned"],
            "different arm",
        )
        if member["calls"]:
            measured = r.audit.describe(member["calls"], member["workers"])
            p.need(all(row[k] == v for k, v in measured.items()), "different metrics")
    references = {
        (z["case"], z["mode"], z["candidate"], z["control"]): z
        for z in p.read(report / "paired.json")
        if z["full_gate"]
    }
    for pair in pairs:
        row = references.pop((pair["case"], pair["api"], pair["trial"], pair["control"]))
        p.need(all(row[k] == v for k, v in pair["ratio"].items()), "ratio mismatch")
    p.need(not expected and not references, "incomplete export")


def main(root, out):
    identity = {}
    data = {k: [] for k in r.SOURCES}
    panels = {}
    for name in r.PANELS:
        report = root / (name + ".report")
        plan, panels[name] = inputs(root, name, report, identity)
        extract(name, plan, report, data)
    out.mkdir()
    r.write(out / "data", data)
    loaded = r.load(out / "data")
    for name in r.PANELS:
        crosscheck(name, root / (name + ".report"), loaded, panels[name])
    host = identity["host"]
    platform = {k: host[k] for k in ("system", "kernel", "cpus", "arch")}
    platform["python"] = host["python"].split(" ")[0]
    pins = dict(platform=platform, builds=identity["builds"], historical_kit=KIT, panels=panels)
    (out / "pins.json").write_text(json.dumps(pins, sort_keys=True, indent=2) + "\n", encoding="ascii")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: extract.py ORIGINAL_AUDIT_ROOT NEW_EXPORT_DIRECTORY")
    main(Path(sys.argv[1]), Path(sys.argv[2]))
