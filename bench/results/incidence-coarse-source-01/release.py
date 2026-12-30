"""Check a bounded source distribution and restore the historical acquisition closure."""

from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CORE = ROOT / "core"
ACQUISITION = "d62bab4206cbf2f21fbc457e77f9dd97784c6acf82ea6228f161e9ee2650fa88"
POINT = "8531b36aa7a9664a03b0ccb9d6054e3e1d67a15ad19b857071383870e32c7ac8"
BASE = "0f18ed3f1366a008c9f58eaa20052e3e1fbbdf188c02b9d7cd4d8b43e4784bac"
STAGED = "422852add8fa8680776f08774e6d770da52a9cd5f3383d735141ee45b7380b18"
TINY = (
    "NOTE access.json pack.tsv passed.json plan.tsv refusals.json streams.tsv".split()
)
PUBLIC = (
    "README.md METHODS.md release.py preflight.py verify.sh optimize.py plan.py".split()
)
ARCHIVE = {"build.sh": "build.sh.in", "make_plan.py": "make_plan.py.in"}

if not __debug__:
    raise RuntimeError("assertions required")


def checked(path, limit=1 << 20, pin=None):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("missing, linked or oversized input " + path.name)
    data = path.read_bytes()
    if len(data) > limit or (pin is not None and sha256(data).hexdigest() != pin):
        raise ValueError("bad digest or size " + path.name)
    return data


def manifest(path, pin=None):
    raw = checked(path, 8192, pin)
    result = {}
    for line in raw.decode("ascii").splitlines():
        h, name = line.split("  ")
        if name in result or Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError("invalid manifest path")
        if h != bytes.fromhex(h).hex() or len(h) != 64:
            raise ValueError("invalid digest")
        result[name] = h
    return result


def verify():
    core = manifest(CORE / "SHA256SUMS", ACQUISITION)
    point = manifest(CORE / "access/SHA256SUMS", POINT)
    roster = set(PUBLIC) | {
        "core/receipt.py",
        "core/SHA256SUMS",
        "core/access/SHA256SUMS",
    }
    roster.update("core/" + ARCHIVE.get(k, k) for k in core)
    roster.update("core/access/" + k for k in point)
    roster.update("core/tiny/" + k for k in TINY)
    files = manifest(ROOT / "SHA256SUMS")
    if set(files) != roster:
        raise ValueError("unexpected source roster")
    pending = roster | {"SHA256SUMS"}
    size = 0
    for folder in (ROOT, CORE, CORE / "access", CORE / "native", CORE / "tiny"):
        for path in folder.iterdir():
            name = path.relative_to(ROOT).as_posix()
            if (
                not path.is_symlink()
                and path.is_dir()
                and name in ("core", "core/access", "core/native", "core/tiny")
            ):
                continue
            if name not in pending:
                raise ValueError("unregistered file " + name)
            size += len(checked(path, 1 << 20, files.get(name)))
            pending.remove(name)
    if pending or size > 1 << 20:
        raise ValueError("incomplete or oversized package")
    for name, h in point.items():
        checked(CORE / "access" / name, pin=h)
    checked(
        CORE / "receipt.py",
        pin="289cfaa051da2710fe5fcc0ce2c595657c9ec6266ad138c31579b52e0dca4f7b",
    )
    restored = {"SHA256SUMS": checked(CORE / "SHA256SUMS", pin=ACQUISITION)}
    for name, h in core.items():
        data = checked(CORE / ARCHIVE.get(name, name))
        if name == "build.sh":
            data += b"\n"
        if sha256(data).hexdigest() != h:
            raise ValueError("historical mismatch " + name)
        restored[name] = data
    return restored


def stage(out, files):
    if out.resolve().is_relative_to(ROOT):
        raise ValueError("choose a new path outside this package")
    out.mkdir(mode=0o700)
    (out / "native").mkdir(mode=0o700)
    for name, data in files.items():
        with (out / name).open("xb") as f:
            f.write(data)
    (out / "build.sh").chmod(0o700)
    for name, h in manifest(out / "SHA256SUMS", ACQUISITION).items():
        checked(out / name, pin=h)
