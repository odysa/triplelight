"""Project a pinned, already unpacked capture onto six anonymous CSV tables."""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r

check = r.check
digest = r.digest
METER = "native/src/bench/vldb/unified/trial/resources.py"
A_BUILD = "nbuild01/cycle"
A_SCAN = "tools10/release/native/cycle"
T_BUILD = "rbuild01/rect"
T_SCAN = "tools10/release/rect"
COMPARE = "rbuild01/compare"
SOURCE = dict(bytes=r.SIZE, sha256=r.RAW_SHA)
COMMIT = "a04a73be0149d8581f341f524cc8740c47ddb5f5"
PLANS = ("layout01", "align01", "order01", "held01")


def identity(path):
    return {"sha256": digest(path), "bytes": path.stat().st_size}


def read(path):
    return json.loads(path.read_bytes())


def manifest(path, missing=()):
    result = {}
    for line in path.read_text("ascii").splitlines():
        sha, name = line.split("  ")
        check(
            name not in result
            and r.valid(sha)
            and not Path(name).is_absolute()
            and ".." not in Path(name).parts,
            "inventory path",
        )
        result[name] = sha
        if name not in missing:
            file = path.parent / name
            check(
                file.resolve().is_relative_to(path.parent.resolve())
                and not file.is_symlink()
                and file.is_file()
                and digest(file) == sha,
                "inventory hash",
            )
    check(set(missing) <= result.keys(), "missing attestations")
    return result


def provenance(base, archive):
    check(digest(archive) == r.ARC_SHA and digest(base / "OBSERVATIONS") == r.OBS_SHA, "capture pins")
    observed = manifest(base / "OBSERVATIONS")
    check(len(observed) == 333, "capture size")
    for name in (
        "BUILDS01",
        "PAIRS01",
        "ORDERS",
        "HELD",
        "packet/SEAL",
        "packet/rect/SHA256SUMS",
        "packet/compare/SHA256SUMS",
    ):
        manifest(base / name)
    native = manifest(
        base / "native/INVENTORY",
        ("kit/archived.py", "kit/cycle.rs", "kit/pair.rs", "kit/prepare.py", "commit"),
    )
    init = manifest(base / "SEAL01", ("nbuild01/tests", A_BUILD))
    rect = manifest(base / "rbuild01/COMPILED", ("rect", "suite", "compare"))
    tools = manifest(
        base / "tools10/LIST",
        ("facade/archived.py", "facade/cycle.rs", "facade/pair.rs", "rect/SHA256SUMS"),
    )
    late = manifest(base / "tools10/release/RECEIPTS", ("rect", "suite", "native/tests", "native/cycle"))
    binary = {
        A_BUILD: init[A_BUILD],
        T_BUILD: rect["rect"],
        COMPARE: rect["compare"],
        A_SCAN: late["native/cycle"],
        T_SCAN: late["rect"],
    }
    old = read(base / "nbuild01/built.json")
    new = read(base / "tools10/release/native/built.json")
    for build, executable in ((old, A_BUILD), (new, A_SCAN)):
        check(
            build["binary"] == binary[executable]
            and build["compatible_with"] == build["commit"] == COMMIT,
            "native base",
        )
        check(
            build["resources"] == observed[METER] and build["rustc"].startswith("rustc 1.100.0 "),
            "native toolchain",
        )
    check(
        old["rlibs"] == new["rlibs"]
        and old["phase_sha256"] == new["phase_sha256"] == observed["nbuild01/phase.json"],
        "library reuse",
    )
    pins = dict(
        capture=r.ARC_SHA,
        observations=r.OBS_SHA,
        projection=r.RAW_SHA,
        native_build_adapter=native["kit/cycle.rs"],
        native_scan_adapter=tools["facade/cycle.rs"],
        native_build_bin=binary[A_BUILD],
        native_scan_bin=binary[A_SCAN],
        native_library=old["rlibs"]["production"],
        rect_original_bin=binary[T_BUILD],
        rect_revised_bin=binary[T_SCAN],
        comparator_bin=binary[COMPARE],
        rect_original_manifest=observed["packet/rect/SHA256SUMS"],
        rect_revised_manifest=tools["rect/SHA256SUMS"],
        comparator_source=observed["packet/compare/compare.rs"],
        native_source_manifest=observed["native/source.sha256"],
        resources_py=observed[METER],
        residency_py=observed["packet/layout_trials.py"],
    )
    for name in (
        "BUILDS01",
        "PAIRS01",
        "ORDERS",
        "HELD",
        "OMITTED",
        "builds.py",
        "compare_build.py",
        "steps.py",
        "all_orders.py",
        "recheck.py",
    ):
        pins[name] = observed[name]
    for phase in PLANS:
        for stem in ("plan", "report"):
            pins[phase + "_" + stem] = observed[phase + "/" + stem + ".json"]
    return binary, [dict(name=k, sha256=v) for k, v in pins.items()]


