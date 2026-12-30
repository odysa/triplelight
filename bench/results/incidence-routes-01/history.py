"""Optional characterization against an earlier public, separately enrolled build."""
from collections import Counter
import gzip
import json

from pairs import joint, paired
from records import ORDER, N, checked, require, verified
from tables import ratio, tsv

ARCHIVE = "59f03aa8d471355ffabb18e75e6d7f4cc2b02e4cd69b2df569c975b9b20c41be"


def linked(root, d, roster):
    pin = checked(root/"SHA256SUMS", ARCHIVE)
    files = {}
    for line in pin.decode("ascii").splitlines():
        sha, name = line.split("  ")
        files[name] = sha

    def fetch(name):
        return checked(root/"evidence"/name, files["evidence/"+name])

    old = json.loads(fetch("design.json"))
    final = json.loads(fetch("final.json"))
    require(final["plan"] == d["prior"]["sha256"] and final["post_hash"]
            and d["prior"]["kind"] == "bounded" and old["kit"] == d["source_collector"],
            "historical enrollment")
    require(old["images"]["seg"] == d["images"]["seg"] and
            old["images"]["triples"] == d["images"]["triples"], "historical SEG")
    for key in ("cool","delivery","eligibility","graph","limits","monitor","owned","pages",
                "primary","secondary","workload","recycle_every","seed","prlimit"):
        require(old[key] == d[key], "historical design "+key)
    require(all(old["binaries"][k] != d["binaries"][k] for k in d["binaries"]),
            "distinct builds")
    pairs = [("ids","v5"),("ids","seg"),("http","seg"),("http","v5")]
    require([(j["mode"],j["layout"]) for j in old["jobs"]] == pairs, "baseline jobs")
    prior = json.loads(gzip.decompress(fetch("observations.json.gz")))
    require(len(prior) == len(final["sweeps"]) == 4, "historical sweep count")
    for i, run in enumerate(prior):
        name = f"seal{i}.json"
        sw = json.loads(fetch(name))
        require(final["sweeps"][i] == files["evidence/"+name] and sw["plan"] == final["plan"]
                and sw["job"] == old["jobs"][i], "historical sweep identity")
        require(len(run) == N and Counter(r["status"] for r in run) == sw["status"]
                and sw["issued"] == sum(r["issued"] for r in run), "historical coverage")
        for row, ref in zip(run,roster,strict=True):
            require(row["sweep"] == i and row["position"] == int(ref["position"]) and
                    row["case"] == ref["case"] and row["issued"] == (row["position"] <= sw["issued"]),
                    "historical case")
            require(verified(row) == (row["status"] == "ok"), "historical delivery")
            if verified(row):
                require(("v3" if row["primary"] == "match" else "hdt") == ref["authority"],
                        "historical cohort")
    return old, prior


def historical_rows(old, prior, runs):
    for job,run in zip(old["jobs"],prior,strict=True):
        for arm,current in zip(ORDER,runs,strict=True):
            if not arm.startswith(job["mode"]+"."):
                continue
            matched = list(zip(run,current,strict=True))
            common = joint(matched)
            ok = paired(common)
            require(all(l["rows"] == r["rows"] and
                        l.get("blank_nodes",0) == r.get("blank_nodes",0) for l,r in ok),
                    "historical reference shape")
            # Answer class labels are campaign-local. Never compare across packages.
            yield dict(historical=job["mode"]+"."+job["layout"], current=arm,
                       issued_old=sum(r["issued"] for r in run),
                       issued_new=sum(r["issued"] for r in current),
                       common_issued=len(common), common_verified=len(ok),
                       joint_old_only=sum(verified(a) and not verified(b) for a,b in common),
                       joint_new_only=sum(verified(b) and not verified(a) for a,b in common),
                       extra_exposure_old_verified=sum(verified(a) and not b["issued"] for a,b in matched),
                       extra_exposure_new_verified=sum(verified(b) and not a["issued"] for a,b in matched),
                       common_wall_old_ns=sum(a["wall_ns"] for a,b in ok),
                       common_wall_new_ns=sum(b["wall_ns"] for a,b in ok),
                       common_native_old_ns=sum(a["native_ns"] for a,b in ok),
                       common_native_new_ns=sum(b["native_ns"] for a,b in ok))


def storage_rows(old,d):
    t = d["treatment"]
    n = d["images"]["triples"]
    for key, base, side in (("caps.v5",old["images"]["v5"]["bytes"],0),
                            ("seg.A",d["images"]["seg"]["bytes"],0),
                            ("seg.B",d["images"]["seg"]["bytes"],t["node"]["bytes"]+t["page"]["bytes"])):
        graph = sum(base.values()) - base["dictionary.unified"]
        total = graph + side + base["dictionary.unified"]
        yield dict(layout=key, triples=n, payload_and_manifest=graph,
                   dictionary=base["dictionary.unified"], side_files=side, total_bytes=total,
                   payload_and_sides_B_per_triple=ratio(graph+side,n),
                   all_B_per_triple=ratio(total,n))


def changes(old, prior, runs):
    for job, run in zip(old["jobs"],prior,strict=True):
        for arm, current in zip(ORDER,runs,strict=True):
            if not arm.startswith(job["mode"]+"."):
                continue
            for a,b in zip(run,current,strict=True):
                if a["issued"] and b["issued"] and verified(a) != verified(b):
                    yield dict(historical=job["mode"]+"."+job["layout"], current=arm,
                               position=a["position"], case=a["case"], old_status=a["status"],
                               new_status=b["status"], old_rows=a["rows"], new_rows=b["rows"],
                               old_wall_ns=a["wall_ns"], new_wall_ns=b["wall_ns"])


def history_tables(root, campaign, roster, runs):
    d = campaign["design"]
    old,prior = linked(root,d,roster)
    return {"historical.tsv":tsv(historical_rows(old,prior,runs)),
            "historical_changes.tsv":tsv(changes(old,prior,runs)),
            "layouts.tsv":tsv(storage_rows(old,d))}
