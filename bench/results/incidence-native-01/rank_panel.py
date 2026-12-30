"""Compare old, rank-sliced, coalesced and adaptive V5 pages in isolated processes."""
import argparse
import csv
from collections import Counter
import itertools
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare
import receipt
import resources
from reference import (BASE, HEADER, MAX, TRIPLE, WIDTH, WORD, cases, describe, identity, need,
                       offsets, read, save, toy_source)

MODES = ("pages", "pages-rank", "pages-coalesced", "pages-adaptive")
MIB = 1 << 20


def boot_id():
    if sys.platform == "darwin":
        return subprocess.check_output(["sysctl", "-n", "kern.bootsessionuuid"], text=True).strip()
    if sys.platform == "linux":
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    raise ValueError("boot identity requires macOS or Linux")


def fixture(out, name):
    """Generate factor bytes and direct page oracles without a full intermediate."""
    if name == "toy":
        return cases()[name], toy_source(out)
    groups = {}
    if name == "hub":
        groups[0] = [9]
        groups[9] = [*range(4096), MAX]
    elif name == "needles":
        groups = {i*10: [MAX-i] for i in range(2048)}
    else:
        raise ValueError(name)
    raw = b"".join(TRIPLE.pack(*t) for t in sorted((v, 1, k) for k, ids in groups.items() for v in ids))
    src = out/"source.spo"
    with src.open("xb") as file:
        file.write(raw)
    cert = bytearray()
    count = sum(len(g)**2 for g in groups.values())
    at = offsets(count)
    if name == "hub":
        at[1] = 4096
        at[4] = count - 3
    pages = [bytearray() for _ in at]
    total = 0
    for center, ids in groups.items():
        n = len(ids)
        cert.extend(HEADER.pack(center, n, n, 0))
        cert.extend(b"".join(WORD.pack(v) for v in ids)*2)
        for i, start in enumerate(at):
            for rank in range(max(0, start-total), min(n*n, start+WIDTH-total)):
                a, b = divmod(rank, n)
                pages[i].extend(TRIPLE.pack(ids[a], center, ids[b]))
        total += n*n
    return dict(source=describe(raw), rows=len(raw)//24, shape="in_star", predicates=[1, 1],
                centers=len(groups), count=count, largest=max(len(g)**2 for g in groups.values()),
                entries=2*len(raw)//24, offsets=at, pages=list(map(describe, pages)),
                certificate=describe(cert)), src


def reuse(prior, keys, arms):
    """Use the first retained image with an accepted full factor certificate."""
    seal = read(prior/"seal.json")
    need(seal == identity(prior/"plan.json"), "prior plan changed")
    plan = read(prior/"plan.json")
    baseline = plan["native_build"]
    record = prepare.history()
    need(plan["binaries"]["native"]["sha256"] == baseline["binary"] and plan["width"] == WIDTH
         and baseline["variant"] == "base" and baseline["history"] == prepare.HISTORY
         and baseline["consumer"] == record["variants"]["base"]["consumer"],
         "unexpected prior binary, source or width")
    expected = cases()
    images = {}
    for key in keys:
        need(plan["cases"][key] == expected[key], "prior case differs from reference pins")
        for arm in arms:
            for job in plan["jobs"]:
                if (job["case"], job["arm"]) != (key, arm):
                    continue
                need(job["slot"] not in ("", ".", "..") and Path(job["slot"]).name == job["slot"],
                     "invalid prior slot")
                base = prior/job["slot"]
                if not (base/"report.json").is_file():
                    continue
                report = read(base/"report.json")
                if report["status"] != "ok" or report.get("proof_from") != job["slot"]:
                    continue
                check = read(base/"cert/result.json")
                build = read(base/"build/result.json")
                need(report["job"] == job and report["proof_from"] == job["slot"]
                     and report["certificate"] == check["certificate"] == expected[key]["certificate"]
                     and check["derived_pages"] == expected[key]["pages"]
                     and report["image"] == build["file"] and check["status"] == build["status"] == "ok"
                     and build["warm_input"] == expected[key]["source"], "prior image lacks exact proof")
                image = base/"image"
                origin = job["slot"]
                if key != "toy":
                    expected_image = record["protocol"]["pages"]["images"][f"{key}-{arm}"]
                    need(report["image"] == expected_image, "image differs from measured input")
                need(image.is_file() and image.stat().st_size == report["image"]["bytes"],
                     "missing image or length drift")
                images[(key, arm)] = dict(path=str(image), file=report["image"],
                                           origin=origin, slot=job["slot"], prior_plan=seal, prior_boot=plan["boot"])
                break
            need((key, arm) in images, "no retained, certified image for case and arm")
    return images


