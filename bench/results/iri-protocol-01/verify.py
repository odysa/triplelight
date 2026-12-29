"""No enrollment, engine, socket or external input. Exercise positive and negative cases."""

from pathlib import Path
import sys
import tempfile
import shutil

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare
import fresh
import enrolled
import protocol as p
import pins
import tests


def reject(func, *args):
    try:
        func(*args)
    except ValueError:
        return
    raise AssertionError("accepted altered evidence")


def sample():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        reference = {}
        for key in enrolled.GRAPH["files"]:
            data = key.encode()
            (root / key).write_bytes(data)
            reference[key] = dict(bytes=len(data), sha=p.sha(data))
        stamps = prepare.full_image(root, reference)
        p.check(set(stamps) == set(reference), "incomplete inventory")
        reject(prepare.full_image, root, enrolled.GRAPH["files"])
        for key in reference:
            path = root / key
            path.write_bytes(b"-"*len(key))
            reject(prepare.full_image, root, reference)
            path.write_bytes(key.encode())
        (root / "extra").touch()
        reject(prepare.full_image, root, reference)


def assignments(name):
    # Only synthetic metadata inside this test. The unbound driver cannot run it.
    reg = tests.registration(Path("/synthetic/new"), name, 8, name == "A")
    pins.verify_contract(reg)
    reject(pins.verify, reg)
    ref = enrolled.REF
    files = enrolled.GRAPH["files"]
    releases = {}
    for role in ref["sources"]:
        hashes = {mode: p.sha((role+mode).encode()) for mode in pins.PROGRAM}
        entries = enrolled.release(role, hashes)
        releases[role] = p.sha(entries.encode())
        if role in reg["builds"]:
            reg["builds"][role].update(entries=entries, pin=releases[role])
    reg["snapshot"] = dict(enrollment="bi11-full-image-v1", releases=releases, files=files,
                           manifest=ref["manifest"], sample_sha256=ref["sample_sha256"],
                           stamps={k: [0, 0, f["bytes"], 0, 0] for k, f in files.items()})
    enrolled.admit(reg)
    reject(enrolled.admit, dict(reg, jobs=reg["jobs"][1:]))
    reject(enrolled.admit, dict(reg, jobs=reg["jobs"][::-1]))
    reject(enrolled.admit, dict(reg, snapshot=dict(reg["snapshot"], files={})))
    reject(enrolled.admit, dict(reg, policies={}))
    reject(enrolled.admit, dict(reg, builds={}))
    item = reg["builds"]["candidate"]
    item["entries"] = item["entries"].replace(p.sha(p.wire(ref["sources"]["candidate"])),
                                               p.sha(p.wire(ref["sources"]["stock"])))
    item["pin"] = releases["candidate"] = p.sha(item["entries"].encode())
    reject(enrolled.admit, reg)
    return len(reg["jobs"])


def binding():
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        target = work / "driver"
        raw = p.wire(dict(enrollment="synthetic"))
        shutil.copytree(p.HERE, target)
        (target / "base.json").write_bytes(raw)
        (target / "pins.py").write_bytes(prepare.render(raw))
        manifest = target / "SHA256SUMS"
        manifest.write_bytes(prepare.inventory(target))
        p.check(prepare.check_driver(work) == p.file_hash(manifest), "binding")
        p.check(fresh.call(work, "run.py", "freeze")[-1] == "freeze", "controller")
        (target / "audit.py").write_bytes(b"# altered")
        manifest.write_bytes(prepare.inventory(target))
        reject(prepare.check_driver, work)


def main():
    prepare.original()
    g = enrolled.GRAPH
    p.check((g["nt_sha256"], g["triples"], g["files"]["MANIFEST"]["sha"]) ==
            (p.GRAPH, p.LIMITS["expected_triples"], enrolled.REF["manifest"]), "graph reference")
    sample()
    binding()
    total = sum(assignments(name) for name in "ABCD")
    p.check(total == 2430, "roster")
    if sys.argv[1:]:
        p.check(sys.argv[1:] == ["--overlay"] and p.file_hash(prepare.OVERLAY) ==
                enrolled.REF["sources"]["candidate"]["overlay"], "expected installed second overlay")
    print("Verified four panel contracts, 2,430 assignments and enrollment rejection cases offline.")


if __name__ == "__main__":
    main()
