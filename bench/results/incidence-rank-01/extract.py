"""Project the sealed capture or a successful local replay onto an anonymous table."""

import json
from pathlib import Path
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import study as s
from study import require, digest


def identity(data):
    return dict(bytes=len(data), sha256=digest(data))


def archive(path, pins):
    require(digest(path.read_bytes()) == pins["receipts"]["archive"], "capture hash")
    # Read members in memory. Uppercase receipt names collide with directory names
    # on some filesystems. No archive member is extracted onto the host.
    files = {}
    with tarfile.open(path, "r:gz") as tar:
        for entry in tar:
            require(entry.isfile() and entry.name not in files, "duplicate or non-file member")
            files[entry.name] = tar.extractfile(entry).read()

    def verify(name, sha, prefix="", skip=()):
        require(digest(files[name]) == sha, "manifest pin")
        names = set()
        for line in files[name].decode("ascii").splitlines():
            expected, member = line.split("  ")
            require(member not in names, "duplicate inventory name")
            names.add(member)
            if member not in skip:
                require(digest(files[prefix + member]) == expected, "manifest entry")
        return names

    receipts = pins["receipts"]
    (inventory,) = [n for n, b in files.items() if digest(b) == receipts["inventory"]]
    require(
        verify(inventory, receipts["inventory"]) == files.keys() - {inventory} and len(files) == 232,
        "capture inventory",
    )
    for phase, token, key in (("rank13", "RANK13", "rank"), ("sweep13", "SWEEP13", "sweep")):
        verify(token, receipts[key])
        for suffix in (".py", "/plan.json", "/report.json"):
            require(digest(files[phase + suffix]) == receipts[phase + suffix], "historical phase")
    verify("tools13/rect/SHA256SUMS", pins["src13"], "tools13/rect/")
    checked = "tools13/release/RECEIPTS"
    verify(checked, digest(files[checked]), "tools13/release/", ("rect", "suite"))
    require(pins["tool"]["sha256"] + "  rect" in files[checked].decode().splitlines(), "compiled binary")
    require(
        files["tools13/LIST"].decode().splitlines() == [pins["src13"] + "  rect/SHA256SUMS"], "sources"
    )
    return files.__getitem__


def decode(lines):
    data = []
    for line in lines:
        tag, *fields = line.split("\t")
        pairs = dict(f.split("=", 1) for f in fields)
        require(len(pairs) == len(fields), "duplicate field")
        data.append(dict(stage=tag, **{k: int(v) if v.isdecimal() else v for k, v in pairs.items()}))
    return data