def order(design, slot):
    if design == "single":
        return [MODES if slot % 2 == 0 else MODES[::-1]]
    pattern = (0, 1, 3, 2) if design == "williams" else tuple(range(4))
    rotations = [tuple(MODES[(i+k)%4] for k in pattern) for i in range(4)]
    return rotations[slot % len(rotations):] + rotations[:slot % len(rotations)]


def validate_pages(output, folder, arm, case, mode, trace):
    checked = receipt.check("pages", output, folder, arm, case, None)
    for i, r in enumerate(output[2:]):
        need(("cache_delta" in r) == trace, "trace mode differs")
        if trace:
            delta = r["cache_delta"]
            need(len(delta) == 6 and all(len(v) == 5 and all(isinstance(x, int) and x >= 0 for x in v)
                                         for v in delta), "cache trace shape")
        if mode == "pages":
            need("rank" not in r, "old mode ran as a rank query")
            continue
        info = r["rank"]
        receipt.numbers(info, "logical_ids requested_ids blocks intervals lookups")
        n = r["rows"]
        same = case["shape"] != "path" and case["predicates"][0] == case["predicates"][1]
        merged = same and mode in ("pages-coalesced", "pages-adaptive")
        receipt.numbers(info, "span_probes accepted_spans grouped_centers")
        probes, spans, grouped = (info[k] for k in ("span_probes", "accepted_spans", "grouped_centers"))
        unmerged = info["blocks"] * (1 if merged else 2)
        need(0 <= spans <= probes <= 2 and 3*spans <= grouped <= unmerged
             and bool(grouped) == bool(spans) and (not probes or mode == "pages-adaptive"),
             "invalid span counters")
        need(info["strategy"] == mode and
             0 <= r["batch_rows"] == info["requested_ids"] <= info["logical_ids"] <= n*2
             and info["blocks"] <= n and info["lookups"] == unmerged-grouped+2*probes
             and unmerged-grouped+spans <= info["intervals"] <= 3*info["blocks"], f"rank counters {i}")
        need(bool(n) == bool(info["requested_ids"]), f"empty interval mismatch {i}")
        if not merged:
            need(info["requested_ids"] == info["logical_ids"], "unexpected rank collapse")
    return checked


def launch(folder, cmd, options, case, arm, stage, source, trace, seconds):
    folder.mkdir()
    save(folder/"request.json", {"command": cmd, "trace": trace, "deadline_s": seconds})
    result = {}
    try:
        src = Path(source["path"])
        signature = src.stat()
        start = time.perf_counter_ns()
        need(identity(src) == source["file"], "input digest changed")
        result["warm_ns"] = time.perf_counter_ns()-start
        need(shutil.disk_usage(folder).free >= 256*MIB + signature.st_size +
             (case["certificate"]["bytes"] if stage == "cert" else 0), "insufficient disk")
        env = {"TRIPLELIGHT_SCRATCH_DIR": str(folder/"scratch"), **options}
        if trace:
            env["TRIPLELIGHT_TRACE_BLOCK_CACHE"] = "1"
        result.update(resources.run(folder, cmd, env, seconds, sample=True))
        result["execution_status"] = result["status"]
        if result["status"] == "ok":
            rows = receipt.records(folder/"stdout", arm)
            result["records"] = rows
            if stage in MODES:
                result.update(validate_pages(rows, folder, arm, case, stage, trace))
            else:
                result.update(receipt.check(stage, rows, folder, arm, case, None))
            st = src.stat()
            fields = ("st_dev", "st_ino", "st_size", "st_ctime_ns", "st_mtime_ns")
            need(all(getattr(signature, f) == getattr(st, f) for f in fields), "input changed")
    except Exception as e:
        result.update(status="invalid", reason=f"{type(e).__name__} {e}")
    save(folder/"result.json", result)
    return result


