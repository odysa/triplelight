"""Pack measured role diagnostics, verify them offline and pair physical controls."""

import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import role_native, role_native_v2
from .role_costs import require

ROOT = Path(__file__).resolve().parents[2] / "bench/results/role-prefix-panels"
SOURCES = {
    "v1": "bff0df90ef5380f574d85a0d9bdcc135716346f1",
    "v2": "6866874df37349c6b62e7f23adf74136260cad62",
}
FIELDS = ("request.json", "stdout", "stderr", "resources.json", "verdict.json")
ARCHIVE = ROOT / "captures.json.gz"


def capture(root):
    archive = {}
    for version, path, groups in (
        ("v1", root / "g5-receipts", ("frozen",)),
        ("v2", root / "g6-receipts", ("steps", "yago", "yago-joint")),
    ):
        source = path / groups[0]
        require((source / "source").read_text().strip() == SOURCES[version], "source")
        exe = (path / "launch").read_bytes()
        for group in groups:
            for plan in sorted((path / group).glob("*/plan.json")):
                raw = plan.read_text()
                design = json.loads(raw)
                require(
                    design["pins"]["binary"]
                    == {"sha256": sha256(exe).hexdigest(), "bytes": len(exe)},
                    "unregistered binary",
                )
                jobs = design["jobs"]
                attempts = [
                    {
                        field: (plan.parent / str(i) / field).read_text()
                        for field in FIELDS
                    }
                    for i in range(len(jobs))
                ]
                require(
                    len(list(plan.parent.glob("*/verdict.json"))) == len(jobs),
                    "extra attempt",
                )
                archive[f"{group}/{plan.parent.name}"] = dict(
                    plan=raw, attempts=attempts
                )
    return dict(sources=SOURCES, panels=archive)


def gold(version):
    return json.loads((ROOT / f"native-{version}.json").read_bytes())


def paths():
    return {f"frozen/{k}" for k in gold("v1")} | set(gold("v2")["campaigns"])


def check_plan(plan, version):
    settings = {
        "TL_FIBER_GAP": "bounded",
        "TL_FIBER_WALK": "both",
        "TL_SUCCINCT_CUTS": "span",
    }
    require(plan["settings"] == settings and plan["timeout"] == 180, "campaign limits")
    require((plan["arch"], plan["os"]) == ("arm64", "Darwin"), "host")
    flags = dict(mask_words=2**19, owner_keys=2**20, records=2**22, star=False)
    if version == "v2":
        require(type(plan["flags"]["positions"]) is bool, "navigation switch")
        flags["positions"] = plan["flags"]["positions"]
    require(plan["flags"] == flags, "changed flags")


def unpack(archive, root):
    require(
        archive["sources"] == SOURCES and set(archive["panels"]) == paths(), "campaigns"
    )
    for name, panel in archive["panels"].items():
        group, label = name.split("/")
        require(
            group in {"frozen", "steps", "yago", "yago-joint"}
            and all(part.isalnum() for part in label.split("-")),
            "unsafe label",
        )
        check_plan(json.loads(panel["plan"]), "v1" if group == "frozen" else "v2")
        target = root / group / label
        target.mkdir(parents=True)
        (target / "plan.json").write_text(panel["plan"])
        require(
            len(json.loads(panel["plan"])["jobs"]) == len(panel["attempts"]), "slots"
        )
        for i, data in enumerate(panel["attempts"]):
            slot = target / str(i)
            slot.mkdir()
            require(set(data) == set(FIELDS), "missing output")
            for field in FIELDS:
                (slot / field).write_text(data[field])
    require(role_native.audit(root / "frozen") == gold("v1"), "v1 logical replay")
    require(role_native_v2.audit(root) == gold("v2"), "v2 logical replay")


def pair(a, b):
    before, after = {}, {}
    for label, dest in ((a, before), (b, after)):
        for data in label["attempts"]:
            row = json.loads(data["stdout"])
            key = row["policy"], row["projection"]
            require(key not in dest, "duplicate run")
            if "failure" in row:
                require(
                    row["policy"] == "Reverse"
                    and "mass" not in row
                    and row["failure"] == "query-Budget",
                    "unexpected partial answer or rejection",
                )
            dest[key] = row
    require(set(before) <= set(after), "missing treatment")
    summary = Counter()
    for key, control in before.items():
        case = after[key]
        require(
            control.get("mass") == case.get("mass")
            and control.get("failure") == case.get("failure"),
            "changed answer",
        )
        if "failure" in control:
            summary["both_refused"] += 1
            continue
        x, y = control["search"], case["search"]
        for field in (
            "events",
            "pairs",
            "rounds",
            "ends",
            "meetings",
            "starts",
            "peak_records",
            "alias_reads",
            "suppressed",
            "reuse",
            "diagonal",
        ):
            require(x[field] == y[field], f"changed {field}")
        summary["matched"] += 1
        for kind, first, last in (
            ("seeks", x["seeks"], y["seeks"]),
            ("bytes", x["work"]["read_bytes"], y["work"]["read_bytes"]),
            (
                "total_bytes",
                x["work"]["read_bytes"] + control["prepare"]["work"]["read_bytes"],
                y["work"]["read_bytes"] + case["prepare"]["work"]["read_bytes"],
            ),
        ):
            sign = "fewer" if first > last else "more" if first < last else "tied"
            summary[f"{kind}_{sign}"] += 1
            summary[f"{kind}_before"] += first
            summary[f"{kind}_after"] += last
    return summary


def verify(archive):
    with TemporaryDirectory() as folder:
        unpack(archive, Path(folder))
    panels = archive["panels"]
    runs = {}
    for key, case in sorted(panels.items()):
        if key.startswith("frozen/"):
            other = key.replace("frozen/", "steps/")
        elif key.endswith("-seek"):
            other = key.removesuffix("-seek") + "-resume"
        else:
            continue
        treatment = panels[other]
        a, b = (json.loads(v["plan"]) for v in (case, treatment))
        require(
            a["pins"]["image"] == b["pins"]["image"]
            and a["pins"]["packet"] == b["pins"]["packet"],
            "different input",
        )
        require(
            a["settings"] == b["settings"]
            and not a["flags"].get("positions")
            and b["flags"]["positions"],
            "different design",
        )
        runs[key] = pair(case, treatment)
    counts = Counter(
        json.loads(item["verdict.json"])
        for panel in panels.values()
        for item in panel["attempts"]
    )
    totals = {}
    for scope in ("frozen", "yago", "yago-joint"):
        totals[scope] = sum(
            (v for k, v in runs.items() if k.startswith(scope + "/")), Counter()
        )
    return dict(campaigns=runs, comparison=totals, attempts=counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--capture", type=Path, help="root containing the original receipts"
    )
    args = parser.parse_args()
    if args.capture:
        ledger = capture(args.capture)
        verify(ledger)
        with ARCHIVE.open("xb") as f:
            f.write(
                gzip.compress(
                    json.dumps(ledger, sort_keys=True, separators=(",", ":")).encode(),
                    mtime=0,
                )
            )
    result = verify(json.loads(gzip.decompress(ARCHIVE.read_bytes())))
    print(json.dumps(result, sort_keys=True, indent=2))
