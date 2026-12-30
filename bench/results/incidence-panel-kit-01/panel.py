"""Plan and execute a sealed, serial same-boot cross-arm comparison."""
import argparse
import fcntl
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reference import BASE, WIDTH, cases, identity, need, read, save
import receipt
import resources

MIB = 1 << 20
ARMS = ["A", "B", "dual-stars-plain", "dual-stars-auto", "forward-auto"]
ORIGINAL_SHA256 = {
    "native": "7796ec8423e7dbd6815f632adeefbfb32bebbfb528ab58a22c8b09f393dac28b",
    "04": "7809b3f16062358a9108d2f00f31c43ef0bf59029fe7ace82629100adff3616f",
    "10": "e1ddd08d7f9b7af36437dc69fa3659c26c3542d49764585e369be301c9d0b48c",
}
FILES = ("panel.py", "receipt.py", "reference.py", "extract.py", "resources.py", "pins.json")


def boot_id():
    if sys.platform == "darwin":
        return subprocess.check_output(["sysctl", "-n", "kern.bootsessionuuid"], text=True).strip()
    if sys.platform == "linux":
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    raise ValueError("same-boot check needs macOS or Linux")


def seal():
    data = {name: identity(BASE/name)["sha256"] for name in FILES}
    need(data["resources.py"] == "6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6",
         "resource helper drift")
    need(data["pins.json"] == "5664a37952e22a549bd8319b0e820d9459ccddce969baee35eb3446d2692061f",
         "reference pins changed")
    return data