def projection(root, base, src, pins, phase, expected):
    key = "files" if phase == "layout01" else "inputs"
    originals = read(base / phase / "plan.json")[key]
    check(set(originals) == {str(src)} | {str(root / k) for k in expected}, "inputs")
    check(originals[str(src)] == SOURCE, "source")
    for k in expected:
        record = originals[str(root / k)]
        if k in pins:
            check(record["sha256"] == pins[k] and record["bytes"] > 0, "pinned image or binary")
        else:
            check(record == identity(base / k), "driver")


def capture_plans(base, binary, omitted):
    plans = {}
    reports = {}
    for phase in PLANS:
        plan = base / phase / "plan.json"
        report = base / phase / "report.json"
        log = (base / (phase + (".log" if phase == "layout01" else ".out"))).read_text().splitlines()
        check(log[0] == "plan_sha=" + digest(plan) and "report_sha=" + digest(report) in log, phase)
        check(
            (base / (phase + ".rc")).read_text().strip() == ("1" if phase == "order01" else "0"),
            phase + " status",
        )
        check((base / (phase + ".err")).stat().st_size == 0, phase + " driver stderr")
        plans[phase] = read(plan)
        reports[phase] = read(report)
    build, pair, scan, held = plans.values()
    check(
        build["kernel"] == "6.8.0-149-generic"
        and build["python"].startswith("3.12.3 ")
        and build["cpu"] == list(range(8)),
        "runtime",
    )
    check(
        build["address_limit"] == pair["limit"] == scan["cap"] == 13 << 30
        and build["threads"] == pair["threads"] == 1,
        "resources",
    )
    check(build["deadline"] == pair["timeout"] == 900 and scan["deadline"] == 480, "timeout")
    check(
        build["jobs"] == [list(t) for t in r.layout()] and pair["jobs"] == [list(t) for t in r.ALIGN],
        "build schedule",
    )
    check(
        scan["methods"] == list(r.ARMS) and scan["jobs"] == [[o, list(ix)] for o, ix in r.orders()],
        "order schedule",
    )
    files = [Path(k) for k in build["files"]]
    (src,) = [k for k in files if k.name == "sample100.spo"]
    (root,) = [k.parent for k in files if k.name == "builds.py"]
    images = [f"layout01/1-{i}/index.bin" for i in range(1, 7)]
    pins = binary | omitted
    projection(
        root,
        base,
        src,
        pins,
        "layout01",
        [A_BUILD, T_BUILD, "builds.py", METER, "packet/layout_trials.py"],
    )
    projection(
        root,
        base,
        src,
        pins,
        "align01",
        [T_BUILD, T_SCAN, "steps.py", "compare_build.py", METER, images[1]],
    )
    projection(
        root,
        base,
        src,
        pins,
        "order01",
        [T_SCAN, A_SCAN, COMPARE, "steps.py", "all_orders.py", METER, *images],
    )
    check(
        held["source"] == SOURCE and held["compare"] == scan["inputs"][str(root / COMPARE)],
        "held inputs",
    )
    check(
        held["raw"] == identity(base / "order01/report.json")
        and held["scope"] == "post hoc verification of original exports only",
        "posthoc source",
    )
    check(reports["layout01"]["equal"] == [True] * 6 and reports["order01"]["verified"] == 34, "gate")
    boot = build["host"]["boot"]
    health = [build["host"], pair["host"], scan["health"], held["admission"]]
    for phase, start in zip(PLANS, health, strict=True):
        report = reports[phase]
        after = report["host" if phase == "held01" else "after"]
        check(start["boot"] == after["boot"] == boot, "same boot")
    return root, src, plans, reports