def rows(item, result):
    pages = []
    if result["status"] != "ok":
        return pages
    op, view, *records = result["records"]
    for r in records:
        stats = r.get("rank", {})
        row = {**item, "index": r["index"], "offset": r["offset"], "limit": r["limit"],
               "rows": r["rows"], "batch_rows": r["batch_rows"], "page_ns": r["ns"],
               "open_ns": op["open_ns"], "view_ns": view["total_ns"],
               "sha256": result["pages"][r["index"]]["sha256"],
               **{k: v for k, v in stats.items() if k != "strategy"}}
        if "cache_delta" in r:
            for i, metric in enumerate(("hits", "misses", "reads", "requested_bytes", "evictions")):
                row[metric] = sum(perm[i] for perm in r["cache_delta"])
        pages.append(row)
    return pages


def table(file, data):
    keys = list(dict.fromkeys(k for row in data for k in row))
    with file.open("x", encoding="utf-8", newline="") as stream:
        w = csv.DictWriter(stream, fieldnames=keys)
        w.writeheader()
        w.writerows(data)


def compare(data):
    by = {}
    for row in data:
        key = tuple(row[k] for k in ("case", "arm", "round", "index", "offset", "rows"))
        by.setdefault(key, {})[row["strategy"]] = row
    paired = []
    for key, group in by.items():
        if len(group) != len(MODES):
            continue
        line = dict(zip(("case", "arm", "round", "index", "offset", "rows"), key))
        for mode in MODES:
            for value in ("batch_rows", "page_ns", "lookups", "requested_bytes", "reads"):
                if value in group[mode]:
                    line[mode+"_"+value] = group[mode][value]
        paired.append(line)
    return paired