def schedule(arms, keys, design):
    """One block is one case in one row. Reverse odd-size squares for Williams."""
    n = len(arms)
    base = [0] + [((i+1)//2 if i % 2 else -(i//2)) for i in range(1, n)]
    rows = [[arms[(j+shift) % n] for j in base] for shift in range(n)]
    if design == "williams" and n % 2:
        rows.extend(row[::-1] for row in rows[:])
    jobs = []
    for i in range(1 if design == "single" else len(rows)):
        for key in (keys if i % 2 == 0 else keys[::-1]):
            block = 1 + len(jobs) // n
            order = rows[(i + 2*keys.index(key)) % len(rows)]
            for j, arm in enumerate(order, 1):
                jobs.append(dict(seq=len(jobs)+1, block=block, round=i+1, position=j,
                                 case=key, arm=arm, slot=f"{block:02d}-{j}-{key}-{arm}"))
    return jobs


def locate_binaries(a):
    """Resolve trusted local executables. Rebuilds need explicit digest overrides."""
    binaries = {}
    for role, tag in (("native", "native"), ("rect", a.rect_version)):
        path = getattr(a, role).resolve(strict=True)
        need(path.is_file() and os.access(path, os.X_OK), f"expected executable for {role}")
        override = getattr(a, role + "_sha256")
        expected = ORIGINAL_SHA256[tag] if override is None else override
        need(identity(path)["sha256"] == expected, f"{role} SHA-256 differs at planning")
        need(all(k == tag or expected != v for k, v in ORIGINAL_SHA256.items()),
             f"{role} digest belongs to another original binary")
        binaries[role] = dict(path=str(path), sha256=expected)
    need(binaries["native"]["sha256"] != binaries["rect"]["sha256"], "same native and rect binary")
    return binaries


def plan(a):
    if a.toy:
        need(a.source_155 is None and a.source_158 is None, "toy takes no source paths")
    else:
        need(a.source_155 and a.source_158, "both --source-155 and --source-158 required")
    binaries = locate_binaries(a)
    a.output.mkdir(mode=0o700)
    dst = a.output.resolve(strict=True)
    arms = ARMS + ([a.sixth] if a.sixth else [])
    paths = {"155": a.source_155, "158": a.source_158, "toy": dst/"toy.spo"}
    known = cases(paths["toy"] if a.toy else None)
    keys = ["toy"] if a.toy else ["155", "158"]
    design = a.design or ("single" if a.toy else "latin")
    sources = {}
    for key in keys:
        src = paths[key]
        need(src.is_file() and src.stat().st_size == known[key]["source"]["bytes"], "source size")
        sources[key] = str(src.resolve())
    need(1 <= a.watchdog <= 3600 and a.reserve_mib >= 256, "watchdog or disk reserve")
    details = dict(version=1, code=seal(), boot=boot_id(), os=platform.platform(),
                   python=sys.version, machine=platform.machine(), time_ns=time.time_ns(),
                   arms=arms, design=design, binaries=binaries, sources=sources,
                   cases={k: known[k] for k in keys}, jobs=schedule(arms, keys, design),
                   calls=4, width=WIDTH, order_checks=a.orders, reserve_mib=a.reserve_mib,
                   watchdog=a.watchdog, rect_version=a.rect_version)
    save(dst/"plan.json", details)
    pin = identity(dst/"plan.json")
    save(dst/"seal.json", pin)
    print(f"Plan SHA256 {pin['sha256']}    {len(details['jobs'])} scheduled builds")
    return details


def stamp(path):
    st = path.stat()
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def check_inputs(p):
    need(p["boot"] == boot_id(), "boot changed")
    need(p["code"] == seal() and p["python"] == sys.version, "driver or Python changed")
    for binary in p["binaries"].values():
        need(identity(Path(binary["path"]))["sha256"] == binary["sha256"], "binary SHA-256 differs")


def commands(p, job, base):
    key, arm = job["case"], job["arm"]
    native = arm in receipt.NATIVE
    image = str(base/"image")
    src = p["sources"][key]
    case = p["cases"][key]
    binary = p["binaries"]["native" if native else "rect"]["path"]
    prefix = [binary, arm] if native else [binary]
    if native:
        build = [*prefix, "build", src, image]
    else:
        layout, codec = receipt.RECT[arm]
        build = [*prefix, "build", layout, src, image, codec]
    pair = [*prefix, "pair", image, case["shape"], *map(str, case["predicates"])]
    cmds = {"build": build}
    for mode in receipt.MODES:
        cmds[mode] = [*pair, mode, "4"]
    cmds["pages"] = [*pair, "pages", str(base/"pages"), str(WIDTH), *map(str, case["offsets"])]
    if native:
        cmds["probe"] = [*pair, "probe", "4"]
    cmds["cert"] = [*pair, "cert", str(base/"cert/answer.le")]
    if p["order_checks"]:
        if native:
            cmds["verify"] = [*prefix, "verify", image, src]
        else:
            for order in receipt.ORDERS:
                target = str(base/order/"proof.spo") if order == "SPO" else "-"
                cmds[order] = [*prefix, "scan", image, order, target]
    return cmds


def process(p, job, folder, name, command, built):
    folder.mkdir()
    save(folder/"request.json", {"command": command, "time_ns": time.time_ns()})
    result = {}
    try:
        margin = p["reserve_mib"] * MIB
        case = p["cases"][job["case"]]
        if name == "build":
            # A complete streaming digest immediately before each build warms the input.
            src = Path(p["sources"][job["case"]])
            start = time.perf_counter_ns()
            note = identity(src)
            result["warm_input_ns"] = time.perf_counter_ns()-start
            result["warm_input"] = note
            need(note == case["source"], "SPO SHA-256 or length differs")
            margin += 96 * case["rows"]
        else:
            margin += built["file"]["bytes"]
            if name == "cert":
                margin += case["certificate"]["bytes"]
            elif name == "SPO":
                margin += case["source"]["bytes"]
        free = shutil.disk_usage(folder).free
        result["free_before"] = free
        need(free >= margin, f"space guard needs {margin} bytes")
        result.update(resources.run(folder, command,
                      {"TRIPLELIGHT_SCRATCH_DIR": str(folder/"scratch")}, p["watchdog"], sample=True))
        result["execution_status"] = result["status"]
        if result["status"] == "ok":
            parsed = receipt.records(folder/"stdout", job["arm"])
            result["records"] = parsed
            result.update(receipt.check(name, parsed, folder, job["arm"], case, built))
    except Exception as e:
        result.update(status="invalid", reason=f"{type(e).__name__} {e}")
    for log in ("stdout", "stderr"):
        if (folder/log).is_file():
            result[log] = identity(folder/log)
    save(folder/"result.json", result)
    return result


class Proven:
    """Only a successful, retained first copy can back a later duplicate."""
    def __init__(self):
        self.images = {}
        self.certificates = {}

    def matching(self, key, digest):
        return next((v for (c, _), v in self.images.items() if c == key and v[1] == digest), None)

    def register(self, root, report, check=False):
        job = report["job"]
        case = job["case"]
        dest = root/job["slot"]
        first = (case, job["arm"])
        if first not in self.images:
            shared = self.matching(case, report["image"])
            if shared:
                self.images[first] = shared
            else:
                path = dest/"image"
                if check:
                    need(identity(path) == report["image"], "retained image changed")
                self.images[first] = (path, report["image"], stamp(path), job["slot"])
        if case not in self.certificates:
            path = dest/"cert/answer.le"
            if check:
                need(identity(path) == report["certificate"], "retained certificate changed")
            self.certificates[case] = (path, report["certificate"], stamp(path), job["slot"])


def same_copy(existing, expected):
    path, digest, signature, _ = existing
    return digest == expected and path.is_file() and stamp(path) == signature


def discard(path, existing, expected):
    need(path != existing[0] and not path.is_symlink() and path.is_file()
         and path.stat().st_nlink == 1 and same_copy(existing, expected)
         and identity(path) == expected, "duplicate proof unavailable, retaining file")
    path.unlink()
    return {"file": str(path), "matched": str(existing[0]), "identity": expected}


def slot(root, p, job, known):
    dest = root/job["slot"]
    dest.mkdir()
    save(dest/"start.json", {"job": job, "time_ns": time.time_ns()})
    key, arm = job["case"], job["arm"]
    case = p["cases"][key]
    src = Path(p["sources"][key])
    status, errors = {}, []
    image = None
    before = time.time_ns()
    prior = known.images.get((key, arm))
    same = False
    fresh_cert = False
    try:
        need(boot_id() == p["boot"], "boot changed before block")
        signature = stamp(src)
        commands_for_slot = commands(p, job, dest)
        for name, command in commands_for_slot.items():
            if name != "build" and image is None:
                status[name] = "not_run"
                continue
            if same and name in ("cert", "verify", *receipt.ORDERS):
                status[name] = "pinned_reuse"
                continue
            r = process(p, job, dest/name, name, command, image)
            status[name] = r["status"]
            if r["status"] != "ok":
                errors.append(f"{name} {r.get('reason', r['status'])}")
            elif name == "build":
                image = r
                prior = prior or known.matching(key, image["file"])
                if prior:
                    same = (same_copy(prior, image["file"]) and
                            same_copy(known.certificates[key], case["certificate"]))
                    if not same:
                        errors.append("rebuild differs from retained image")
            elif name == "cert":
                fresh_cert = True
        need(stamp(src) == signature, "source changed during trial")
        if image:
            need(identity(dest/"image") == image["file"], "image changed during trial")
        need((fresh_cert or same) and status.get("pages") == "ok", "unproven answer or pages")
        check_inputs(p)
    except Exception as e:
        errors.append(f"{type(e).__name__} {e}")
    report = dict(job=job, status="failed" if errors else "ok", errors=errors, stages=status,
                  start_ns=before, end_ns=time.time_ns(), image=image["file"] if image else None,
                  certificate=case["certificate"] if fresh_cert or same else None,
                  proof_from=prior[3] if same else job["slot"] if fresh_cert else None)
    save(dest/"report.json", report)
    if not errors:
        released = []
        try:
            if same:
                released.append(discard(dest/"image", prior, image["file"]))
            if fresh_cert and key in known.certificates:
                released.append(discard(dest/"cert/answer.le", known.certificates[key], case["certificate"]))
            if status.get("SPO") == "ok":
                source = (src, case["source"], signature, "original graph")
                released.append(discard(dest/"SPO/proof.spo", source, case["source"]))
        except (OSError, ValueError) as e:
            released.append({"retained": str(e)})
        save(dest/"retention.json", released)
        known.register(root, report)
    return report


def load(root):
    need(identity(root/"plan.json") == read(root/"seal.json"), "plan checksum")
    return read(root/"plan.json")


def run(root, p, blocks=None):
    check_inputs(p)
    known = Proven()
    pending = set()
    failed = 0
    for job in p["jobs"]:
        folder = root/job["slot"]
        if folder.exists():
            if (folder/"report.json").is_file():
                previous = read(folder/"report.json")
                need(previous["job"] == job, "previous job identity")
                if previous["status"] == "ok":
                    known.register(root, previous, check=True)
                    continue
            failed += 1
            continue
        if blocks and len(pending | {job["block"]}) > blocks:
            break
        pending.add(job["block"])
        check_inputs(p)
        result = slot(root, p, job, known)
        print(job["slot"], result["status"], " ".join(result["errors"]), flush=True)
        failed += int(result["status"] != "ok")
    return int(failed > 0)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    task = parser.add_subparsers(dest="action", required=True)
    mk = task.add_parser("plan")
    mk.add_argument("output", type=Path)
    for role in ("native", "rect"):
        mk.add_argument("--" + role, type=Path, required=True, help="trusted executable path")
        mk.add_argument("--" + role + "-sha256", help="expected SHA-256 of a local rebuild")
    mk.add_argument("--source-155", type=Path, help="sorted unique P106 SPO triples")
    mk.add_argument("--source-158", type=Path, help="sorted unique P106/P279 SPO triples")
    mk.add_argument("--toy", action="store_true")
    mk.add_argument("--orders", action="store_true")
    mk.add_argument("--sixth", choices=sorted(set(receipt.RECT)-set(ARMS)))
    mk.add_argument("--design", choices=("single", "latin", "williams"))
    mk.add_argument("--rect-version", choices=("04", "10"), required=True)
    mk.add_argument("--watchdog", type=int, default=180)
    mk.add_argument("--reserve-mib", type=int, default=768)
    start = task.add_parser("run")
    start.add_argument("output", type=Path)
    start.add_argument("--blocks", type=int)
    audit = task.add_parser("report")
    audit.add_argument("output", type=Path)
    a = parser.parse_args()
    if a.action == "plan":
        plan(a)
        return 0
    root = a.output.resolve(strict=True)
    p = load(root)
    if a.action == "report":
        import extract
        return extract.report(root, p)
    need(a.blocks is None or a.blocks > 0, "positive block count")
    with (root/"runner.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return run(root, p, a.blocks)


if __name__ == "__main__":
    sys.exit(main())
