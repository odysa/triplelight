"""Recover the original single-binary driver, source overlays and independent control ledgers."""

from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
import runpy
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PINS = "065cd3fc574e01a77162863207101f89b34affab4208dec64f1f4454f8921014"
SHARED = {"suite.py", "adversary.py", "support/worker.py", "support/framed.py", "support/LICENSE"}
BASE = "266f6f927afbfea2b918d85f82c35abbbf8e372b"
PATCH = "352c297a4fc939c613d2ae42eb4183fb262c81fe0cdd7819fd04f17768b2a058"
INTAKE = "2f6f89c2da23d5fb4060ac6564617bbb4f1d17c27c47a6f19004dab184873530"
INVENTORY = "fe943d1f770d2e58f3f44bb35085ecda679377f69752a573e64c40b20c0dd72d"
PLAN = "d4a98c755500b0df96d0d75a858e0168f6b9e34aff687a01765ddfda45b6d51a"
JUDGE = "49b88de9c731dcdb32056cd34fc420a3807b426a3cace0566e3df23d60c5f42e"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def checked(path, pin):
    require(path.is_file() and not path.is_symlink(), "unexpected file type " + path.name)
    raw = path.read_bytes()
    require(digest(raw) == pin, "digest of " + path.name)
    return raw


def wire(obj):
    return (json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n").encode()


def unpack(raw, limit):
    stream = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=32 << 20)
    data = stream.decompress(raw, limit + 1)
    require(len(data) <= limit and stream.eof and not stream.unused_data, "archive framing")
    return json.loads(data)


def emit(root, files):
    root.mkdir(mode=0o700, parents=True)
    for name, raw in files.items():
        dest = root / name
        require(dest.resolve().is_relative_to(root.resolve()), "export path")
        dest.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
        with dest.open("xb") as stream:
            stream.write(raw)


def manifest(files):
    return "".join(f"{digest(raw)}  {key}\n" for key, raw in sorted(files.items())).encode()


def source(root, kit, packet, pins):
    """Apply the intake to the sibling K files. Index abbreviations differ in the input patch."""
    raw = (root / "path-union-wd-01/integration.json.xz").read_bytes()
    base = {k: v.encode() for k, v in unpack(raw, 1 << 20).items()}
    require(len(base) == 20 and digest(manifest(base)) == pins["base_manifest"], "base files")
    overlay = SimpleNamespace(**runpy.run_path(str(root / "path-union-source-01/overlay.py")))
    archives = {k: v.encode() for k, v in packet["patches"].items()}
    patch, intake = (archives[k] for k in ("factorial.diff", "intake01.diff"))
    require(digest(patch) == PATCH and digest(intake) == INTAKE, "patch commitment")
    expected = {name: h for h, name in (line.split("  ") for line in
                kit["source.sha256"].decode().splitlines())}
    tree = overlay.apply(base, intake, expected)
    require(overlay.apply(tree, intake, expected, reverse=True) == base and
            manifest(tree) == kit["source.sha256"] and digest(manifest(tree)) == INVENTORY,
            "intake round trip")

    def sections(diff):
        pre, *parts = diff.split(b"diff --git ")
        require(not pre and len(parts) == 6, "six modified paths")
        return sorted(re.sub(rb"(?m)^index ([a-f0-9]{7})[a-f0-9]*\.\.([a-f0-9]{7})[a-f0-9]*",
                             rb"index \1..\2", part) for part in parts)

    require(sections(patch) == sections(intake), "two presentations of one change")
    return base, archives


def policy_kit(root, pins):
    packet = unpack(checked(HERE / "driver.xz", pins["driver"]), 768 << 10)
    driver = {k: v.encode() for k, v in packet["driver"].items()}
    for name in SHARED:
        driver[name] = (root / "path-union-gabow-01/kit" / name).read_bytes()
    driver["SHA256SUMS"] = manifest(driver)
    require(digest(driver["SHA256SUMS"]) == pins["kit"], "driver inventory")
    base, archives = source(root, driver, packet, pins)
    return driver, base, archives


def load(results, kit):
    kit, results = kit.resolve(), results.resolve()
    pins = json.loads(checked(HERE / "identity.json", PINS))
    checked(HERE / "repeated-442.md", PLAN)
    for rel, pin in pins["siblings"].items():
        checked(results / rel, pin)
    driver, base, patches = policy_kit(results, pins)
    emit(kit, driver)
    sys.path.insert(0, str(kit))
    import protocol as p
    import report
    import binding
    require(p.HERE == kit and (binding.BASE, binding.DELTA, binding.INVENTORY) ==
            (BASE, PATCH, INVENTORY), "registered source")
    age = results / "path-union-age-01"
    sys.path.append(str(age))
    import replay
    require(Path(replay.__file__).parent == age and replay.p is p and replay.registered is report,
            "pinned replay adapter")
    jena = results / "path-union-https-jena-01"
    sys.path.insert(0, str(jena))
    import controls
    require(controls.HERE == jena, "strict adapter")
    c = controls.controls(results)
    config = SimpleNamespace(**runpy.run_path(str(jena / "policy.py")))
    ledger = (jena / "ledger.tsv").read_bytes().decode()
    _, _, long = runpy.run_path(str(jena / "capture.py"))["rebuild"](c, config, ledger)
    return SimpleNamespace(p=p, replay=replay, c=c, long=long, root=results,
                           pins=pins, base=base, patches=patches, driver=driver)


def history(b, checkout):
    """Check only the selected files at the pinned commit. Never fetch absent objects."""
    import os
    import subprocess

    env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1", GIT_OPTIONAL_LOCKS="0",
               GIT_ALLOW_PROTOCOL="")
    for name, expected in b.base.items():
        command = ["git", "--no-optional-locks", "-C", str(checkout), "cat-file", "blob", BASE + ":" + name]
        data = subprocess.run(command, env=env, check=True, stdout=subprocess.PIPE).stdout
        require(data == expected, "base revision " + name)