def parse(lines, native):
    if native:
        return [json.loads(line) for line in lines]
    result = []
    for line in lines:
        stage, *items = line.split("\t")
        values = dict(item.split("=", 1) for item in items)
        check(len(values) == len(items), "duplicate key")
        result.append(
            dict(stage=stage, **{k: int(v) if v.isdecimal() else v for k, v in values.items()})
        )
    return result


class Capture:
    def __init__(self, base, archive):
        self.base = base
        binary, pins = provenance(base, archive)
        names = [f"layout01/1-{i}/index.bin" for i in range(1, 7)] + [
            f"order01/{n}/rows.bin" for n in r.HOLDS
        ]
        self.omitted = manifest(base / "OMITTED", names)
        check(len(self.omitted) == 8, "omitted inventory")
        self.root, self.src, self.plans, self.reports = capture_plans(base, binary, self.omitted)
        self.data = {k: [] for k in r.DATA}
        self.data["pins"] = pins
        self.images = {}
        self.holds = {}
        self.boot = self.plans["layout01"]["host"]["boot"]
        self.previous = 0
        self.schedule = iter(r.schedule())

    def process(self, trial, path, args, receipt):
        name, phase, arm, order, state = next(self.schedule)
        check(name == trial, "chronology")
        folder = self.base / path
        run = read(folder / "run.json")
        check(
            digest(folder / "run.json") == receipt and run["argv"] == [str(a) for a in args],
            name + " command",
        )
        before, entry, after = (run[k] for k in ("before", "admitted", "after"))
        check(all(q["boot"] == self.boot for q in (before, entry, after)), name + " boot")
        check(self.previous <= before["now_ns"] <= entry["now_ns"] < after["now_ns"], "overlap")
        check(after["now_ns"] - before["now_ns"] >= run["wall_ns"], "envelope")
        check(entry["available"] > 11 << 30 and entry["free"] > 12 << 30, "admission")
        self.previous = after["now_ns"]
        check(run["state"] == state, name + " cache")
        (cache,) = run["cache"]
        check(cache["verified"] is True and cache["state"] == state, name + " cache verification")
        pages = cache["pages"]
        wanted = (
            ["index.bin"] if phase == "export" else ["sample100.spo"] + (["rows.bin"] if order else [])
        )
        check([p["file"] for p in pages] == wanted, name + " inputs")
        first = pages[0]
        extra = pages[1] if len(pages) > 1 else dict(pages=0, resident=0)
        record = dict(
            trial=name,
            phase=phase,
            arm=arm,
            order=order,
            cache=state,
            pages=first["pages"],
            resident=first["resident"],
            extra_pages=extra["pages"],
            extra_resident=extra["resident"],
            timeout_s=run["seconds"],
            process=run["status"],
            exit_code=run["exit_code"],
        )
        record.update({k: run[k] for k in [*r.COUNT_FIELDS, "user_s", "system_s"]})
        record["run_sha256"] = receipt
        for channel in ("stdout", "stderr"):
            check(run[channel] == identity(folder / channel), channel)
            for field, val in run[channel].items():
                record[channel + "_" + field] = val
        self.data["runs"].append(record)
        return (folder / "stdout").read_text().splitlines()

    def build(self, phase, step, arm, state, mode, report):
        path = Path(phase) / step
        native = arm in r.NATIVE
        trial = step if phase == "layout01" else "pair-" + step
        image = self.root / path / "index.bin"
        if native:
            args = [self.root / A_BUILD, arm, "build", self.src, image]
        else:
            policy, codec = arm.split(":")
            args = [
                self.root / (T_SCAN if mode == "aligned" else T_BUILD),
                "build",
                policy,
                self.src,
                image,
                codec,
            ]
        verdict = read(self.base / path / "verdict.json")
        check([verdict[k] for k in ("id", "arm", "state", "status")] == [step, arm, state, "ok"], trial)
        if phase == "align01":
            check(
                report
                == read(self.base / path / "comparison.json")
                == dict(verdict, mode=mode, same=True),
                "pair byte check",
            )
        else:
            check(report == verdict, "layout receipt")
        data = parse(self.process(trial, path, args, report["receipt"]), native)
        check(data == report["data"] and data[0]["stage"] == "build", trial + " stdout")
        record = data[0]
        if native:
            check(record["engine"] == r.NATIVE[arm] and len(data) == 1, arm)
            keys = ("input_rows", "load_ns", "build_ns", "persist_ns", "load_through_sync_ns")
        else:
            check(
                arm == record["layout"] + ":" + record["codec"]
                and len(data) == 2
                and data[1]["stage"] == "image",
                arm,
            )
            keys = ("rows", "read_ns", "construct_ns", "write_sync_ns", "total_ns")
        stats = data[-1]
        ident = report["image"]
        check(
            stats["bytes"] == ident["bytes"]
            and ident["sha256"] == self.omitted[f"layout01/1-{r.ARMS.index(arm) + 1}/index.bin"],
            "image",
        )
        attrs = dict(
            arm=arm,
            rows=stats[keys[0]],
            bytes=ident["bytes"],
            image_sha256=ident["sha256"],
            headers=stats["framing" if native else "headers"],
        )
        attrs.update(
            {
                k: stats.get(k, "")
                for k in (
                    "navigation",
                    "payload",
                    "replicas",
                    "incidence",
                    "predicates",
                    "groups",
                    "members",
                    "modes",
                )
            }
        )
        if arm not in self.images:
            self.images[arm] = stats
            self.data["indexes"].append(attrs)
        else:
            check(attrs == self.data["indexes"][r.ARMS.index(arm)], trial + " image metadata")
        self.data["builds"].append(
            dict(
                trial=trial,
                gate=verdict["status"],
                same_bytes_checked=int(report.get("same", False)),
                rows=attrs["rows"],
                bytes=ident["bytes"],
                image_sha256=ident["sha256"],
                load_ns=record[keys[1]],
                construct_ns=record[keys[2]],
                persist_ns=record[keys[3]],
                through_sync_ns=record[keys[4]],
            )
        )

    def construction(self):
        layout = self.reports["layout01"]["rows"]
        for (step, arm, state), report in zip(r.layout(), layout, strict=True):
            self.build("layout01", step, arm, state, "", report)
        duplicates = read(self.base / "redundancy.json")
        for i, (arm, row) in enumerate(zip(r.ARMS, duplicates, strict=True)):
            image = f"layout01/1-{i + 1}/index.bin"
            check(
                row
                == dict(
                    arm=arm,
                    keep=image,
                    copy=f"layout01/2-{6 - i}/index.bin",
                    identical=layout[i]["image"],
                ),
                "dedup",
            )
            check(
                layout[i]["image"]
                == layout[11 - i]["image"]
                == self.plans["order01"]["inputs"][str(self.root / image)],
                "export source",
            )
        check(
            self.plans["align01"]["inputs"][str(self.root / "layout01/1-2/index.bin")]
            == layout[1]["image"],
            "paired target",
        )
        for i, ((cache, mode), report) in enumerate(
            zip(r.ALIGN, self.reports["align01"]["rows"], strict=True)
        ):
            self.build("align01", str(i), r.STAR, cache, mode, report)

    def proof(self, name, receipt, posthoc=None):
        order = name[:3]
        trial = order + ("-check" if posthoc else "-ref")
        path = Path("held01") / order if posthoc else Path("order01") / name / "reference"
        stream = self.root / "order01" / name / "rows.bin"
        lines = self.process(trial, path, [self.root / COMPARE, self.src, order, stream], receipt)
        ref, ok = parse(lines, False)
        if posthoc:
            check(
                posthoc["proof"] == lines and posthoc["validated_via"] == "post hoc 100M sort from raw",
                "held check",
            )
        check(
            ref["stage"] == "reference"
            and ref["order"] == order
            and ok == dict(stage="ok", index=0, file=json.dumps(str(stream)), rows=r.ROWS),
            "reference",
        )
        self.data["references"].append(
            dict(
                trial=trial,
                stream=name,
                order=order,
                source_sha256=self.plans["held01"]["source"]["sha256"],
                match=ok["stage"],
                rows=ref["rows"],
                bytes=ref["bytes"],
                first=ref["first"],
                last=ref["last"],
            )
        )

    def export(self, order, i, anchor, verdict):
        name = f"{order}-{i + 1}"
        path = Path("order01") / name
        arm = r.ARMS[i]
        native = arm in r.NATIVE
        check(
            verdict == read(self.base / path / "verdict.json")
            and verdict["arm"] == arm
            and verdict["order"] == order,
            "order verdict",
        )
        image = self.root / f"layout01/1-{i + 1}/index.bin"
        args = [self.root / A_SCAN, arm] if native else [self.root / T_SCAN]
        args += ["scan", image, order, self.root / path / "rows.bin"]
        data = parse(self.process(name, path / "read", args, verdict["captured"]), native)
        opened = data[0]
        scan = data[-1]
        check(opened["stage"] == "open" and scan["stage"] == "scan" and scan["order"] == order, "scan")
        if native:
            check(len(data) == 2 and opened["engine"] == r.NATIVE[arm], "native stream")
        else:
            check(len(data) == 3 and data[1] == self.images[arm], "scan metadata")
        output = verdict["output"]
        witness = posthoc = warning = ""
        if name in r.HOLDS:
            check(
                verdict["status"] == "unverified"
                and verdict["reason"].endswith("ValueError: scan stderr\n")
                and not {"data", "exact", "external"} & verdict.keys(),
                "original hold",
            )
            err = (self.base / path / "read/stderr").read_text()
            scratch = re.escape(str(self.root / path / "read/scratch"))
            check(
                re.fullmatch(
                    "derived orders: no store scratch directory for "
                    + scratch
                    + r"/tl-abc-\d+-\d+; large regroups spill to "
                    + scratch
                    + r"\n",
                    err,
                ),
                "unexpected warning",
            )
            check(self.omitted[str(path / "rows.bin")] == output["sha256"], "retained stream")
            self.holds[name] = (verdict, err)
            posthoc = order + "-check"
            warning = "derived_regroup_scratch"
        else:
            check(data == verdict["data"] and verdict["status"] == "ok", "gate")
            if anchor == name:
                check(verdict["exact"] == "sorted reference", "first witness")
                self.proof(name, verdict["external"])
                witness = order + "-ref"
            else:
                check(verdict["exact"] == "byte comparison to " + anchor, "file comparison")
                witness = anchor
        check(
            verdict["after"]["boot"] == self.boot and verdict["after"]["now_ns"] >= self.previous,
            "scan boot",
        )
        self.data["streams"].append(
            dict(
                trial=name,
                order=order,
                gate=verdict["status"],
                warning=warning,
                original_witness=witness,
                posthoc_witness=posthoc,
                image_sha256=self.plans["order01"]["inputs"][str(image)]["sha256"],
                rows=scan["rows"],
                output_bytes=output["bytes"],
                output_sha256=output["sha256"],
                open_ns=opened["open_ns" if native else "validated_ns"],
                scan_ns=scan["ns"],
                runs=scan.get("runs", ""),
                max_fibers=scan.get("max_fibers", ""),
            )
        )

    def project(self):
        self.construction()
        visits = ((order, i, f"{order}-{ids[0] + 1}") for order, ids in r.orders() for i in ids)
        for (order, i, anchor), report in zip(visits, self.reports["order01"]["rows"], strict=True):
            self.export(order, i, anchor, report)
        for name, orig, row in zip(
            r.HOLDS, self.plans["held01"]["orig"], self.reports["held01"]["rows"], strict=True
        ):
            check(
                (row["original"], row["warning"]) == self.holds[name]
                and orig == row["original"]
                and row["order"] == name[:3],
                "original export linkage",
            )
            self.proof(name, row["captured"], row)
        check(next(self.schedule, None) is None, "missing process")
        return self.data


def verify_sources(original, revised, builder, reader, comparator):
    """Verify separately published tools using their contents, independent of directory names."""
    r.validate_seal()
    pins = {p["name"]: p["sha256"] for p in r.load(r.HERE / "data")["pins"]}
    for key, path in (("rect_original_manifest", original), ("rect_revised_manifest", revised)):
        index = path / "SHA256SUMS"
        check(digest(index) == pins[key], key)
        manifest(index)
    for key, path in (
        ("native_build_adapter", builder),
        ("native_scan_adapter", reader),
        ("comparator_source", comparator),
    ):
        check(digest(path) == pins[key], key)


if __name__ == "__main__":
    if len(sys.argv) == 7 and sys.argv[1] == "--sources":
        verify_sources(*map(Path, sys.argv[2:]))
        raise SystemExit(0)
    if len(sys.argv) != 4:
        raise SystemExit("usage: prepare.py CAPTURE_DIRECTORY ORIGINAL_ARCHIVE NEW_DATA_DIRECTORY")
    capture, archive, output = map(Path, sys.argv[1:])
    r.write(output, Capture(capture, archive).project())
    r.summarize(r.load(output))