def run(a):
    out = a.output.resolve()
    out.mkdir(mode=0o700)
    prepare.verify_materials()
    meta = prepare.checked_build(a.build, "adaptive")
    binary = (a.build/"cycle").resolve(strict=True)
    if not a.design:
        a.design = "single" if a.fixture else "williams"
    need(1 <= a.watchdog <= 3600, "watchdog")
    boot = boot_id()
    arms = a.arm or ["A","B"]
    need(len(set(arms)) == len(arms), "duplicate arm")
    if a.prior or a.images:
        keys = a.case or ["155","158"]
        need(len(set(keys)) == len(keys), "duplicate case")
        inputs = {k: cases()[k] for k in keys}
        if a.prior:
            images = reuse(a.prior.resolve(strict=True), keys, arms)
        else:
            need("toy" not in keys, "use --fixture toy for generated data")
            a.certify = True
            pins = prepare.history()["protocol"]["pages"]["images"]
            root = a.images.resolve(strict=True)
            images = {(k,b): dict(path=str(root/f"{k}-{b}.image"), file=pins[f"{k}-{b}"])
                      for k in keys for b in arms}
            for item in images.values():
                need(identity(Path(item["path"])) == item["file"], "external image digest differs")
        src = None
    else:
        need(not a.case, "case selection requires --prior or --images")
        keys = [a.fixture]
        inputs = {}
        inputs[a.fixture], src = fixture(out, a.fixture)
        images = {}
    real_design = keys == ["155", "158"] and arms == ["A", "B"] and a.design == "williams"
    panel = list(itertools.product(keys, arms))
    schedules = [order(a.design, i) for i in range(len(panel))]
    jobs = []
    for rnd in range(len(schedules[0])):
        for i in range(len(panel)) if rnd % 2 == 0 else reversed(range(len(panel))):
            key, arm = panel[i]
            for j, mode in enumerate(schedules[i][rnd]):
                jobs.append(dict(case=key, arm=arm, round=rnd+1, position=j+1, strategy=mode,
                                 directory=f"{key}-{arm}-{rnd+1}-{j+1}-{mode}"))
    save(out/"plan.json", dict(boot=boot, os=platform.platform(), build=meta, design=a.design,
         driver=prepare.sha(BASE/"rank_panel.py"), trace=a.trace, watchdog=a.watchdog,
         inputs=inputs, prior_images={f"{k}-{b}":v for (k,b),v in images.items()}, jobs=jobs,
         fresh_certificate=a.certify or bool(src)))
    if real_design:
        expected = prepare.history()["protocol"]["pages"]
        need(prepare.jobs_digest(jobs) == expected["jobs_sha256"], "page schedule drift")
    checks, processes, pages = {}, [], []
    for key, arm in panel:
        base = [str(binary), arm]
        case = inputs[key]
        work = out/f"check-{key}-{arm}"
        work.mkdir()
        statuses = {}
        if src:
            graph = dict(path=str(src), file=case["source"])
            report = launch(work/"build", [*base,"build",str(src),str(work/"image")],
                            {},case,arm,"build",graph,False,a.watchdog)
            statuses["build"] = report["status"]
            if report["status"] == "ok":
                images[key,arm] = dict(path=str(work/"image"), file=report["file"])
                report = launch(work/"verify", [*base,"verify",str(work/"image"),str(src)],
                                {},case,arm,"verify",images[key,arm],False,a.watchdog)
                statuses["verify"] = report["status"]
        if (src or a.certify) and (key, arm) in images:
            image = images[key,arm]
            cmd = [*base,"pair",image["path"],case["shape"],*map(str,case["predicates"]),
                   "cert",str(work/"cert/answer.le")]
            report = launch(work/"cert",cmd,{},case,arm,"cert",image,False,a.watchdog)
            statuses["cert"] = report["status"]
        checks[key,arm] = statuses
        save(work/"status.json", statuses)
    for job in jobs:
        key, arm, mode = (job[k] for k in ("case","arm","strategy"))
        folder = out/job["directory"]
        case = inputs[key]
        if any(v != "ok" for v in checks[key,arm].values()):
            processes.append({**job, "status":"not_run", "reason":"prerequisite failed"})
            continue
        source = images[key,arm]
        cmd = [str(binary),arm,"pair",source["path"],case["shape"],*map(str,case["predicates"]),
               mode,str(folder),str(WIDTH),*map(str,case["offsets"])]
        r = launch(folder,cmd,{},case,arm,mode,source,a.trace,a.watchdog)
        proc = {**job, **{k:v for k,v in r.items() if k not in ("records","pages")}}
        emitted = rows(job,r)
        if emitted:
            pages.extend(emitted)
            proc["view_ns"] = emitted[0]["view_ns"]
            proc["seven_pages_ns"] = sum(x["page_ns"] for x in emitted)
            proc["open_view_first_ns"] = proc["open_ns"] + proc["view_ns"] + emitted[0]["page_ns"]
            proc["open_view_seven_ns"] = proc["open_ns"] + proc["view_ns"] + proc["seven_pages_ns"]
        processes.append(proc)
    matched = compare(pages)
    table(out/"processes.csv", processes)
    table(out/"pages.csv", pages)
    table(out/"matched.csv", matched)
    status = Counter(j["status"] for j in processes)
    intact = (boot == boot_id() and meta["binary"] == prepare.sha(binary) and
              all(identity(Path(im["path"])) == im["file"] for im in images.values()))
    complete = status["ok"] == len(jobs) and len(matched)*len(MODES) == len(jobs)*7 and intact
    qa = dict(complete=complete, statuses=status, inputs_and_boot_intact=intact,
              page_calls=len(pages), matched_quartets=len(matched), trace=a.trace)
    save(out/"qa.json",qa)
    print(qa)
    return int(not complete)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    cli.add_argument("output",type=Path)
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--prior",type=Path,help="sealed baseline panel output")
    source.add_argument("--fixture",choices=("toy","hub","needles"))
    source.add_argument("--images",type=Path,help="directory of exact 155-A.image and peers")
    cli.add_argument("--arm",action="append",choices=("A","B"))
    cli.add_argument("--case",action="append",choices=("155","158","toy"))
    cli.add_argument("--design",choices=("single","latin","williams"))
    cli.add_argument("--watchdog",type=int,default=180)
    cli.add_argument("--certify",action="store_true",help="also regenerate and check every certificate")
    cli.add_argument("--trace",action="store_true",help="diagnostic cache counters only")
    cli.add_argument("--build",type=Path,required=True,help="rebuilt adaptive reader directory")
    sys.exit(run(cli.parse_args()))