class Audit:
    def __init__(self, get, pins, tools, page_bytes=4096):
        self.page_bytes = page_bytes
        self.get = get
        self.pins = pins
        self.rows = []
        self.tools = tools
        self.previous = 0
        self.boot = None
        self.root = None
        self.source = None

    def read(self, name):
        return json.loads(self.get(name))

    def phase(self, tag):
        plan_file = tag + "/plan.json"
        report_file = tag + "/report.json"
        log = self.get(tag + ".out").decode().splitlines()
        require(self.get(tag + ".rc").strip() == b"0" and not self.get(tag + ".err"), "stage outcome")
        require(
            log[0] == "plan_sha=" + digest(self.get(plan_file))
            and "report_sha=" + digest(self.get(report_file)) in log,
            "phase linkage",
        )
        plan = self.read(plan_file)
        result = self.read(report_file)
        host = plan["host"]
        require(host["available"] > 11 << 30 and host["free"] > 12 << 30, "stage admission")
        if self.boot is None:
            self.boot = host["boot"]
            (self.root,) = [Path(k).parent for k in plan["inputs"] if Path(k).name == tag + ".py"]
            (self.source,) = [Path(k) for k, v in plan["inputs"].items() if v == self.pins["source"]]
        require(host["boot"] == self.boot and host["now_ns"] >= self.previous, "boot or chronology")
        self.previous = host["now_ns"]
        expected = {
            str(self.source): self.pins["source"],
            str(self.root / "layout01/1-2/index.bin"): self.pins["image"],
        }
        common = ["steps.py", "native/src/bench/vldb/unified/trial/resources.py", "tools13/release/rect"]
        others = (
            ["rbuild01/rect"]
            if tag == "rank13"
            else ["rbuild01/compare", "all_orders.py", "order01/report.json"]
        )
        for name in [tag + ".py", *common, *others]:
            pin = self.tools[name]
            require(plan["inputs"][str(self.root / name)]["sha256"] == pin, "input revision")
            expected[str(self.root / name)] = plan["inputs"][str(self.root / name)]
        require(plan["inputs"] == expected, "input inventory")
        if tag == "rank13":
            require(
                plan["jobs"] == list(map(list, s.builds()))
                and (plan["limit"], plan["timeout"], plan["threads"]) == (13 << 30, 900, 1),
                "build design",
            )
            self.build(result["rows"])
        else:
            require(
                plan["jobs"] == [[o, list(m)] for o, m in s.orders()]
                and (plan["cap"], plan["deadline"]) == (13 << 30, 480),
                "read design",
            )
            require(
                plan["expected"]
                == {o: dict(bytes=s.N * 24, sha256=h) for o, h in self.pins["orders"].items()}
                and result["verified"] == 24,
                "read controls",
            )
            self.export(result["rows"])
        end = result.get("after", result.get("host"))
        require(end["boot"] == self.boot and end["now_ns"] >= self.previous, "stage end")
        self.previous = end["now_ns"]

    def process(self, path, job, args, files, receipt):
        name, role, mode, state, order, witness = job
        run = self.read(path + "/run.json")
        require(
            receipt == digest(self.get(path + "/run.json")) and run["argv"] == list(map(str, args)),
            name + " invocation",
        )
        before, entry, after = (run[k] for k in ("before", "admitted", "after"))
        require(
            self.previous <= before["now_ns"] <= entry["now_ns"] < after["now_ns"]
            and all(q["boot"] == self.boot for q in (before, entry, after)),
            "sequential same boot",
        )
        self.previous = after["now_ns"]
        require(
            entry["available"] > 11 << 30
            and entry["free"] > 12 << 30
            and after["now_ns"] - before["now_ns"] >= run["wall_ns"],
            "admission",
        )
        for k in ("stdout", "stderr"):
            require(run[k] == identity(self.get(path + "/" + k)), k)
        require(
            all(t["verified"] is False and t["state"] == state for t in run["cache"][:-1]),
            "unexpected cache retry",
        )
        cache = run["cache"][-1]
        pages = cache["pages"]
        require(
            run["state"] == cache["state"] == state
            and cache["verified"] is True
            and [p["file"] for p in pages] == [f.name for f in files],
            "file preparation",
        )
        extra = pages[1] if len(pages) > 1 else dict(pages=0, resident=0)
        record = dict(
            trial=name,
            role=role,
            mode=mode,
            cache=state,
            order=order,
            witness=witness,
            status=run["status"],
            exit_code=run["exit_code"],
            stderr_bytes=run["stderr"]["bytes"],
            timeout_s=run["seconds"],
            attempts=len(run["cache"]),
            page_bytes=self.page_bytes,
            pages=pages[0]["pages"],
            resident=pages[0]["resident"],
            extra_pages=extra["pages"],
            extra_resident=extra["resident"],
        )
        record.update({k: run[k] for k in (*s.COUNTERS, "user_s", "system_s")})
        record.update(receipt=receipt, stdout_sha256=run["stdout"]["sha256"], first="", last="")
        record.update(dict.fromkeys(s.BUILD_FIELDS + s.SCAN_FIELDS, ""))
        self.rows.append(record)
        return record, decode(self.get(path + "/stdout").decode().splitlines())

    def build(self, results):
        for i, ((state, mode), r) in enumerate(zip(s.builds(), results, strict=True)):
            path = f"rank13/{i}"
            verdict = self.read(path + "/verdict.json")
            require(
                r == self.read(path + "/comparison.json") == dict(verdict, mode=mode, same=True),
                "same image",
            )
            method = "dual-stars" if mode == "source" else mode
            tool = self.root / ("rbuild01/rect" if mode == "source" else "tools13/release/rect")
            job = f"build{i:02}", "build", mode, state, "", "image04"
            row, data = self.process(
                path,
                job,
                [tool, "build", method, self.source, self.root / path / "index.bin", "auto"],
                [self.source],
                r["receipt"],
            )
            require(
                r["id"] == str(i)
                and r["arm"] == method + ":auto"
                and r["state"] == state
                and r["status"] == "ok"
                and r["data"] == data,
                "build gate",
            )
            times, image = data
            require(
                times["stage"] == "build"
                and times["layout"] == method
                and times["codec"] == "auto"
                and image == self.pins["image_fields"]
                and r["image"] == self.pins["image"],
                "builder activation",
            )
            row.update(
                rows=image["rows"],
                same=int(r["same"]),
                bytes=image["bytes"],
                candidate_sha256=r["image"]["sha256"],
            )
            row.update({k: times[k] for k in s.BUILD_FIELDS})

    def export(self, results):
        image = self.root / "layout01/1-2/index.bin"
        scheduled = ((order, mode, methods[0]) for order, methods in s.orders() for mode in methods)
        for (order, mode, first), r in zip(scheduled, results, strict=True):
            name = order + "-" + mode
            path = "sweep13/" + name
            target = self.root / path / "rows.bin"
            require(
                r == self.read(path + "/verdict.json")
                and r["order"] == order
                and r["mode"] == mode
                and r["status"] == "ok",
                "order verdict",
            )
            witness = order + "-ref" if first == mode else order + "-" + first
            job = name, "export", mode, "warm", order, witness
            row, data = self.process(
                path + "/read",
                job,
                [self.root / "tools13/release/rect", "read", mode, image, order, target],
                [image],
                r["receipt"],
            )
            opened, metadata, scan = data
            require(
                r["data"] == data
                and opened["stage"] == "open"
                and metadata == self.pins["image_fields"]
                and scan["stage"] == "scan"
                and scan["order"] == order,
                "reader activation",
            )
            require(r["after"]["boot"] == self.boot, "export boot")
            row.update(
                rows=scan["rows"],
                same=1,
                bytes=r["output"]["bytes"],
                candidate_sha256=r["output"]["sha256"],
                open_ns=opened["validated_ns"],
                scan_ns=scan["ns"],
            )
            row.update({k: scan[k] for k in s.SCAN_FIELDS[2:]})
            if first == mode:
                require(r["exact"] == "sorted source", "independent reference")
                job = witness, "reference", mode, "warm", order, "raw"
                q, (proof, ok) = self.process(
                    path + "/sorted",
                    job,
                    [self.root / "rbuild01/compare", self.source, order, target],
                    [self.source, target],
                    r["proof"],
                )
                require(
                    proof["stage"] == "reference"
                    and proof["order"] == order
                    and ok == dict(stage="ok", index=0, file=json.dumps(str(target)), rows=s.N),
                    "sort proof",
                )
                q.update(
                    rows=proof["rows"],
                    same=1,
                    bytes=proof["bytes"],
                    candidate_sha256=row["candidate_sha256"],
                    first=proof["first"],
                    last=proof["last"],
                )
            else:
                require(
                    r["exact"] == "bytewise to " + witness and "proof" not in r, "bytewise comparison"
                )
            require(r["after"]["now_ns"] >= self.previous, "export end")
            self.previous = r["after"]["now_ns"]

    def project(self, out):
        self.phase("rank13")
        self.phase("sweep13")
        s.validate(self.rows)
        s.write(out, dict(runs=self.rows))


def tools(pins):
    old = pins["old"]
    return {
        "steps.py": old["steps.py"],
        "all_orders.py": old["all_orders.py"],
        "native/src/bench/vldb/unified/trial/resources.py": old["resources_py"],
        "rank13.py": pins["receipts"]["rank13.py"],
        "sweep13.py": pins["receipts"]["sweep13.py"],
        "tools13/release/rect": pins["tool"]["sha256"],
        "rbuild01/rect": old["rect_original_bin"],
        "rbuild01/compare": old["comparator_bin"],
        "order01/report.json": old["order01_report"],
    }


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: extract.py ORIGINAL_ARCHIVE NEW_TABLE_DIRECTORY")
    pins = s.anchors()
    Audit(archive(Path(sys.argv[1]), pins), pins, tools(pins)).project(Path(sys.argv[2]))
